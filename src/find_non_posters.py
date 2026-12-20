"""用已算好的圖片向量（jina-clip-v2）做零樣本分類，找出圖庫裡「可能不是海報」的圖，產生人工檢查頁。

做法：把每張圖的向量和一組文字描述比相似度（「海報」類 vs「不是海報」類，例如展場照片、織品、空白紙背、
裱框書法），換算成機率後，「不是海報」類的機率總和就是 non_poster_score。分數高的列進檢查頁，由人決定要不要排除。

這支程式只產生候選，不改目錄、不刪資料。人工確認要排除的 ID 另外記在排除清單裡。
分數是模型的猜測，不是事實；門檻與描述詞都是我訂的，沒有文獻依據。

用法：
  .venv/bin/python src/find_non_posters.py            # 預設列出分數最高的 150 張
  .venv/bin/python src/find_non_posters.py --top 300
  .venv/bin/python src/find_non_posters.py --start 151 --top 300   # 只列第 151–300 名（前面已檢查過）
檢查頁不列已在目錄標 excluded 的項目（名次仍照全部圖片算，所以和先前的檢查頁名次一致）。
輸出：output/non_poster_scan_v0/<時間>/candidates.csv、review.html、scores.jsonl（全部圖片的分數）
"""

import argparse
import csv
import html
import json
import time
from pathlib import Path

import numpy as np

import embedding as emb

ROOT = emb.ROOT
CATALOG = ROOT / "data" / "processed" / "catalog.jsonl"
OUT_BASE = ROOT / "output" / "non_poster_scan_v0"
SCAN_VERSION = "non_poster_scan_v0"
DEFAULT_TOP = 150
LOGIT_SCALE = 100.0  # CLIP 類模型零樣本分類慣用的溫度；沒有針對本圖庫調過

POSTER_PROMPTS = [
    "a poster",
    "an illustrated advertising poster with text",
    "a typographic poster with only lettering",
    "an exhibition or concert poster",
    "a political or propaganda poster",
    "a printed placard or public notice",
]
NON_POSTER_PROMPTS = {
    "展場或室內照片": "a photograph of a room or exhibition space",
    "建築或牆面照片": "a photograph of a building, wall or tiles",
    "人物照片": "a photograph of people",
    "織品": "a piece of textile or fabric",
    "空白紙或紙背": "a blank sheet of paper or the back of a sheet",
    "捲起或摺起的紙": "a rolled or folded paper object",
    "裱框作品": "a framed artwork hanging on a wall",
    "書法": "Chinese or Japanese calligraphy scroll",
    "書頁或密集文字": "a book page with dense small text",
    "立體物件": "a three-dimensional object or sculpture",
    "地圖": "a map",
    "郵票或小卡": "a postage stamp or small card",
}


def read_catalog():
    items = {}
    with open(CATALOG, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            items[r["id"]] = r
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=DEFAULT_TOP, help="列到第幾名（含）")
    ap.add_argument("--start", type=int, default=1, help="從第幾名開始列（含）")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()

    ids, vectors, meta = emb.load_index()
    catalog = read_catalog()
    model, device, load_s = emb.load_model(args.device)
    labels = list(NON_POSTER_PROMPTS)
    texts = POSTER_PROMPTS + [NON_POSTER_PROMPTS[k] for k in labels]
    tv = emb.encode_queries(model, texts)

    logits = LOGIT_SCALE * (vectors @ tv.T)
    logits -= logits.max(axis=1, keepdims=True)
    prob = np.exp(logits)
    prob /= prob.sum(axis=1, keepdims=True)
    n_pos = len(POSTER_PROMPTS)
    non = prob[:, n_pos:]
    score = non.sum(axis=1)
    top_label = [labels[i] for i in non.argmax(axis=1)]

    out = OUT_BASE / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=False)
    with open(out / "scores.jsonl", "w", encoding="utf-8") as f:
        for i, item_id in enumerate(ids):
            f.write(json.dumps({"id": item_id, "non_poster_score": round(float(score[i]), 4),
                                "top_non_poster_label": top_label[i], "scan_version": SCAN_VERSION},
                               ensure_ascii=False) + "\n")

    order = np.argsort(-score)
    rows = []
    for rank, i in enumerate(order, 1):
        if rank < args.start:
            continue
        if rank > args.top:
            break
        item = catalog.get(ids[i], {})
        if item.get("excluded"):
            continue
        rows.append({
            "rank": rank, "id": ids[i], "non_poster_score": round(float(score[i]), 3),
            "top_non_poster_label": top_label[i], "source": item.get("source", ""),
            "title": (item.get("title") or "")[:120], "image_path": item.get("image_path", ""),
            "page_url": item.get("page_url", ""),
        })
    with open(out / "candidates.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) + ["exclude"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "exclude": ""})

    cards = []
    for r in rows:
        img = "../../../" + r["image_path"] if r["image_path"] else ""
        cards.append(
            f'<label class="card"><input type="checkbox" value="{html.escape(r["id"])}">'
            f'<img loading="lazy" src="{html.escape(img)}">'
            f'<div><b>#{r["rank"]}</b> {r["non_poster_score"]:.2f}・{html.escape(r["top_non_poster_label"])}</div>'
            f'<div class="id">{html.escape(r["id"])}</div>'
            f'<div class="t"><a href="{html.escape(r["page_url"])}" target="_blank">{html.escape(r["title"])}</a></div></label>'
        )
    page = f"""<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>可能不是海報的圖：人工檢查</title>
<style>body{{font-family:serif;background:#f4f1ea;margin:24px}}.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px}}
.card{{background:#fff;padding:8px;font-size:12px;cursor:pointer;border:2px solid transparent}}.card:has(input:checked){{border-color:#b33}}
.card img{{width:100%;height:180px;object-fit:contain;background:#ddd}}.id{{font-family:monospace;color:#666}}.t{{max-height:3em;overflow:hidden}}
#bar{{position:sticky;top:0;background:#f4f1ea;padding:8px 0}}</style>
<h1>可能不是海報的圖（{SCAN_VERSION}，第 {args.start}–{args.top} 名，不含已排除，共 {len(rows)} 張）</h1>
<p>分數是模型猜的「不是海報」機率，標籤是最像的非海報類別。勾選確定不是海報的圖，按下方按鈕下載排除清單。</p>
<div id="bar"><button onclick="dl()">下載勾選的 ID（exclude_ids.txt）</button> 已勾選 <span id="n">0</span> 張</div>
<div class="grid">{''.join(cards)}</div>
<script>
document.addEventListener('change',()=>document.getElementById('n').textContent=document.querySelectorAll('input:checked').length);
function dl(){{const ids=[...document.querySelectorAll('input:checked')].map(x=>x.value).join('\\n')+'\\n';
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([ids],{{type:'text/plain'}}));a.download='exclude_ids.txt';a.click();}}
</script></html>"""
    (out / "review.html").write_text(page, encoding="utf-8")

    print(f"模型 {meta.get('model', emb.MODEL_ID)}，{device}，載入 {load_s:.1f} 秒；圖片 {len(ids)} 張")
    for t in (0.5, 0.7, 0.9):
        print(f"non_poster_score ≥ {t}：{int((score >= t).sum())} 張")
    print(f"輸出：{out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
