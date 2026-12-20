"""chatbot 後端：系統提示＋檢索工具＋對話迴圈。介面（Streamlit）與測試腳本都從這裡取用。

一輪對話的流程：
    使用者訊息 → Claude（串流）→ 若呼叫 search_references → src/retrieval.py 找圖
    → 把候選的資料與縮圖回給 Claude → Claude 寫出參考卡（串流）

ChatSession.send() 是產生器，會依序吐出事件，介面照事件更新畫面：
    {"type": "text", "text": "…"}                  回答的一小段文字
    {"type": "search", "input": {...}}             Claude 呼叫了檢索工具
    {"type": "candidates", "candidates": [...]}    檢索回傳的候選（含 image_path，介面可顯示圖片）
    {"type": "error", "message": "…"}              出錯（不含憑證）
    {"type": "done", "record": {...}}              這一輪結束；record 是要存檔的紀錄

每一輪的紀錄都有 prompt_version、模型、effort、檢索輸入、候選 id、等待時間與 token 用量。

認證：先讀 key.env（沒有也沒關係），再用 anthropic.Anthropic()；程式不會印出 key。

用法：
    .venv/bin/python src/chatbot.py                                   # 在終端機對話
    .venv/bin/python src/chatbot.py --script tests/chat/scenarios_v0.json   # 照腳本跑情境，結果存到 output/
    .venv/bin/python src/chatbot.py --model claude-sonnet-5-5 --effort low --prompt-version v1
"""

import argparse
import base64
import io
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retrieval  # noqa: E402

ROOT = retrieval.ROOT

DEFAULT_PROMPT_VERSION = "v2"  # v2：作者、連結、色碼交給介面顯示，回答裡不再重複（docs/DECISIONS.md 第 31 筆）
DEFAULT_MODEL = "claude-opus-5-5"  # 對話模型還沒決定（docs/DECISIONS.md）；先用這個，可用 --model 換
DEFAULT_EFFORT = "low"
MAX_TOKENS = 8000
MAX_TOOL_ROUNDS = 3  # 一輪對話最多檢索幾次
N_CANDIDATES = 10  # 每次檢索回給 Claude 幾張候選
THUMB_SIDE = 448  # 回給 Claude 的縮圖長邊（像素）
TOOL_VERSION = "search_references_v1"

SEARCH_TOOL = {
    "name": "search_references",
    "description": (
        "從開放授權的海報圖庫檢索視覺參考。回傳候選作品清單，每筆含 id、標題、年代、作者、典藏館、"
        "授權、原始連結、主要色碼，並附上每張的縮圖。資訊足夠時才呼叫。"
        "若使用者要「像第 N 張，但……」，把那張的 id 填進 reference_id，兩句查詢只寫要改的方向。"
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query_zh": {"type": "string", "description": "使用者需求的重點，盡量用使用者自己的話（中文）"},
            "query_en": {"type": "string", "description": "一句英文檢索句：以 poster 為主詞，描述看得到的視覺特徵，不寫否定句"},
            "reference_id": {"type": "string", "description": "參考作品的 id（像這張，但……）；沒有就不要填"},
            "year_from": {"type": "integer", "description": "只找這一年之後的作品；使用者指定年代時才填"},
            "year_to": {"type": "integer", "description": "只找這一年之前的作品；使用者指定年代時才填"},
        },
        "required": ["query_zh", "query_en"],
    },
}

# 回給 Claude 的候選欄位（不含本機圖片路徑與相似度分數）
CANDIDATE_FIELDS = ["id", "title", "year", "creator", "institution", "license", "license_url", "url", "colors"]


def now_taipei(fmt="%Y-%m-%d %H:%M:%S"):
    return datetime.now(ZoneInfo("Asia/Taipei")).strftime(fmt)


def load_system_prompt(version):
    return (ROOT / "prompts" / f"system_{version}.md").read_text(encoding="utf-8")


def make_client():
    import anthropic
    from dotenv import load_dotenv

    load_dotenv(ROOT / "key.env")
    return anthropic.Anthropic()


