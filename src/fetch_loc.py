"""從 Library of Congress「Free to Use and Reuse」資料集取得海報（LC Labs，不需 key）。

loc.gov 的 JSON API 目前對程式請求回傳 Cloudflare 驗證頁（不繞過），所以改用 LC Labs 官方提供、可直接下載的資料集。
每個階段都可重跑；data/raw/ 裡的檔案不覆寫。

    python3 src/fetch_loc.py meta              # 下載資料集的 metadata.csv（約 2,600 件，各主題混合）
    python3 src/fetch_loc.py parse             # 篩出海報，整理成 data/processed/loc/records.jsonl
    python3 src/fetch_loc.py images            # 下載授權允許的海報圖片（tile.loc.gov，長邊約 1024 px）

授權規則（docs/DECISIONS.md 第 13 筆，僅限 LoC 放寬第 6 筆）：
Free to Use 系列中，權利欄位寫明「No known restrictions on publication」的作品才下載圖片，其餘只留連結。

資料集說明：https://data.labs.loc.gov/free-to-use/
API 速率規範：https://www.loc.gov/apis/json-and-yaml/working-within-limits/（Image Services 每分鐘 150 次）
"""

import argparse
import csv
import html
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "loc"
PROCESSED = ROOT / "data" / "processed" / "loc"

META_URL = "https://data.labs.loc.gov/free-to-use/metadata.csv"
OK_RIGHTS = "no known restrictions on publication"
DEFAULT_SLEEP = 1.0       # Image Services 上限每分鐘 150 次，這裡每分鐘 60 次


def clean(v):
    v = html.unescape(re.sub(r"<[^>]+>", " ", v or ""))
    return re.sub(r"\s+", " ", v).strip() or None


def is_poster(r):
    return "poster" in " ".join((r.get("Genre", ""), r.get("Original_format", ""), r.get("Title", ""), r.get("Set", ""))).lower()


def stage_meta(args):
    out = RAW / f"free_to_use_metadata_{today()}.csv"
    if out.exists():
        sys.exit(f"{out.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    write_new(out, get(META_URL, accept="text/csv"))
    print(f"完成 → {out.relative_to(ROOT)}")


def pick_image(preview):
    """Preview_url 可能有多個（以 | 分隔），每個帶 #h=..&w=..；取長邊最接近且不超過 1024 的。"""
    best = None
    for u in (preview or "").split("|"):
        u = u.strip()
        m = re.search(r"#h=(\d+)&w=(\d+)", u)
        if not u or not m:
            continue
        edge = max(int(m.group(1)), int(m.group(2)))
        if edge <= 1100 and (best is None or edge > best[0]):
            best = (edge, u.split("#")[0])
    return best[1] if best else None


def parse_row(r):
    item = (r.get("Id") or "").replace("http://", "https://")
    num = (r.get("Lccn") or "").strip() or re.sub(r".*/item/([^/]+)/?$", r"\1", item)
    rights = clean(r.get("Rights"))
    allowed = OK_RIGHTS in (rights or "").lower()
    image_url = pick_image(r.get("Preview_url"))
    m = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", r.get("Date") or r.get("Date_text") or "")
    return {
        "source": "Library of Congress",
        "source_id": item,
        "object_number": re.sub(r"[^A-Za-z0-9._-]", "_", num),
        "call_number": clean(r.get("Call_number")),
        "title": clean(r.get("Title")),
        "date_text": clean(r.get("Date_text")) or clean(r.get("Date")),
        "year_begin": m.group(1) if m else None,
        "creator": clean(r.get("Creators_names")),
        "description": clean(r.get("Description")),
        "dimensions": clean(r.get("Medium")),
        "set": clean(r.get("Set")),
        "license_url": None,
        "license_note": "LoC Free to Use：No known restrictions on publication" if allowed else (rights or "權利說明不明")[:200],
        "image_allowed": allowed and bool(image_url),
        "image_url": image_url if allowed else None,
        "page_url": item,
        "credit": "Library of Congress, Prints & Photographs Division",
    }


def stage_parse(args):
    files = sorted(RAW.glob("free_to_use_metadata_*.csv"))
    if not files:
        sys.exit("找不到 metadata，請先跑 meta 階段")
    with files[-1].open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if is_poster(r)]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    recs = [parse_row(r) for r in rows]
    with out.open("w", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    allowed = sum(r["image_allowed"] for r in recs)
    print(f"{files[-1].name}：海報 {len(recs)} 件 → {out.relative_to(ROOT)}；可下載圖片 {allowed} 件，只留連結 {len(recs) - allowed} 件")


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    ok = [r for r in recs if r["image_allowed"]][: args.max] if args.max else [r for r in recs if r["image_allowed"]]
    got = skipped = failed = 0
    for n, r in enumerate(ok, 1):
        path = RAW / "images" / f"{r['object_number']}.jpg"
        if path.exists():
            skipped += 1
            continue
        try:
            write_new(path, get(r["image_url"], accept="image/jpeg"))
            got += 1
        except Exception as e:
            failed += 1
            print(f"  失敗 {r['object_number']}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        if n % 50 == 0:
            print(f"  {n}/{len(ok)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
        time.sleep(args.sleep)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["meta", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--max", type=int, default=0, help="images 階段最多下載幾張（預設 0 = 全部可下載者）")
    args = ap.parse_args()
    {"meta": stage_meta, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
