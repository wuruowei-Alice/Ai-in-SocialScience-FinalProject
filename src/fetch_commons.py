"""從 Wikimedia Commons 取得海報（MediaWiki API，不需 key）。

每個階段都可重跑；data/raw/ 裡的檔案不覆寫。

    python3 src/fetch_commons.py pages              # 逐分類抓檔案清單與授權詮釋資料（每批 50 件，原樣存檔）
    python3 src/fetch_commons.py parse              # 去重、判斷授權，整理成 data/processed/commons/records.jsonl
    python3 src/fetch_commons.py images --max 300   # 只下載授權允許的圖片（Commons 縮圖，長邊 1024 px）

授權規則（docs/DECISIONS.md 第 6、12 筆）：依每個檔案 extmetadata 的 License 欄位判斷，
只收公有領域（pd）、CC0、CC BY；CC BY-SA、NC、不明或非自由授權只留連結。

API：https://commons.wikimedia.org/w/api.php
使用規範：https://foundation.wikimedia.org/wiki/Policy:User-Agent_policy
"""

import argparse
import html
import json
import random
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "commons"
PROCESSED = ROOT / "data" / "processed" / "commons"

API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia User-Agent 政策要求附上專案網址或聯絡方式（只放公開 repo 網址，不放個人資料）
USER_AGENT = "AISS115-poster-reference/0.2 (https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject; educational, non-commercial) python-urllib"
DEFAULT_CATEGORIES = ["Posters", "Art_Nouveau_posters", "Posters_in_the_Library_of_Congress"]
FIELDS = "ObjectName|DateTimeOriginal|Artist|ImageDescription|LicenseShortName|License|LicenseUrl|Credit|UsageTerms"
DEFAULT_SLEEP = 3.0       # 每批要產生縮圖網址，太快會收到 429
DEFAULT_MAX_IMAGES = 300
IMAGE_SLEEP = 5.0         # upload.wikimedia.org 縮圖有速率限制，每 5 秒一張
DEFAULT_SEED = 20261214
ALLOWED = re.compile(r"^(pd|cc0|cc-by-\d(\.\d)?)$")   # 不含 cc-by-sa、nc、nd


def query_url(category, cont):
    params = {
        "action": "query", "format": "json", "maxlag": "5",
        "generator": "categorymembers", "gcmtitle": f"Category:{category}", "gcmtype": "file", "gcmlimit": "50",
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1024", "iiurlheight": "1024", "iiextmetadatafilter": FIELDS,
    }
    params.update(cont or {})
    return API + "?" + urllib.parse.urlencode(params)


def polite_get_json(url, waits=(60, 120, 300)):
    """Commons 回 429（請放慢）時，照 Retry-After 或 1、2、5 分鐘等待後重試；仍失敗就停止。"""
    import urllib.error
    for i, w in enumerate((0,) + waits):
        if w:
            print(f"  收到 429，等待 {w} 秒後重試", flush=True)
            time.sleep(w)
        try:
            return json.loads(get(url, accept="application/json", user_agent=USER_AGENT))
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == len(waits):
                raise
            ra = e.headers.get("Retry-After")
            if ra and ra.isdigit():
                time.sleep(int(ra))


def stage_pages(args):
    folder = RAW / f"pages_{today()}"
    for cat in args.category:
        cont, n = None, 0
        while True:
            path = folder / f"{cat}_{n:03d}.json"
            if path.exists():   # 已抓過：讀出 continue 接著抓
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = polite_get_json(query_url(cat, cont))
                if "error" in data:
                    sys.exit(f"API 錯誤：{data['error'].get('code')}（{cat} 第 {n} 批）")
                write_new(path, json.dumps(data, ensure_ascii=False).encode())
                time.sleep(args.sleep)
            got = len((data.get("query") or {}).get("pages") or {})
            print(f"  {cat} 第 {n} 批：{got} 件", flush=True)
            cont = data.get("continue")
            n += 1
            if not cont:
                break
    print(f"完成 → {folder.relative_to(ROOT)}")


def text(v):
    """extmetadata 的值常含 HTML，去標籤、合併空白。"""
    v = re.sub(r"(?s)<div style=\"display: none;\">.*?</div>", "", v or "")
    v = html.unescape(re.sub(r"<[^>]+>", " ", v))
    return re.sub(r"\s+", " ", v).strip() or None


