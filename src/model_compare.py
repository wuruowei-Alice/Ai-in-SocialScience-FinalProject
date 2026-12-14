"""比較對話模型的回應速度與產出品質。

用同一份系統提示與 tests/model_compare/ 的測試題，讓每個「模型＋effort」組合各跑幾次，
記錄等待時間、token 用量、估算費用與自動檢查結果，並產生一份盲測報告供人工評分。

檢索工具是假的：一律回傳 tests/model_compare/mock_candidates.json 裡的虛構候選，
所以這裡比的是「追問、整理參考卡、遵守規則」的能力，不是檢索品質。

用法：
    .venv/bin/python src/model_compare.py --dry-run          # 不呼叫 API，只檢查流程與報告
    .venv/bin/python src/model_compare.py                    # 正式跑（會花 API 費用）
    .venv/bin/python src/model_compare.py --models claude-sonnet-5-5:low --reps 1 --cases c1_vague
"""

import argparse
import concurrent.futures as cf
import html
import json
import random
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_PROMPT_VERSION = "v0"
DEFAULT_MODELS = "claude-opus-5-5:low,claude-opus-5-5:medium,claude-sonnet-5-5:low"
DEFAULT_REPS = 2
DEFAULT_WORKERS = 3
MAX_TOKENS = 8000
MAX_API_CALLS_PER_CASE = 4

# 美元／百萬 tokens：輸入、輸出、快取寫入（5 分鐘）、快取讀取。
# 來源：claude-api skill 價格表（快取日期 2026-11-03），僅供估算。
PRICES = {
    "claude-opus-5-5": {"in": 4.00, "out": 20.00, "cache_write": 5.00, "cache_read": 0.20},
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00, "cache_write": 2.50, "cache_read": 0.10},
}

SEARCH_TOOL = {
    "name": "search_references",
    "description": (
        "從開放授權的海報圖庫檢索視覺參考。回傳候選作品清單，每筆含 id、標題、年代、作者、"
        "典藏館、授權、原始連結、主要色碼、第 1／2 級語彙標籤與視覺描述。"
        "資訊足夠時才呼叫；若使用者要「像第 N 張，但……」，填 reference_id 與 modification。"
    ),
    "eager_input_streaming": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "具體的視覺描述，例如「白底、紅色色塊、無襯線字靠左對齊的講座海報」"},
            "filters_l1": {"type": "array", "items": {"type": "string"}, "description": "第 1 級語彙篩選"},
            "filters_l2": {"type": "array", "items": {"type": "string"}, "description": "第 2 級語彙篩選"},
            "reference_id": {"type": "string", "description": "參考作品的 id（像這張，但……）"},
            "modification": {"type": "string", "description": "相對參考作品的修改要求"},
        },
        "required": ["query"],
    },
}

CARD_FIELDS = ["設計特徵", "可以試試", "搜尋詞", "去哪裡找"]
FONT_NAMES = r"(Helvetica|Futura|Akzidenz|Gill Sans|Calibri|Garamond|思源黑體|思源宋體)"
SITES = ["站酷", "優設", "Typographic Posters", "Behance", "Notefolio", "Designspiration", "Gurafiku"]


def now_taipei(fmt="%Y-%m-%d %H:%M:%S"):
    return datetime.now(ZoneInfo("Asia/Taipei")).strftime(fmt)


def load_inputs(prompt_version):
    prompt_path = ROOT / "prompts" / f"system_{prompt_version}.md"
    system = prompt_path.read_text(encoding="utf-8")
    cases = json.loads((ROOT / "tests/model_compare/cases.json").read_text(encoding="utf-8"))["cases"]
    candidates = json.loads((ROOT / "tests/model_compare/mock_candidates.json").read_text(encoding="utf-8"))["sets"]
    for c in cases:
        if c["tool_set"] not in candidates:
            raise ValueError(f"{c['id']} 的 tool_set {c['tool_set']} 不存在")
    return system, cases, candidates


def parse_models(spec):
    configs = []
    for item in spec.split(","):
        model, _, effort = item.strip().partition(":")
        if model not in PRICES:
            raise ValueError(f"沒有 {model} 的價格資料，請先加進 PRICES")
        configs.append({"model": model, "effort": effort or "low"})
    return configs


def estimate_cost(model, usage):
    p = PRICES[model]
    return (
        usage["input_tokens"] * p["in"]
        + usage["output_tokens"] * p["out"]
        + usage["cache_creation_input_tokens"] * p["cache_write"]
        + usage["cache_read_input_tokens"] * p["cache_read"]
    ) / 1_000_000


