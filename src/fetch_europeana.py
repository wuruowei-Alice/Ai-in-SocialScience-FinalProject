"""從 Europeana Search API 取得開放授權的海報（需要 key.env 的 EUROPEANA_API_KEY，免費 Personal key）。

    .venv/bin/python src/fetch_europeana.py search            # 搜尋海報（只要 CC0／PDM／CC BY），原樣存每頁 JSON
    .venv/bin/python src/fetch_europeana.py parse             # 逐件確認授權 → data/processed/europeana/records.jsonl
    .venv/bin/python src/fetch_europeana.py images --max 200  # 分散機構抽樣，下載並縮到長邊 1024 px

搜尋條件：proxy_dc_type:(poster OR affiche OR plakat OR affisch)，TYPE:IMAGE，RIGHTS 限 CC0、PDM、CC BY
（2026-12-14 共約 5,800 筆）。授權規則見 docs/DECISIONS.md 第 6、12 筆：parse 時再逐件比對 rights，
CC BY-SA、NC 等不在允許範圍的一律只留連結。
圖片來自各提供機構自己的伺服器（edmIsShownBy），下載後用 Pillow 縮到長邊 1024 px 再存。
原圖主機以 robots.txt 禁止程式抓取（ROBOTS_BLOCKED，如愛沙尼亞的 www.muis.ee）或下載失敗時，
改用 Europeana 官方縮圖服務（長邊約 400 px），並記在 image_log.jsonl 與 records 的 image_variant 欄位。
key 只從 key.env 讀取，不印出、不寫進任何輸出。
API 文件：https://europeana.atlassian.net/wiki/spaces/EF/pages/2385739812/Search+API+Documentation
"""

import argparse
import hashlib
import io
import json
import os
import random
import re
import sys
import time
import urllib.parse
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "europeana"
PROCESSED = ROOT / "data" / "processed" / "europeana"
load_dotenv(ROOT / "key.env")

SEARCH = "https://api.europeana.eu/record/v2/search.json"
QUERY = "proxy_dc_type:(poster OR affiche OR plakat OR affisch)"
RIGHTS_QF = "(RIGHTS:*publicdomain/zero* OR RIGHTS:*publicdomain/mark* OR RIGHTS:*licenses/by/*)"
ALLOWED = re.compile(r"creativecommons\.org/(publicdomain/(zero|mark)/|licenses/by/\d)")
ROWS = 100
DEFAULT_SLEEP = 1.0
DEFAULT_MAX_IMAGES = 200
DEFAULT_PER_PROVIDER = 20      # 每個提供機構最多幾張，避免某一館佔滿
DEFAULT_SEED = 20261214
MAX_BYTES = 60 * 1024 * 1024
# Europeana 官方縮圖服務（長邊約 400 px）：原圖主機禁止程式抓取或下載失敗時改用
THUMB = "https://api.europeana.eu/thumbnail/v3/400/{md5}"
# robots.txt 明確禁止程式抓取的圖片主機，不請求原圖、直接用官方縮圖（www.muis.ee：Disallow: /*/*）
ROBOTS_BLOCKED = {"www.muis.ee"}
IMAGE_LOG = PROCESSED / "image_log.jsonl"   # 每張圖用的是原圖或縮圖
Image.MAX_IMAGE_PIXELS = 300_000_000


def api_key():
    k = os.getenv("EUROPEANA_API_KEY")
    if not k:
        sys.exit("key.env 沒有 EUROPEANA_API_KEY")
    return k