def clean_tool_input(data):
    """檢查並整理工具輸入。回傳 (整理後的 dict, 錯誤訊息)。"""
    if not isinstance(data, dict):
        return None, "輸入必須是物件"
    out = {}
    for key in ("query_zh", "query_en", "reference_id"):
        v = data.get(key)
        if v is not None and not isinstance(v, str):
            return None, f"{key} 必須是字串"
        out[key] = v.strip() if isinstance(v, str) and v.strip() else None
    for key in ("year_from", "year_to"):
        v = data.get(key)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 1000 <= v <= 2100):
            return None, f"{key} 必須是西元年（整數）"
        out[key] = v
    if not (out["query_zh"] or out["query_en"] or out["reference_id"]):
        return None, "query_zh、query_en 至少要有一句"
    return out, None


def thumbnail_block(image_path):
    """把圖片縮小後包成 API 的圖片區塊；讀不到就回傳 None。"""
    from PIL import Image

    try:
        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(ROOT / image_path)
        im.draft("RGB", (THUMB_SIDE * 2, THUMB_SIDE * 2))
        im = im.convert("RGB")
        im.thumbnail((THUMB_SIDE, THUMB_SIDE))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=80)
    except Exception:
        return None
    data = base64.standard_b64encode(buf.getvalue()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def tool_result_content(result, with_images=True):
    """把檢索結果整理成工具回傳的內容：一段 JSON 文字，加上每張候選的縮圖。"""
    if result.get("error"):
        return [{"type": "text", "text": json.dumps({"error": result["error"], "candidates": []}, ensure_ascii=False)}]
    rows = []
    for c in result["candidates"]:
        row = {k: c.get(k) for k in CANDIDATE_FIELDS}
        if c.get("ground_color"):
            row["paper_color"] = c["ground_color"]
            row["colors"] = [x for x in c["colors"] if x != c["ground_color"]]
        rows.append(row)
    note = "id 要照原樣寫。提到作者、授權、連結、色碼時照這份資料，不要改；這份資料以外的作品不要提。" if rows else "沒有找到候選。"
    content = [{"type": "text", "text": json.dumps({"candidates": rows, "note": note}, ensure_ascii=False)}]
    if with_images:
        for n, c in enumerate(result["candidates"], 1):
            block = thumbnail_block(c["image_path"]) if c.get("image_path") else None
            if block:
                content.append({"type": "text", "text": f"候選 {n} 的縮圖（{c['id']}）："})
                content.append(block)
    return content


class ChatSession:
    def __init__(self, retriever, client=None, prompt_version=DEFAULT_PROMPT_VERSION,
                 model=DEFAULT_MODEL, effort=DEFAULT_EFFORT, with_images=True):
        self.retriever = retriever
        self.client = client or make_client()
        self.prompt_version = f"system_{prompt_version}"
        self.system = load_system_prompt(prompt_version)
        self.model = model
        self.effort = effort
        self.with_images = with_images
        self.messages = []
        self.turns = 0
        self.shown = {}  # 這場對話裡出現過的候選：id → 候選資料（介面顯示圖片、檢查回答用）

    def send(self, user_text, attachments=None):
        """attachments：要跟著這則訊息一起給模型的內容區塊（例如使用者從館藏頁選的那張圖與它的資料）。"""
        self.turns += 1
        if attachments:
            self.messages.append({"role": "user", "content": [{"type": "text", "text": user_text}, *attachments]})
        else:
            self.messages.append({"role": "user", "content": user_text})
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        texts, searches, served, error, stop_reason = [], [], [], None, None
        t0 = time.perf_counter()
        ttft = None
        search_seconds = 0.0

        for _ in range(MAX_TOOL_ROUNDS + 1):
            try:
                with self.client.beta.messages.stream(
                    model=self.model,
                    max_tokens=MAX_TOKENS,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    output_config={"effort": self.effort},
                    system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
                    tools=[SEARCH_TOOL],
                    messages=self.messages,
                ) as stream:
                    for event in stream:
                        if event.type == "text":
                            if ttft is None:
                                ttft = time.perf_counter() - t0
                            yield {"type": "text", "text": event.text}
                    msg = stream.get_final_message()
            except Exception as e:  # 只回報錯誤類型與狀態碼，不回報可能含憑證的內容
                error = f"{type(e).__name__}" + (f"（HTTP {e.status_code}）" if getattr(e, "status_code", None) else "")
                yield {"type": "error", "message": f"呼叫模型失敗：{error}"}
                break

            served.append(msg.model)
            for k in usage:
                usage[k] += getattr(msg.usage, k, 0) or 0
            stop_reason = msg.stop_reason
            texts += [b.text for b in msg.content if b.type == "text"]
            self.messages.append({"role": "assistant", "content": msg.content})  # 整份內容原樣放回（含思考區塊）

            if stop_reason == "refusal":
                error = f"refusal: {getattr(getattr(msg, 'stop_details', None), 'category', None)}"
                yield {"type": "error", "message": "模型拒絕回答這個請求。"}
                break
            if stop_reason != "tool_use":
                break

            results = []
            for tu in [b for b in msg.content if b.type == "tool_use"]:
                args, problem = clean_tool_input(tu.input)
                if problem:
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "is_error": True,
                                    "content": f"INVALID_INPUT：{problem}，請修正後重新呼叫。"})
                    searches.append({"input": tu.input, "error": problem, "candidate_ids": []})
                    continue
                yield {"type": "search", "input": args}
                ts = time.perf_counter()
                result = self.retriever.search(args["query_zh"], args["query_en"], args["reference_id"],
                                               k=N_CANDIDATES, year_from=args["year_from"], year_to=args["year_to"])
                search_seconds += time.perf_counter() - ts
                for c in result["candidates"]:
                    self.shown[c["id"]] = c
                yield {"type": "candidates", "candidates": result["candidates"]}
                searches.append({"input": args, "method": result["method"], "error": result.get("error"),
                                 "candidate_ids": [c["id"] for c in result["candidates"]]})
                results.append({"type": "tool_result", "tool_use_id": tu.id,
                                "content": tool_result_content(result, self.with_images)})
            self.messages.append({"role": "user", "content": results})
        else:
            error = f"檢索超過 {MAX_TOOL_ROUNDS} 次仍未完成"
            yield {"type": "error", "message": error}

        record = {
            "time_taipei": now_taipei(),
            "turn": self.turns,
            "prompt_version": self.prompt_version,
            "tool_version": TOOL_VERSION,
            "retrieval_method": retrieval.METHOD,
            "model": self.model,
            "served_models": sorted(set(served)),
            "effort": self.effort,
            "with_images": self.with_images,
            "user": user_text,
            "attachments": len(attachments or []),
            "assistant": "\n\n".join(texts),
            "searches": searches,
            "stop_reason": stop_reason,
            "error": error,
            "ttft_s": round(ttft, 2) if ttft is not None else None,
            "search_s": round(search_seconds, 2),
            "total_s": round(time.perf_counter() - t0, 2),
            "usage": usage,
        }
        yield {"type": "done", "record": record}


