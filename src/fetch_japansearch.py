"""從 Japan Search（ジャパンサーチ，日本官方跨館聯合目錄）取得開放授權的日本海報（免 key）。

    .venv/bin/python src/fetch_japansearch.py search    # 搜尋「ポスター」，依授權 CC BY／CC0／PDM 各查一次，原樣存每頁 JSON
    .venv/bin/python src/fetch_japansearch.py search-type  # 抓機構標為「海報」種類（f-type=poster）的全部項目，不分授權
    .venv/bin/python src/fetch_japansearch.py parse     # 篩出海報 → data/processed/japansearch/records.jsonl
    .venv/bin/python src/fetch_japansearch.py images    # 下載圖片並縮到長邊 1024 px

搜尋條件一（search）：keyword=ポスター、f-contents=image、f-rights 依序為 ccby、cc0、pdm（2026-12-14 共 55＋7＋2 筆）。
搜尋條件二（search-type）：f-type=poster，不分授權（2026-12-14 共 4,860 筆）。API 只能翻到第 1,000 筆左右，
  所以依 f-rights → f-db → f-caccess → f-tempo 逐層切開，每組少於 1,000 筆再翻頁；最後核對總數。
圖片只下載權利代碼 ccby、cc0、pdm 的項目；其他（incr 仍有著作權、nocr_cont 契約限制、uneval 未評估等）
  只建檔留連結（docs/DECISIONS.md 第 6、15、17 筆）。
metadata 授權（Japan Search /api/database/<db> 的 metadataRights）：syozo、aokenshida_doc 為 CC0，
  tokyomuseumcolection 為 CC BY 4.0；未標示的資料庫依 Japan Search 規定視為 CC0。
海報判定：search-type 的項目以機構分類為準；search 的項目看標題含「ポスタ」或說明含「ポスター」。
圖片放在各提供機構自己的伺服器（contentsUrl，沒有就用 thumbnailUrl），下載後用 Pillow 縮到長邊 1024 px。
API 文件：https://jpsearch.go.jp/static/developer/webapi/ja.html
權利代碼說明：https://jpsearch.go.jp/policy/available-rights-statements
"""

import argparse
import io
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "japansearch"
PROCESSED = ROOT / "data" / "processed" / "japansearch"

SEARCH = "https://jpsearch.go.jp/api/item/search/jps-cross"
KEYWORD = "ポスター"
RIGHTS = {  # Japan Search 權利代碼 → 授權網址
    "ccby": "https://creativecommons.org/licenses/by/4.0/",
    "cc0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "pdm": "https://creativecommons.org/publicdomain/mark/1.0/",
}
ROWS = 100
WINDOW = 1000          # API 翻頁上限（from 超過約 1,000 會回 e-search-limit-error）
SPLIT_FACETS = [("rights", "f-rights"), ("db", "f-db"), ("contents", "f-caccess"), ("tempo", "f-tempo")]
DEFAULT_SLEEP = 1.0
MAX_BYTES = 60 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 300_000_000