def stage_search(args):
    out_dir = RAW / f"search_{today()}"
    if out_dir.exists():
        sys.exit(f"{out_dir.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    key, cursor, page, n, total = api_key(), "*", 0, 0, None
    while cursor:
        params = {"query": QUERY, "qf": ["TYPE:IMAGE", RIGHTS_QF], "rows": ROWS, "cursor": cursor,
                  "profile": "rich", "wskey": key}
        d = json.loads(get(SEARCH + "?" + urllib.parse.urlencode(params, doseq=True), accept="application/json"))
        if not d.get("success"):
            sys.exit(f"搜尋失敗：{d.get('error', '未知錯誤')}")
        d.pop("apikey", None)  # 回應會回傳 key，存檔前移除
        total = d.get("totalResults")
        items = d.get("items") or []
        if not items:
            break
        # guid 與 link 欄位的網址也夾帶 key（utm_campaign、wskey），存檔前一律遮掉
        text = json.dumps(d, ensure_ascii=False).replace(key, "REDACTED")
        write_new(out_dir / f"page_{page:03d}.json", text.encode())
        n += len(items)
        page += 1
        cursor = d.get("nextCursor")
        print(f"  {n}/{total}", flush=True)
        time.sleep(args.sleep)
    print(f"完成：{n} 筆、{page} 頁 → {out_dir.relative_to(ROOT)}")


def first(xs):
    return xs[0] if isinstance(xs, list) and xs else (xs or None)


def lang_first(d, *langs):
    if not isinstance(d, dict):
        return None
    for l in langs:
        if d.get(l):
            return d[l][0]
    return first(next(iter(d.values()), None))


def parse_item(it):
    rights = first(it.get("rights"))
    allowed = bool(rights and ALLOWED.search(rights)) and bool(it.get("edmIsShownBy"))
    year = first(it.get("year"))
    page = (first(it.get("guid")) or "").split("?")[0]   # 去掉 utm 追蹤參數
    title = lang_first(it.get("dcTitleLangAware"), "en", "def") or first(it.get("title"))
    return {
        "source": "Europeana",
        "source_id": "http://data.europeana.eu/item" + it["id"],
        "europeana_id": it["id"],
        "object_number": re.sub(r"[^A-Za-z0-9._-]", "_", it["id"].strip("/")),
        "title": title,
        "date_text": year,
        "year_begin": year if year and re.fullmatch(r"\d{4}", str(year)) else None,
        "creator": first(it.get("dcCreator")),
        "description": lang_first(it.get("dcDescriptionLangAware"), "en", "def") or first(it.get("dcDescription")),
        "dimensions": None,
        "country": first(it.get("country")),
        "data_provider": first(it.get("dataProvider")),
        "license_url": rights,
        "license_note": None,
        "image_allowed": allowed,
        "image_url": first(it.get("edmIsShownBy")) if allowed else None,
        "thumbnail_url": THUMB.format(md5=hashlib.md5(first(it.get("edmIsShownBy")).encode()).hexdigest())
                         if allowed else None,
        "page_url": page,
        "credit": f"{first(it.get('dataProvider')) or '提供機構不明'} via Europeana",
    }


def latest_search_dir():
    dirs = sorted(d for d in RAW.glob("search_*") if d.is_dir())
    if not dirs:
        sys.exit("找不到搜尋結果，請先跑 search 階段")
    return dirs[-1]


def stage_parse(args):
    items = [it for p in sorted(latest_search_dir().glob("page_*.json"))
             for it in json.loads(p.read_text(encoding="utf-8")).get("items", [])]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    variants = {}
    if IMAGE_LOG.exists():
        for l in IMAGE_LOG.open(encoding="utf-8"):
            e = json.loads(l)
            variants[e["object_number"]] = e
    seen, kept, allowed, rights, prov = set(), 0, 0, defaultdict(int), defaultdict(int)
    with out.open("w", encoding="utf-8") as f:
        for it in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            rec = parse_item(it)
            v = variants.get(rec["object_number"])
            if v is None and (RAW / "images" / f"{rec['object_number']}.jpg").exists():
                v = {"variant": "original"}   # 加入縮圖機制前下載的原圖
            if v:
                rec["image_variant"] = v["variant"]
                if v["variant"] == "thumbnail_400":
                    rec["image_size_note"] = "Europeana 官方縮圖，長邊約 400 px（原圖主機禁止程式抓取或下載失敗）"
            kept += 1
            allowed += rec["image_allowed"]
            rights[rec["license_url"]] += 1
            prov[rec["data_provider"]] += 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"整理 {kept} 件 → {out.relative_to(ROOT)}；授權允許且有圖片網址 {allowed} 件")
    for k, n in sorted(rights.items(), key=lambda x: -x[1]):
        print(f"  {n:5d}  {k}")
    print(f"  提供機構 {len(prov)} 個，前 8：", sorted(prov.items(), key=lambda x: -x[1])[:8])


def spread(recs, per_provider, seed):
    """依機構輪流抽，每個機構最多 per_provider 件。"""
    groups = defaultdict(list)
    for r in recs:
        groups[r["data_provider"]].append(r)
    rnd = random.Random(seed)
    for g in groups.values():
        rnd.shuffle(g)
    order = sorted(groups)
    rnd.shuffle(order)
    out = []
    for i in range(per_provider):
        out += [groups[k][i] for k in order if i < len(groups[k])]
    return out


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    cands = spread([r for r in recs if r["image_allowed"] and r["image_url"]], args.per_provider, args.seed)
    have = len(list((RAW / "images").glob("*.jpg"))) if (RAW / "images").exists() else 0
    got = failed = 0
    for r in cands:
        if have + got >= args.max:
            break
        path = RAW / "images" / f"{r['object_number']}.jpg"
        if path.exists():
            continue
        variant, data = None, None
        if urllib.parse.urlparse(r["image_url"]).netloc not in ROBOTS_BLOCKED:
            try:
                data, variant = get(r["image_url"], accept="image/*"), "original"
            except Exception as e:
                print(f"  原圖失敗，改用縮圖 {r['object_number']}（{r['data_provider']}）: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        try:
            if data is None:
                data, variant = get(r["thumbnail_url"], accept="image/*"), "thumbnail_400"
            if len(data) > MAX_BYTES:
                raise ValueError("檔案過大")
            im = Image.open(io.BytesIO(data))
            im.thumbnail((1024, 1024))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=88)
            write_new(path, buf.getvalue())
            with IMAGE_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"object_number": r["object_number"], "variant": variant,
                                    "size": list(im.size)}, ensure_ascii=False) + "\n")
            got += 1
        except Exception as e:
            failed += 1
            print(f"  失敗 {r['object_number']}（{r['data_provider']}）: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        if (got + failed) % 25 == 0:
            print(f"  已下載 {have + got}/{args.max}（本次新下載 {got}、失敗 {failed}）", flush=True)
        time.sleep(args.sleep)
    print(f"完成：共 {have + got} 張（本次新下載 {got}、失敗 {failed}；候選 {len(cands)} 件）")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["search", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段目標張數（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--per-provider", type=int, default=DEFAULT_PER_PROVIDER, help=f"每個機構最多幾張（預設 {DEFAULT_PER_PROVIDER}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"search": stage_search, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
