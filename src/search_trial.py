"""用一組查詢句試找圖，檢查嵌入檢索好不好用。

每題有繁體、簡體、英文三種寫法：把三種寫法各自找到的前幾名並排，
並算出「換語言後前 10 名重疊多少」。重疊高只代表結果穩定，不代表找得對；對不對要人看報告。

輸入：tests/retrieval/queries_<版本>.json、data/processed/embeddings/jina-clip-v2/、data/processed/catalog.jsonl
輸出：output/retrieval_<版本>/<時間>/results.json、summary.json、report.html

不呼叫任何付費 API。

用法：
    .venv/bin/python src/search_trial.py
    .venv/bin/python src/search_trial.py --query "紅色的電影海報"      # 只找一句，印在終端機
"""

import argparse
import html
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import embedding as emb  # noqa: E402

ROOT = emb.ROOT
CATALOG = ROOT / "data" / "processed" / "catalog.jsonl"
DEFAULT_QUERIES_VERSION = "v0"
LANGS = [("zh_tw", "繁體"), ("zh_cn", "簡體"), ("en", "英文")]
TOP_K = 10
SHOW_K = 8


def load_catalog():
    rows = {}
    for line in CATALOG.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows


def search(query_vecs, vectors, ids, catalog, k):
    """回傳每個查詢的前 k 名 [(id, 分數)]。跳過被標成重複副本的項目。"""
    import numpy as np

    scores = query_vecs @ vectors.T
    out = []
    for row in scores:
        order = np.argsort(-row)
        hits = []
        for j in order:
            item = catalog.get(ids[j], {})
            if item.get("duplicate_of") or item.get("excluded"):
                continue
            hits.append((ids[j], float(row[j])))
            if len(hits) >= k:
                break
        out.append(hits)
    return out


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def hit_figure(hit, rank, catalog, rel_root):
    """一張結果的縮圖卡。"""
    item = catalog.get(hit["id"], {})
    src = html.escape(f'{rel_root}/{item.get("image_path", "")}')
    title = html.escape((item.get("title") or "（無題名）")[:60])
    year = item.get("year") or "年代不明"
    return (
        f'<figure class="mount"><img src="{src}" alt="{title}">'
        f'<figcaption>{rank}. {hit["score"]:.3f}<br>{html.escape(hit["id"])}<br>{title}｜{year}</figcaption></figure>'
    )


def hit_row(label, text, hits, catalog, rel_root):
    """一列：標籤＋查詢句＋前 SHOW_K 名的縮圖。"""
    figs = "".join(hit_figure(h, i, catalog, rel_root) for i, h in enumerate(hits[:SHOW_K], 1))
    return f'<h3><span class="tag">{html.escape(label)}</span> {html.escape(text)}</h3><div class="row">{figs}</div>'


def report_page(out_dir, title, intro_html, body_html):
    """套用專案樣式的報告外框，寫成 out_dir/report.html。"""
    rel_root = os.path.relpath(ROOT, out_dir)
    doc = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="{html.escape(rel_root)}/src/ui/theme.css">
<style>
.row {{ display: grid; grid-template-columns: repeat({SHOW_K}, minmax(120px, 1fr)); gap: 12px; overflow-x: auto; align-items: start; }}
.row .mount img {{ aspect-ratio: 3 / 4; object-fit: contain; background: var(--paper-deep); }}
.row figure {{ margin: 0; }}
.row figcaption {{ font-size: 11px; line-height: 1.35; word-break: break-all; }}
h3 {{ font-size: 16px; }}
</style></head>
<body class="textured"><main class="band"><div class="wrap">
<h1>{html.escape(title)}</h1>
{intro_html}
<hr class="rule-double">
{body_html}
</div></main></body></html>"""
    (out_dir / "report.html").write_text(doc, encoding="utf-8")


def write_report(out_dir, queries, results, summary, catalog):
    rel_root = os.path.relpath(ROOT, out_dir)
    parts = []
    for q in queries:
        r = results[q["id"]]
        parts.append(f'<h2>{html.escape(q["id"])}</h2>')
        parts.append(
            f'<p class="small">前 {TOP_K} 名重疊：繁體與簡體 {r["overlap"]["zh_tw__zh_cn"]:.2f}、'
            f'繁體與英文 {r["overlap"]["zh_tw__en"]:.2f}（1 表示完全相同）</p>'
        )
        for key, label in LANGS:
            parts.append(hit_row(label, q[key], r[key], catalog, rel_root))
    intro = f"""<p>模型 <code>{html.escape(summary["model"])}</code>；圖庫 {summary["index_count"]} 張；查詢題 <code>{html.escape(summary["queries_version"])}</code> 共 {len(queries)} 題；{html.escape(summary["run_at_taipei"])}（台灣時間）。</p>