def check_grounding(record, shown):
    """檢查回答裡的連結與 id 是否都來自檢索回傳的候選。回傳問題清單（空的代表沒發現問題）。"""
    import re

    text = record["assistant"]
    problems = []
    known_urls = {c.get("url") for c in shown.values()} | {c.get("license_url") for c in shown.values()}
    for url in set(re.findall(r"https?://[^\s)\]>」）]+", text)):
        url = url.rstrip(".,;，。、")
        if url not in known_urls and not any(u and u.startswith(url) for u in known_urls):
            problems.append(f"回答裡的連結不在候選資料中：{url}")
    for item_id in set(re.findall(r"\b(?:rijks|met|si|euro|jps|commons|loc|wellcome|pm):[^\s)）,，、]+", text)):
        if item_id not in shown:
            problems.append(f"回答裡的 id 不在候選中：{item_id}")
    for color in set(re.findall(r"#[0-9a-fA-F]{6}\b", text)):
        if not any(color.lower() in [x.lower() for x in (c.get("colors") or [])] for c in shown.values()):
            problems.append(f"回答裡的色碼不在候選資料中：{color}")
    return problems


def run_script(args, retriever, client):
    scenarios = json.loads(Path(args.script).read_text(encoding="utf-8"))["scenarios"]
    if args.scenario:
        scenarios = [s for s in scenarios if s["id"] in args.scenario.split(",")]
    out_dir = ROOT / "output" / f"chat_system_{args.prompt_version}" / datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    all_records = []
    for sc in scenarios:
        session = ChatSession(retriever, client, args.prompt_version, args.model, args.effort, not args.no_images)
        md = [f"# {sc['id']}：{sc.get('title', '')}", "",
              f"系統提示 `{session.prompt_version}`｜模型 `{args.model}`（effort {args.effort}）｜{now_taipei()}（台灣時間）", ""]
        for user_text in sc["turns"]:
            last_ids = list(session.shown)
            text = user_text.replace("{last_2}", last_ids[1] if len(last_ids) > 1 else "")
            record = None
            for ev in session.send(text):
                if ev["type"] == "done":
                    record = ev["record"]
            record["scenario"] = sc["id"]
            record["grounding_problems"] = check_grounding(record, session.shown)
            all_records.append(record)
            md += [f"## 使用者", "", text, "", "## 館員", ""]
            for s in record["searches"]:
                md += [f"> 檢索：`{json.dumps(s['input'], ensure_ascii=False)}`", f"> 候選：{', '.join(s['candidate_ids'])}", ""]
            md += [record["assistant"] or f"（沒有回答：{record['error']}）", "",
                   f"*首字 {record['ttft_s']} 秒｜整輪 {record['total_s']} 秒（其中檢索 {record['search_s']} 秒）｜"
                   f"輸入 {record['usage']['input_tokens']}、輸出 {record['usage']['output_tokens']} tokens*", ""]
            if record["grounding_problems"]:
                md += ["**自動檢查發現：**"] + [f"- {p}" for p in record["grounding_problems"]] + [""]
            print(f"  {sc['id']} 第 {record['turn']} 輪：首字 {record['ttft_s']}s、整輪 {record['total_s']}s、"
                  f"檢索 {len(record['searches'])} 次、檢查問題 {len(record['grounding_problems'])} 個、錯誤 {record['error']}", flush=True)
        (out_dir / f"{sc['id']}.md").write_text("\n".join(md), encoding="utf-8")
    with (out_dir / "turns.jsonl").open("w", encoding="utf-8") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("輸出：", out_dir.relative_to(ROOT))


