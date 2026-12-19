"""試驗：先請 Claude 把中文需求改寫成英文檢索句，再拿去找圖，會不會比直接用中文找得準。

每題三列並排：
    原句      直接用繁體中文原句找
    改寫      用 Claude 改寫出來的英文檢索句找
    合併      原句與改寫各自轉成向量後相加再找（兩邊都參考）

輸入：tests/retrieval/queries_<版本>.json（只用 zh_tw 欄）、prompts/rewrite_query_<版本>.md、圖庫向量
輸出：output/rewrite_<提示版本>/<時間>/results.json、summary.json、report.html、sheets/（每題一張縮圖總表）

認證：先讀 key.env（沒有也沒關係），再用 anthropic.Anthropic()；程式不會印出 key。
會呼叫 Claude API（每題一次，輸入輸出都很短）。--dry-run 不呼叫 API，用題庫裡手寫的英文代替改寫。

用法：
    .venv/bin/python src/rewrite_trial.py --dry-run
    .venv/bin/python src/rewrite_trial.py
    .venv/bin/python src/rewrite_trial.py --model claude-haiku-5-5 --effort low
"""

import argparse
import html
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import embedding as emb  # noqa: E402
import search_trial as st  # noqa: E402

ROOT = emb.ROOT
DEFAULT_PROMPT_VERSION = "v0"
DEFAULT_QUERIES_VERSION = "v0"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "low"
MAX_TOKENS = 2000  # 含思考；改寫本身不到 60 tokens

# 美元／百萬 tokens（輸入、輸出）。來源：claude-api skill 價格表（快取日期 2026-11-03），僅供估算。
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def rewrite(client, model, effort, system, text):
    """回傳 (英文檢索句, 秒數, usage dict, 實際回應的模型, 錯誤訊息)。"""
    t0 = time.perf_counter()
    resp = client.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        output_config={"effort": effort},
        system=system,
        messages=[{"role": "user", "content": text}],
    )
    seconds = time.perf_counter() - t0
    usage = {
        "input_tokens": getattr(resp.usage, "input_tokens", 0) or 0,
        "output_tokens": getattr(resp.usage, "output_tokens", 0) or 0,
    }
    if resp.stop_reason == "refusal":
        return "", seconds, usage, resp.model, "refusal"
    out = " ".join(b.text for b in resp.content if b.type == "text").strip()
    out = " ".join(out.split()).strip("\"'“”")
    error = None if out else f"empty（stop_reason={resp.stop_reason}）"
    return out, seconds, usage, resp.model, error


