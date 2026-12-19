"""從 Smithsonian Open Access API 取得 CC0 海報（需要 key.env 的 SMITHSONIAN_API_KEY，免費申請：https://api.data.gov/signup/）。

    .venv/bin/python src/fetch_smithsonian.py search            # 搜尋 poster 且媒體為 CC0 的紀錄，原樣存每頁 JSON
    .venv/bin/python src/fetch_smithsonian.py parse             # 篩出海報 → data/processed/smithsonian/records.jsonl
    .venv/bin/python src/fetch_smithsonian.py images --max 300  # 下載 CC0 圖片（長邊 1024 px）

搜尋條件：q = poster AND media_usage:"CC0"（2026-12-14 共 315 筆，含書籍、檔案等非海報）。
海報判定：objectType、Object Name 或標題含 poster／placard。
授權規則（docs/DECISIONS.md 第 6 筆）：只下載 usage.access 為 CC0 的「Images」類媒體。
key 只從 key.env 讀取，不印出、不寫進任何輸出（存檔的搜尋結果不含 key）。
API 文件：https://edan.si.edu/openaccess/apidocs/
"""

import argparse
import json
import os
import random
import re
import sys
import time
import urllib.parse
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "smithsonian"
PROCESSED = ROOT / "data" / "processed" / "smithsonian"
load_dotenv(ROOT / "key.env")

SEARCH = "https://api.si.edu/openaccess/api/v1.0/search"
QUERY = 'poster AND media_usage:"CC0"'
IDS = "https://ids.si.edu/ids/deliveryService?id={id}&max=1024"
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
ROWS = 100
DEFAULT_SLEEP = 1.0
DEFAULT_MAX_IMAGES = 300
DEFAULT_SEED = 20261214
UNITS = {  # 館別代號 → 出處標示
    "NMAAHC": "National Museum of African American History and Culture",
    "NPM": "National Postal Museum", "NMAH": "National Museum of American History",
    "CHNDM": "Cooper Hewitt, Smithsonian Design Museum", "SAAM": "Smithsonian American Art Museum",
    "NPG": "National Portrait Gallery", "SIL": "Smithsonian Libraries", "NMAI": "National Museum of the American Indian",
    "NASM": "National Air and Space Museum", "HMSG": "Hirshhorn Museum and Sculpture Garden",
}


def api_key():
    k = os.getenv("SMITHSONIAN_API_KEY")
    if not k:
        sys.exit("key.env 沒有 SMITHSONIAN_API_KEY")
    return k


def stage_search(args):
    out_dir = RAW / f"search_{today()}"
    if out_dir.exists():
        sys.exit(f"{out_dir.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    key, start, total, page = api_key(), 0, None, 0
    while total is None or start < total:
        url = SEARCH + "?" + urllib.parse.urlencode({"q": QUERY, "rows": ROWS, "start": start, "api_key": key})
        d = json.loads(get(url, accept="application/json"))
        total = d["response"]["rowCount"]
        write_new(out_dir / f"page_{page:03d}.json", json.dumps(d, ensure_ascii=False).encode())
        start += ROWS
        page += 1
        print(f"  {min(start, total)}/{total}", flush=True)
        time.sleep(args.sleep)
    print(f"完成：{total} 筆、{page} 頁 → {out_dir.relative_to(ROOT)}")


def texts(items, label=None):
    return [i.get("content") for i in (items or []) if i.get("content") and (label is None or i.get("label") == label)]


def first(xs):
    return xs[0] if xs else None


def is_poster(r):
    ft = r["content"].get("freetext", {})
    words = " ".join(texts(ft.get("objectType")) + texts(ft.get("physicalDescription"), "Object Name") + [r.get("title") or ""]).lower()
    return "poster" in words or "placard" in words


def parse_row(r):
    c = r["content"]
    ft, dn = c.get("freetext", {}), c.get("descriptiveNonRepeating", {})
    media = [m for m in dn.get("online_media", {}).get("media", [])
             if m.get("type") == "Images" and (m.get("usage") or {}).get("access") == "CC0" and m.get("idsId")]
    date_text = first(texts(ft.get("date")))
    year = re.search(r"\b(1[5-9]\d\d|20[0-2]\d)\b", date_text or "")
    creator = first([n.get("content") for n in ft.get("name", []) or []
                     if re.search(r"artist|maker|designer|creator|author|illustrator|printer", n.get("label", ""), re.I)])
    unit = r.get("unitCode")
    allowed = bool(media)
    return {
        "source": "Smithsonian",
        "source_id": dn.get("guid") or r.get("id"),
        "edan_id": r.get("id"),
        "object_number": re.sub(r"[^A-Za-z0-9._-]", "_", r.get("id") or ""),
        "unit": unit,
        "title": r.get("title"),
        "date_text": date_text,
        "year_begin": year.group(1) if year else None,
        "creator": creator,
        "description": first(texts(ft.get("notes"))),
        "dimensions": first(texts(ft.get("physicalDescription"), "Dimensions")),
        "license_url": CC0 if allowed else None,
        "license_note": None if allowed else "非 CC0 圖片（Smithsonian 未開放）",
        "image_allowed": allowed,
        "image_url": IDS.format(id=media[0]["idsId"]) if allowed else None,
        "page_url": dn.get("record_link") or dn.get("guid"),
        "credit": "Smithsonian, " + UNITS.get(unit, unit or "") + (f", {first(texts(ft.get('creditLine')))}" if ft.get("creditLine") else ""),
    }


def latest_search_dir():
    dirs = sorted(d for d in RAW.glob("search_*") if d.is_dir())
    if not dirs:
        sys.exit("找不到搜尋結果，請先跑 search 階段")
    return dirs[-1]


def stage_parse(args):
    rows = [r for p in sorted(latest_search_dir().glob("page_*.json"))
            for r in json.loads(p.read_text(encoding="utf-8"))["response"]["rows"]]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    seen, kept, allowed, units = set(), 0, 0, {}
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            if r.get("id") in seen or not is_poster(r):
                continue
            seen.add(r.get("id"))
            rec = parse_row(r)
            kept += 1
            allowed += rec["image_allowed"]
            units[rec["unit"]] = units.get(rec["unit"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"搜尋結果 {len(rows)} 筆中海報 {kept} 件 → {out.relative_to(ROOT)}；CC0 圖片 {allowed} 件、只留連結 {kept - allowed} 件")
    print("  館別：", dict(sorted(units.items(), key=lambda x: -x[1])))


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    ok = [r for r in recs if r["image_allowed"] and r["image_url"]]
    random.Random(args.seed).shuffle(ok)
    ok = ok[: args.max]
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
    ap.add_argument("stage", choices=["search", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段最多下載幾張（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"search": stage_search, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