def parse_page(p):
    ii = (p.get("imageinfo") or [{}])[0]
    meta = {k: v.get("value") for k, v in (ii.get("extmetadata") or {}).items()}
    lic = (meta.get("License") or "").strip().lower()
    allowed = bool(ALLOWED.match(lic)) and bool(ii.get("thumburl"))
    date = text(meta.get("DateTimeOriginal"))
    m = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", date or "")
    title = text(meta.get("ObjectName")) or re.sub(r"\.[a-z]+$", "", p["title"].removeprefix("File:"), flags=re.I)
    return {
        "source": "Wikimedia Commons",
        "source_id": f"commons:{p['pageid']}",
        "object_number": str(p["pageid"]),
        "file_title": p["title"],
        "title": title,
        "date_text": date,
        "year_begin": m.group(1) if m else None,
        "creator": text(meta.get("Artist")),
        "description": text(meta.get("ImageDescription")),
        "dimensions": None,
        "license_url": meta.get("LicenseUrl") or None,   # pd 通常沒有網址，靠 license_note 標示
        "license_note": text(meta.get("LicenseShortName")) or None,
        "license_code": lic or None,
        "image_allowed": allowed,
        "image_url": ii.get("thumburl") if allowed else None,
        "page_url": ii.get("descriptionurl"),
        "credit": "Wikimedia Commons" + (f"；{text(meta.get('Credit'))}" if meta.get("Credit") else ""),
        "categories_seen": [],
    }


def stage_parse(args):
    folders = sorted(RAW.glob("pages_*"))
    if not folders:
        sys.exit("找不到 pages，請先跑 pages 階段")
    recs, cats = {}, {}
    for f in sorted(folders[-1].glob("*.json")):
        cat = f.stem.rsplit("_", 1)[0]
        for p in ((json.loads(f.read_text(encoding="utf-8")).get("query") or {}).get("pages") or {}).values():
            if p.get("missing") is not None or not p.get("imageinfo"):
                continue
            r = recs.get(p["pageid"]) or parse_page(p)
            r["categories_seen"] = sorted(set(r["categories_seen"]) | {cat})
            recs[p["pageid"]] = r
    # 同一件作品常同時有 .tif 與 .jpg：以去掉副檔名的檔名去重，優先留 jpg
    by_stem = {}
    for r in recs.values():
        stem = re.sub(r"\.(jpe?g|tiff?|png|gif|webp|pdf|djvu|svg)$", "", r["file_title"], flags=re.I).lower()
        keep = by_stem.get(stem)
        if keep is None or (not keep["file_title"].lower().endswith((".jpg", ".jpeg")) and r["file_title"].lower().endswith((".jpg", ".jpeg"))):
            by_stem[stem] = r
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    lic = {}
    with out.open("w", encoding="utf-8") as f:
        for r in by_stem.values():
            lic[r["license_code"]] = lic.get(r["license_code"], 0) + 1
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    allowed = sum(r["image_allowed"] for r in by_stem.values())
    print(f"檔案 {len(recs)} 件，去重後 {len(by_stem)} 件 → {out.relative_to(ROOT)}；授權允許 {allowed} 件")
    for k, n in sorted(lic.items(), key=lambda x: -x[1])[:12]:
        print(f"  {n:5d}  {k}")


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    ok = [r for r in recs if r["image_allowed"]]
    random.Random(args.seed).shuffle(ok)
    ok = ok[: args.max]
    got = skipped = failed = 0
    for n, r in enumerate(ok, 1):
        path = RAW / "images" / f"{r['object_number']}.jpg"
        if path.exists():
            skipped += 1
            continue
        for attempt in range(4):
            try:
                write_new(path, get(r["image_url"], accept="image/jpeg", retries=1, user_agent=USER_AGENT))
                got += 1
                break
            except Exception as e:
                if getattr(e, "code", None) == 429 and attempt < 3:
                    wait = 60 * (attempt + 1)
                    print(f"  429（請放慢），等待 {wait} 秒", flush=True)
                    time.sleep(wait)
                    continue
                failed += 1
                print(f"  失敗 {r['object_number']}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
                break
        if n % 50 == 0:
            print(f"  {n}/{len(ok)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
        time.sleep(max(args.sleep, IMAGE_SLEEP))
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["pages", "parse", "images"])
    ap.add_argument("--category", nargs="+", default=DEFAULT_CATEGORIES, help=f"要抓的分類（預設 {DEFAULT_CATEGORIES}）")
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段最多下載幾張（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"pages": stage_pages, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