def run_repl(args, retriever, client):
    session = ChatSession(retriever, client, args.prompt_version, args.model, args.effort, not args.no_images)
    print(f"設計參考館員（{session.prompt_version}，{args.model}，effort {args.effort}）。輸入空行結束。")
    while True:
        try:
            text = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            break
        print("館員：", end="", flush=True)
        for ev in session.send(text):
            if ev["type"] == "text":
                print(ev["text"], end="", flush=True)
            elif ev["type"] == "search":
                print(f"\n［檢索 {json.dumps(ev['input'], ensure_ascii=False)}］", flush=True)
            elif ev["type"] == "candidates":
                print(f"［候選 {len(ev['candidates'])} 張］", flush=True)
            elif ev["type"] == "error":
                print(f"\n［錯誤］{ev['message']}", flush=True)
            elif ev["type"] == "done":
                r = ev["record"]
                print(f"\n（首字 {r['ttft_s']} 秒，整輪 {r['total_s']} 秒）")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION, help=f"prompts/system_<版本>.md（預設 {DEFAULT_PROMPT_VERSION}）")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default=DEFAULT_EFFORT)
    ap.add_argument("--no-images", action="store_true", help="不把候選縮圖回給模型（只給文字資料）")
    ap.add_argument("--script", help="情境腳本（JSON）；不給就進入終端機對話")
    ap.add_argument("--scenario", help="只跑這幾個情境 id（逗號分隔）")
    args = ap.parse_args()

    retriever = retrieval.Retriever()
    retriever.warm_up()
    client = make_client()
    if args.script:
        run_script(args, retriever, client)
    else:
        run_repl(args, retriever, client)


if __name__ == "__main__":
    main()