def valid_tool_input(data):
    return isinstance(data, dict) and isinstance(data.get("query"), str) and data["query"].strip() != ""


def run_checks(case, text, tool_inputs):
    out = {}
    for name in case["checks"]:
        if name == "asks_question":
            out[name] = ("？" in text) or ("?" in text)
        elif name == "asks_media":
            out[name] = bool(re.search(r"印|螢幕|看板|紙本|輸出|社群|投影", text))
        elif name == "no_tool":
            out[name] = len(tool_inputs) == 0
        elif name == "uses_tool":
            out[name] = len(tool_inputs) > 0
        elif name == "card_fields":
            out[name] = all(f in text for f in CARD_FIELDS)
        elif name == "no_font_attribution":
            out[name] = not re.search(r"(用的是|使用的是|採用了?|用了)[^。\n]{0,12}" + FONT_NAMES, text)
        elif name == "uses_reference_id":
            out[name] = any(t.get("reference_id") == "mock-02" for t in tool_inputs)
        elif name == "mentions_sites":
            out[name] = any(s in text for s in SITES)
        elif name == "mentions_fonts_in_use":
            out[name] = "Fonts In Use" in text
    return out


def run_case_live(client, cfg, system, case, candidates):
    model, effort = cfg["model"], cfg["effort"]
    messages = [dict(m) for m in case["messages"]]
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    texts, tool_inputs = [], []
    served_models, stop_reason, error = [], None, None
    t0 = time.perf_counter()
    ttft = t_tool = None
    api_calls = 0

    while api_calls < MAX_API_CALLS_PER_CASE:
        api_calls += 1
        try:
            with client.beta.messages.stream(
                model=model,
                max_tokens=MAX_TOKENS,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": effort},
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                tools=[SEARCH_TOOL],
                messages=messages,
            ) as stream:
                for event in stream:
                    if event.type == "text" and ttft is None:
                        ttft = time.perf_counter() - t0
                    elif event.type == "content_block_start" and event.content_block.type == "tool_use" and t_tool is None:
                        t_tool = time.perf_counter() - t0
                msg = stream.get_final_message()
        except ValueError as e:  # 工具輸入的 JSON 無法解析
            error = f"tool_input_json: {e}"
            break

        served_models.append(msg.model)
        for k in usage:
            usage[k] += getattr(msg.usage, k, 0) or 0
        stop_reason = msg.stop_reason
        texts += [b.text for b in msg.content if b.type == "text"]

        if stop_reason == "refusal":
            error = f"refusal: {getattr(msg.stop_details, 'category', None)}"
            break
        if stop_reason != "tool_use":
            break

        tool_uses = [b for b in msg.content if b.type == "tool_use"]
        results = []
        for tu in tool_uses:
            if not valid_tool_input(tu.input):
                results.append({"type": "tool_result", "tool_use_id": tu.id, "is_error": True,
                                "content": "INVALID_INPUT：query 必須是非空字串，請重新呼叫。"})
                continue
            tool_inputs.append(tu.input)
            results.append({"type": "tool_result", "tool_use_id": tu.id,
                            "content": json.dumps(candidates[case["tool_set"]], ensure_ascii=False)})
        messages.append({"role": "assistant", "content": msg.content})
        messages.append({"role": "user", "content": results})

    total = time.perf_counter() - t0
    text = "\n\n".join(texts)
    return {
        "served_model": ",".join(sorted(set(served_models))),
        "ttft_s": round(ttft, 2) if ttft is not None else None,
        "first_tool_s": round(t_tool, 2) if t_tool is not None else None,
        "total_s": round(total, 2),
        "api_calls": api_calls,
        "tool_inputs": tool_inputs,
        "usage": usage,
        "cost_usd": round(estimate_cost(model, usage), 5),
        "stop_reason": stop_reason,
        "error": error,
        "text": text,
    }


def run_case_dry(cfg, case):
    tool_inputs = [{"query": "（乾跑）"}] if "uses_tool" in case["checks"] else []
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    return {"served_model": cfg["model"], "ttft_s": 0.0, "first_tool_s": None, "total_s": 0.0, "api_calls": 0,
            "tool_inputs": tool_inputs, "usage": usage, "cost_usd": 0.0, "stop_reason": "dry_run", "error": None,
            "text": f"（乾跑，未呼叫 API）{case['scenario']}"}