<p>每題三列，分別是繁體、簡體、英文寫法找到的前 {SHOW_K} 名；圖下的數字是相似度（越大越像）。這一頁要回答兩件事：找到的圖對不對，以及換語言後差多少。</p>
<p class="small">前 {TOP_K} 名重疊的中位數：繁體與簡體 {summary["overlap_median"]["zh_tw__zh_cn"]:.2f}、繁體與英文 {summary["overlap_median"]["zh_tw__en"]:.2f}。重疊高只代表結果穩定，不代表找得對。</p>"""
    report_page(out_dir, "嵌入檢索試找報告", intro, "".join(parts))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--queries-version", default=DEFAULT_QUERIES_VERSION)
    ap.add_argument("--query", help="只找這一句，結果印在終端機，不寫報告")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()

    ids, vectors, meta = emb.load_index()
    catalog = load_catalog()
    model, device, load_seconds = emb.load_model(args.device)
    print(f"模型載入 {load_seconds:.1f} 秒，裝置 {device}；圖庫向量 {len(ids)} 筆")

    if args.query:
        t = time.time()
        qv = emb.encode_queries(model, [args.query])
        print(f"查詢轉向量 {time.time() - t:.2f} 秒")
        for rank, (i, s) in enumerate(search(qv, vectors, ids, catalog, TOP_K)[0], 1):
            item = catalog[i]
            print(f"{rank:2d}. {s:.3f}  {i}  {(item.get('title') or '')[:50]}  {item.get('year')}")
        return

    qpath = ROOT / "tests" / "retrieval" / f"queries_{args.queries_version}.json"
    queries = json.loads(qpath.read_text(encoding="utf-8"))["queries"]

    emb.encode_queries(model, ["暖機"])  # 第一次呼叫較慢，不計入時間
    timings = []
    results = {}
    for q in queries:
        r = {}
        for key, _ in LANGS:
            t = time.time()
            qv = emb.encode_queries(model, [q[key]])
            timings.append(time.time() - t)
            hits = search(qv, vectors, ids, catalog, TOP_K)[0]
            r[key] = [{"id": i, "score": round(s, 4)} for i, s in hits]
        tw = [h["id"] for h in r["zh_tw"]]
        r["overlap"] = {
            "zh_tw__zh_cn": round(jaccard(tw, [h["id"] for h in r["zh_cn"]]), 3),
            "zh_tw__en": round(jaccard(tw, [h["id"] for h in r["en"]]), 3),
        }
        results[q["id"]] = r

    now = datetime.now(ZoneInfo("Asia/Taipei"))
    out_dir = ROOT / "output" / f"retrieval_{args.queries_version}" / now.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "model": emb.MODEL_ID,
        "model_revision": emb.MODEL_REVISION,
        "code_revision": emb.CODE_REVISION,
        "index_count": len(ids),
        "index_built_at_taipei": meta.get("built_at_taipei"),
        "queries_version": f"queries_{args.queries_version}",
        "device": device,
        "top_k": TOP_K,
        "run_at_taipei": now.strftime("%Y-%m-%d %H:%M:%S"),
        "query_encode_seconds": {
            "median": round(statistics.median(timings), 3),
            "max": round(max(timings), 3),
            "n": len(timings),
        },
        "overlap_median": {
            k: round(statistics.median(r["overlap"][k] for r in results.values()), 3)
            for k in ("zh_tw__zh_cn", "zh_tw__en")
        },
        "overlap_by_query": {qid: r["overlap"] for qid, r in results.items()},
    }
    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(out_dir, queries, results, summary, catalog)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("報告：", out_dir.relative_to(ROOT) / "report.html")


if __name__ == "__main__":
    main()