def stage_search(args):
    out_dir = RAW / f"search_{today()}"
    if out_dir.exists():
        sys.exit(f"{out_dir.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    for code in RIGHTS:
        start, total, page = 0, None, 0
        while total is None or start < total:
            params = {"keyword": KEYWORD, "f-contents": "image", "f-rights": code, "size": ROWS, "from": start}
            d = json.loads(get(SEARCH + "?" + urllib.parse.urlencode(params), accept="application/json"))
            total = d.get("hit", 0)
            if not d.get("list"):
                break
            write_new(out_dir / f"{code}_{page:03d}.json", json.dumps(d, ensure_ascii=False).encode())
            start += ROWS
            page += 1
            time.sleep(args.sleep)
        print(f"  {code}: {total} 筆、{page} 頁", flush=True)
    print(f"完成 → {out_dir.relative_to(ROOT)}")


def jps(params):
    return json.loads(get(SEARCH + "?" + urllib.parse.urlencode(params), accept="application/json"))


def collect(filters, depth, out, sleep):
    """filters 結果少於 WINDOW 就翻頁全抓；否則依下一個 facet 切開。回傳實際抓到的件數。"""
    d = jps({**filters, "size": 1})
    hit = d.get("hit", 0)
    if hit <= WINDOW:
        got, start = 0, 0
        while start < hit:
            page = jps({**filters, "size": ROWS, "from": start})
            out.append((dict(filters), page))
            got += len(page.get("list", []))
            start += ROWS
            time.sleep(sleep)
        return got
    if depth >= len(SPLIT_FACETS):
        print(f"  無法再切：{filters} 有 {hit} 筆，超過翻頁上限", flush=True)
        return 0
    key, param = SPLIT_FACETS[depth]
    counts = next((f["counts"] for f in d.get("facets", []) if f["key"] == key), {})
    if key == "contents":   # contents facet 混了 f-contents 與 f-caccess 的值，只取 access 類
        counts = {k: v for k, v in counts.items() if k in ("internet", "not_exist", "restricted", "iiif")}
    got = 0
    for value, n in counts.items():
        if n:
            got += collect({**filters, param: value}, depth + 1, out, sleep)
    if got < hit:
        print(f"  {filters}：共 {hit} 筆，切開後只抓到 {got} 筆（缺 {hit - got} 筆沒有 {key} 欄位）", flush=True)
    return got


def stage_search_type(args):
    out_dir = RAW / f"search_typeposter_{today()}"
    if out_dir.exists():
        sys.exit(f"{out_dir.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    total = jps({"f-type": "poster", "size": 1}).get("hit")
    pages = []
    got = collect({"f-type": "poster"}, 0, pages, args.sleep)
    for i, (filters, page) in enumerate(pages):
        page["_query"] = filters      # 記下這一頁是用哪組條件查的
        write_new(out_dir / f"page_{i:03d}.json", json.dumps(page, ensure_ascii=False).encode())
    ids = {it["id"] for _, p in pages for it in p.get("list", [])}
    print(f"完成：海報類共 {total} 筆，抓到 {got} 筆（不重複 {len(ids)} 筆）、{len(pages)} 頁 → {out_dir.relative_to(ROOT)}")


def first(xs):
    return xs[0] if isinstance(xs, list) and xs else (xs or None)


def is_poster(c):
    return bool(re.search(r"ポスタ", c.get("title") or "")) or "ポスター" in (c.get("description") or "")


def parse_item(it, typed=False):
    c = it["common"]
    code = c.get("contentsRightsType")
    image_url = first(c.get("contentsUrl")) or first(c.get("thumbnailUrl"))
    allowed = code in RIGHTS and bool(image_url)
    temporal = first(c.get("temporal"))
    year = re.search(r"\b(1[6-9]\d\d|20[0-2]\d)\b", temporal or "")
    provider = c.get("provider") or c.get("ownerOrg")
    return {
        "source": "Japan Search",
        "source_id": "https://jpsearch.go.jp/item/" + it["id"],
        "jps_id": it["id"],
        "object_number": re.sub(r"[^A-Za-z0-9._-]", "_", it["id"]),
        "title": c.get("title"),
        "date_text": temporal,
        "year_begin": year.group(1) if year else None,
        "creator": first(c.get("contributor")),
        "description": c.get("description"),
        "dimensions": None,
        "data_provider": provider,
        "rights_code": code,
        "license_url": RIGHTS.get(code),
        "license_note": None if code in RIGHTS else f"Japan Search 權利代碼 {code}（不在允許範圍）",
        "image_allowed": allowed,
        "image_url": image_url if allowed else None,
        "image_is_thumbnail": allowed and not c.get("contentsUrl"),
        "database": c.get("database"),
        "jps_type_poster": typed,
        "page_url": c.get("linkUrl") or "https://jpsearch.go.jp/item/" + it["id"],
        "credit": f"{provider} via Japan Search",
    }


def latest(pattern):
    dirs = sorted(d for d in RAW.glob(pattern) if d.is_dir())
    return dirs[-1] if dirs else None


def stage_parse(args):
    kw_dir, type_dir = latest("search_2*"), latest("search_typeposter_*")
    if not kw_dir and not type_dir:
        sys.exit("找不到搜尋結果，請先跑 search 或 search-type 階段")
    typed = [it for p in sorted(type_dir.glob("*.json")) for it in json.loads(p.read_text(encoding="utf-8")).get("list", [])] if type_dir else []
    keyword = [it for p in sorted(kw_dir.glob("*.json")) for it in json.loads(p.read_text(encoding="utf-8")).get("list", [])] if kw_dir else []
    typed_ids = {it["id"] for it in typed}
    items = [(it, True) for it in typed] + [(it, False) for it in keyword if it["id"] not in typed_ids]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    seen, kept, allowed, dropped, by = set(), 0, 0, [], {}
    with out.open("w", encoding="utf-8") as f:
        for it, is_typed in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if not is_typed and not is_poster(it["common"]):
                dropped.append(it["common"].get("title"))
                continue
            rec = parse_item(it, is_typed)
            kept += 1
            allowed += rec["image_allowed"]
            by[rec["rights_code"]] = by.get(rec["rights_code"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"搜尋結果 {len(seen)} 筆中海報 {kept} 件 → {out.relative_to(ROOT)}；可下載圖片 {allowed} 件；授權 {by}")
    if dropped:
        print(f"  非海報略過 {len(dropped)} 筆：{dropped[:10]}")


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    got = skipped = failed = 0
    for r in recs:
        if not (r["image_allowed"] and r["image_url"]):
            continue
        path = RAW / "images" / f"{r['object_number']}.jpg"
        if path.exists():
            skipped += 1
            continue
        try:
            data = get(r["image_url"], accept="image/*")
            if len(data) > MAX_BYTES:
                raise ValueError("檔案過大")
            im = Image.open(io.BytesIO(data))
            im.thumbnail((1024, 1024))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=88)
            write_new(path, buf.getvalue())
            got += 1
        except Exception as e:
            failed += 1
            print(f"  失敗 {r['object_number']}（{r['data_provider']}）: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        time.sleep(args.sleep)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["search", "search-type", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    args = ap.parse_args()
    {"search": stage_search, "search-type": stage_search_type, "parse": stage_parse,
     "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