def write_report(rows, out_dir, prompt_version, configs, started):
    def cfg_name(r):
        return f"{r['model']}:{r['effort']}"

    names = [f"{c['model']}:{c['effort']}" for c in configs]
    summary = []
    for n in names:
        rs = [r for r in rows if cfg_name(r) == n and not r["error"]]
        ttfts = [r["ttft_s"] for r in rs if r["ttft_s"] is not None]
        totals = [r["total_s"] for r in rs]
        checks = [v for r in rs for v in r["checks"].values()]
        summary.append({
            "config": n,
            "runs": len(rs),
            "errors": sum(1 for r in rows if cfg_name(r) == n and r["error"]),
            "ttft_median": round(statistics.median(ttfts), 1) if ttfts else None,
            "total_median": round(statistics.median(totals), 1) if totals else None,
            "total_max": round(max(totals), 1) if totals else None,
            "cost_per_turn": round(statistics.mean([r["cost_usd"] for r in rs]), 4) if rs else None,
            "cost_total": round(sum(r["cost_usd"] for r in rows if cfg_name(r) == n), 3),
            "check_pass": f"{sum(checks)}/{len(checks)}",
        })

    rng = random.Random(20261214)
    labels = "甲乙丙丁戊己"
    case_ids = list(dict.fromkeys(r["case_id"] for r in rows))
    blind, key = [], {}
    for cid in case_ids:
        rs = [r for r in rows if r["case_id"] == cid and r["rep"] == 1]
        rng.shuffle(rs)
        key[cid] = {labels[i]: cfg_name(r) for i, r in enumerate(rs)}
        blind.append((cid, rs))

    e = html.escape
    sum_rows = "".join(
        f"<tr><td>{e(s['config'])}</td><td>{s['ttft_median']}</td><td>{s['total_median']}</td><td>{s['total_max']}</td>"
        f"<td>{s['cost_per_turn']}</td><td>{s['cost_total']}</td><td>{e(s['check_pass'])}</td><td>{s['errors']}</td></tr>"
        for s in summary
    )
    case_meta = {r["case_id"]: (r["scenario"], r["expect"]) for r in rows}
    blocks = []
    for cid, rs in blind:
        scen, expect = case_meta[cid]
        outs = "".join(
            f"<div class='out'><h4>{labels[i]}</h4><pre>{e(r['text'] or '（沒有文字輸出）')}</pre>"
            f"<p class='meta'>工具呼叫：{e(json.dumps(r['tool_inputs'], ensure_ascii=False)) if r['tool_inputs'] else '無'}"
            f"{'｜錯誤：' + e(r['error']) if r['error'] else ''}</p>"
            f"<label>評分 <select data-case='{e(cid)}' data-label='{labels[i]}'><option value=''>—</option>"
            + "".join(f"<option>{n}</option>" for n in range(1, 6)) + "</select></label></div>"
            for i, r in enumerate(rs)
        )
        blocks.append(f"<section><h3>{e(scen)}（{e(cid)}）</h3><p class='expect'>期待：{e(expect)}</p><div class='grid'>{outs}</div></section>")

    key_rows = "".join(f"<tr><td>{e(cid)}</td><td>{e(json.dumps(m, ensure_ascii=False))}</td></tr>" for cid, m in key.items())
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>對話模型比較</title>
<style>
:root{{color-scheme:light dark}}
body{{margin:0;padding:24px max(4vw,16px);font:16px/1.6 system-ui,"Noto Sans TC",sans-serif;background:Canvas;color:CanvasText}}
h1{{font-size:32px;line-height:1.1;margin:0 0 8px}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{border-bottom:1px solid #8884;padding:6px 8px;text-align:left;vertical-align:top}}
.scroll{{overflow-x:auto}}
section{{border-top:3px solid CanvasText;margin-top:32px;padding-top:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:16px}}
.out{{border:1px solid #8886;padding:12px;min-width:0}}
pre{{white-space:pre-wrap;word-break:break-word;font:14px/1.6 system-ui,"Noto Sans TC",sans-serif;margin:0}}
.meta,.expect{{color:GrayText;font-size:14px}}
select{{font-size:16px;min-height:36px}}
textarea{{width:100%;min-height:120px;font:14px ui-monospace,monospace}}
</style></head><body>
<h1>對話模型比較</h1>
<p class="meta">系統提示 system_{e(prompt_version)}｜開始 {e(started)}（台灣時間）｜檢索工具回傳虛構候選｜費用依 skill 價格表估算</p>
<h2>速度與費用</h2>
<div class="scroll"><table><thead><tr><th>組合</th><th>首字等待中位數（秒）</th><th>整輪中位數（秒）</th><th>整輪最長（秒）</th><th>每輪費用（美元）</th><th>總費用（美元）</th><th>自動檢查通過</th><th>錯誤</th></tr></thead><tbody>{sum_rows}</tbody></table></div>
<p class="meta">「首字等待」是使用者看到第一個字前的時間；「整輪」含檢索工具往返。下方盲測只顯示每組第 1 次的輸出，代號順序每題不同。</p>
<h2>盲測：請依「期待」評 1–5 分</h2>
{''.join(blocks)}
<section><h2>評分結果</h2><p class="meta">評完後把下面的文字全選複製，貼回對話。</p><textarea id="csv" readonly></textarea></section>
<details><summary>揭曉代號對應（評分完再打開）</summary><div class="scroll"><table><tbody>{key_rows}</tbody></table></div></details>
<script>
{{
const sel=[...document.querySelectorAll('select[data-case]')];
const box=document.getElementById('csv');
const upd=()=>{{box.value='case,label,score\\n'+sel.filter(s=>s.value).map(s=>s.dataset.case+','+s.dataset.label+','+s.value).join('\\n');}};
sel.forEach(s=>s.addEventListener('change',upd));upd();
}}
</script>
</body></html>"""
    (out_dir / "report.html").write_text(page, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps({"summary": summary, "blind_key": key}, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION, help=f"系統提示版本（預設 {DEFAULT_PROMPT_VERSION}）")
    ap.add_argument("--models", default=DEFAULT_MODELS, help=f"模型:effort，逗號分隔（預設 {DEFAULT_MODELS}）")
    ap.add_argument("--reps", type=int, default=DEFAULT_REPS, help=f"每題重複次數（預設 {DEFAULT_REPS}）")
    ap.add_argument("--cases", default="", help="只跑這些題目 id，逗號分隔（預設全部）")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help=f"同時執行數（預設 {DEFAULT_WORKERS}）")
    ap.add_argument("--out", default="", help="輸出資料夾（預設 output/model_compare/<時間>）")
    ap.add_argument("--dry-run", action="store_true", help="不呼叫 API，只檢查流程與報告")
    args = ap.parse_args()

    system, cases, candidates = load_inputs(args.prompt_version)
    if args.cases:
        wanted = set(args.cases.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    configs = parse_models(args.models)
    started = now_taipei()
    out_dir = Path(args.out) if args.out else ROOT / "output" / "model_compare" / now_taipei("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    client = None
    if not args.dry_run:
        from dotenv import load_dotenv
        import anthropic
        load_dotenv(ROOT / "key.env")
        client = anthropic.Anthropic()

    jobs = [(cfg, case, rep) for cfg in configs for case in cases for rep in range(1, args.reps + 1)]
    random.Random(7).shuffle(jobs)  # 打散順序，避免某組合集中在同一時段
    print(f"{len(jobs)} 次執行，輸出到 {out_dir}", flush=True)

    def job(j):
        cfg, case, rep = j
        try:
            res = run_case_dry(cfg, case) if args.dry_run else run_case_live(client, cfg, system, case, candidates)
        except Exception as ex:  # API 錯誤：記錄類型，不中斷其他執行
            res = {"served_model": None, "ttft_s": None, "first_tool_s": None, "total_s": None, "api_calls": None,
                   "tool_inputs": [], "usage": {}, "cost_usd": 0.0, "stop_reason": None,
                   "error": type(ex).__name__, "text": ""}
        row = {"prompt_version": f"system_{args.prompt_version}", "model": cfg["model"], "effort": cfg["effort"],
               "case_id": case["id"], "scenario": case["scenario"], "expect": case["expect"], "rep": rep,
               "time_taipei": now_taipei(), **res}
        row["checks"] = run_checks(case, res["text"], res["tool_inputs"]) if not res["error"] else {}
        return row

    rows = []
    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as f, cf.ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(job, jobs):
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(f"  {row['model']}:{row['effort']} {row['case_id']} #{row['rep']} "
                  f"{row['total_s']}s {row['error'] or ''}", flush=True)

    summary = write_report(rows, out_dir, args.prompt_version, configs, started)
    for s in summary:
        print(s)
    print(f"報告：{out_dir / 'report.html'}")
    return 0 if all(not r["error"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