def contact_sheet(path, rows, catalog):
    """把一題的幾列結果拼成一張縮圖總表（方便快速目視）。rows: [(標籤, hits)]"""
    from PIL import Image, ImageDraw

    w, h, pad, label_w = 132, 176, 6, 46
    sheet = Image.new("RGB", (label_w + st.SHOW_K * (w + pad) + pad, len(rows) * (h + pad) + pad), (242, 239, 232))
    draw = ImageDraw.Draw(sheet)
    for r, (label, hits) in enumerate(rows):
        y = pad + r * (h + pad)
        draw.text((4, y + h // 2), label, fill=(42, 38, 34))
        for c, hit in enumerate(hits[: st.SHOW_K]):
            item = catalog.get(hit["id"], {})
            try:
                im = Image.open(ROOT / item["image_path"])
                im.draft("RGB", (w * 2, h * 2))
                im = im.convert("RGB")
                im.thumbnail((w, h))
                x = label_w + pad + c * (w + pad)
                sheet.paste(im, (x + (w - im.width) // 2, y + (h - im.height) // 2))
            except Exception:
                pass
    sheet.save(path, quality=80)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION, help=f"prompts/rewrite_query_<版本>.md（預設 {DEFAULT_PROMPT_VERSION}）")
    ap.add_argument("--queries-version", default=DEFAULT_QUERIES_VERSION)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default=DEFAULT_EFFORT)
    ap.add_argument("--dry-run", action="store_true", help="不呼叫 API，用題庫裡手寫的英文代替改寫")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()

    import numpy as np

    prompt_name = f"rewrite_query_{args.prompt_version}"
    system = (ROOT / "prompts" / f"{prompt_name}.md").read_text(encoding="utf-8")
    queries = json.loads(
        (ROOT / "tests" / "retrieval" / f"queries_{args.queries_version}.json").read_text(encoding="utf-8")
    )["queries"]

    client = None
    if not args.dry_run:
        import anthropic
        from dotenv import load_dotenv

        load_dotenv(ROOT / "key.env")
        client = anthropic.Anthropic()

    rewrites = {}
    for q in queries:
        if args.dry_run:
            rewrites[q["id"]] = {"text": q["en"], "seconds": 0.0, "usage": {"input_tokens": 0, "output_tokens": 0}, "served_model": "dry_run", "error": None}
            continue
        try:
            text, seconds, usage, served, error = rewrite(client, args.model, args.effort, system, q["zh_tw"])
        except Exception as e:  # 只記錯誤類型，不記可能含憑證的內容
            text, seconds, usage, served, error = "", 0.0, {"input_tokens": 0, "output_tokens": 0}, None, type(e).__name__
        rewrites[q["id"]] = {"text": text, "seconds": round(seconds, 2), "usage": usage, "served_model": served, "error": error}
        print(f"  {q['id']}  {seconds:.1f}s  {text or error}", flush=True)

    ids, vectors, meta = emb.load_index()
    catalog = st.load_catalog()
    model, device, _ = emb.load_model(args.device)

    now = datetime.now(ZoneInfo("Asia/Taipei"))
    folder = f"rewrite_{args.prompt_version}" + ("_dryrun" if args.dry_run else "")
    out_dir = ROOT / "output" / folder / now.strftime("%Y%m%d-%H%M%S")
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    rel_root = st.os.path.relpath(ROOT, out_dir)

    results, parts = {}, []
    for q in queries:
        rw = rewrites[q["id"]]
        v_orig = emb.encode_queries(model, [q["zh_tw"]])
        rows = [("原句", q["zh_tw"], v_orig)]
        if rw["text"]:
            v_rw = emb.encode_queries(model, [rw["text"]])
            merged = v_orig + v_rw
            merged = merged / np.linalg.norm(merged, axis=1, keepdims=True)
            rows += [("改寫", rw["text"], v_rw), ("合併", f"{q['zh_tw']} ＋ {rw['text']}", merged)]
        r = {"zh_tw": q["zh_tw"], "rewrite": rw}
        sheet_rows = []
        parts.append(f'<h2>{html.escape(q["id"])}</h2>')
        for label, text, vec in rows:
            hits = [{"id": i, "score": round(s, 4)} for i, s in st.search(vec, vectors, ids, catalog, st.TOP_K)[0]]
            r[label] = hits
            sheet_rows.append((label, hits))
            parts.append(st.hit_row(label, text, hits, catalog, rel_root))
        if "改寫" in r:
            orig = [h["id"] for h in r["原句"]]
            r["overlap_orig_rewrite"] = round(st.jaccard(orig, [h["id"] for h in r["改寫"]]), 3)
        contact_sheet(out_dir / "sheets" / f"{q['id']}.jpg", sheet_rows, catalog)
        results[q["id"]] = r

    secs = [rw["seconds"] for rw in rewrites.values() if rw["seconds"]]
    tin = sum(rw["usage"]["input_tokens"] for rw in rewrites.values())
    tout = sum(rw["usage"]["output_tokens"] for rw in rewrites.values())
    pin, pout = PRICES.get(args.model, (None, None))
    overlaps = [r["overlap_orig_rewrite"] for r in results.values() if "overlap_orig_rewrite" in r]
    summary = {
        "prompt_version": prompt_name,
        "queries_version": f"queries_{args.queries_version}",
        "rewrite_model": "dry_run" if args.dry_run else args.model,
        "rewrite_effort": args.effort,
        "served_models": sorted({rw["served_model"] for rw in rewrites.values() if rw["served_model"]}),
        "embedding_model": emb.MODEL_ID,
        "embedding_model_revision": emb.MODEL_REVISION,
        "index_count": len(ids),
        "run_at_taipei": now.strftime("%Y-%m-%d %H:%M:%S"),
        "rewrite_errors": {k: v["error"] for k, v in rewrites.items() if v["error"]},
        "rewrite_seconds": {"median": round(statistics.median(secs), 2), "max": round(max(secs), 2)} if secs else None,
        "tokens": {"input": tin, "output": tout},
        "estimated_cost_usd": round(tin / 1e6 * pin + tout / 1e6 * pout, 4) if pin is not None else None,
        "overlap_orig_rewrite_median": round(statistics.median(overlaps), 3) if overlaps else None,
    }
    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    intro = f"""<p>改寫提示 <code>{html.escape(prompt_name)}</code>；改寫模型 <code>{html.escape(summary["rewrite_model"])}</code>（effort {html.escape(args.effort)}）；嵌入模型 <code>{html.escape(emb.MODEL_ID)}</code>；圖庫 {len(ids)} 張；{html.escape(summary["run_at_taipei"])}（台灣時間）。</p>
<p>每題三列：<b>原句</b>是直接用中文找；<b>改寫</b>是用 Claude 改寫出來的英文檢索句找；<b>合併</b>是兩邊都參考。圖下的數字是相似度。請看哪一列比較符合原句想找的東西。</p>"""
    st.report_page(out_dir, "英文改寫試驗報告", intro, "".join(parts))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("報告：", out_dir.relative_to(ROOT) / "report.html")


if __name__ == "__main__":
    main()
