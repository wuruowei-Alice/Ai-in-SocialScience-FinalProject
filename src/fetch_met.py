"""從 The Metropolitan Museum of Art Collection API 取得海報資料（不需 API key）。

每個階段都可重跑；data/raw/ 裡的檔案不覆寫。

建議流程（2026-12-14 起）：先用官方 Open Access CSV 在本機篩出海報，只對公有領域海報慢速呼叫 API。
逐件呼叫搜尋結果（約 9,300 次）會觸發 Met 網站的機器人防護（HTTP 403），所以不再這樣做。

    # 先手動下載 CSV 到 data/raw/met/MetObjects_YYYYMMDD.csv（見 README「重建圖庫」）
    python3 src/fetch_met.py csv                # 從 CSV 篩出海報 → data/processed/met/csv_posters.jsonl
    python3 src/fetch_met.py objects            # 只抓 CSV 中公有領域海報的作品 JSON（取圖片網址）
    python3 src/fetch_met.py parse              # 整理成 data/processed/met/records.jsonl
    python3 src/fetch_met.py images --max 300   # 只下載公有領域（CC0）海報的圖片

    python3 src/fetch_met.py ids                # 舊流程：搜尋 API 的 id 清單（保留，不建議再用）

海報的判定：objectName 或 classification 含「poster」（不分大小寫）。
授權規則（docs/DECISIONS.md 第 6 筆）：只有 isPublicDomain 為 true（Met Open Access，CC0）才下載圖片；
其他作品只保留連結。

API 文件：https://metmuseum.github.io/
Open Access 政策：https://www.metmuseum.org/policies/image-resources
"""

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "met"
PROCESSED = ROOT / "data" / "processed" / "met"

API = "https://collectionapi.metmuseum.org/public/collection"
SEARCH_URL = API + "/v1.1/search?hasImages=true&q=poster&limit={limit}&offset={offset}"
OBJECT_URL = API + "/v1/objects/{id}"
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
PAGE = 500
DEFAULT_SLEEP = 1.0       # 每秒 1 次；曾以每秒約 6 次觸發防護
MAX_CONSECUTIVE_403 = 5   # 連續被擋就停止，不硬闖
DEFAULT_LIMIT = 0         # 0 = 全部
DEFAULT_MAX_IMAGES = 300
DEFAULT_SEED = 20261214


def latest_ids_file():
    files = sorted(RAW.glob("search_ids_*.jsonl"))
    if not files:
        sys.exit("找不到 id 清單，請先跑 ids 階段")
    return files[-1]


def stage_ids(args):
    out = RAW / f"search_ids_{today()}.jsonl"
    if out.exists():
        sys.exit(f"{out.relative_to(ROOT)} 已存在（data/raw 不覆寫）")
    ids, offset, total = [], 0, None
    while total is None or offset < total:
        d = json.loads(get(SEARCH_URL.format(limit=PAGE, offset=offset), accept="application/json"))
        total = d.get("total", 0)
        ids += d.get("objectIDs") or []
        offset += PAGE
        print(f"  {len(ids)}/{total}", flush=True)
        time.sleep(args.sleep)
    ids = list(dict.fromkeys(ids))
    write_new(out, "".join(json.dumps({"id": i}) + "\n" for i in ids).encode())
    print(f"完成：{len(ids)} 個 id → {out.relative_to(ROOT)}")


def latest_csv():
    files = sorted(RAW.glob("MetObjects_*.csv"))
    if not files:
        sys.exit("找不到 data/raw/met/MetObjects_*.csv，請先下載 Met Open Access CSV")
    return files[-1]


def csv_text(row, key):
    v = (row.get(key) or "").strip()
    return v or None


def stage_csv(args):
    import csv
    src = latest_csv()
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "csv_posters.jsonl"
    total = posters = pd = 0
    with src.open(encoding="utf-8-sig", newline="") as f, out.open("w", encoding="utf-8") as w:
        for row in csv.DictReader(f):
            total += 1
            if "poster" not in f"{row.get('Object Name', '')} {row.get('Classification', '')}".lower():
                continue
            posters += 1
            is_pd = (row.get("Is Public Domain") or "").strip().lower() == "true"
            pd += is_pd
            w.write(json.dumps({
                "objectID": int(row["Object ID"]),
                "isPublicDomain": is_pd,
                "accessionNumber": csv_text(row, "Object Number"),
                "objectName": csv_text(row, "Object Name"),
                "classification": csv_text(row, "Classification"),
                "title": csv_text(row, "Title"),
                "artistDisplayName": csv_text(row, "Artist Display Name"),
                "objectDate": csv_text(row, "Object Date"),
                "objectBeginDate": csv_text(row, "Object Begin Date"),
                "objectEndDate": csv_text(row, "Object End Date"),
                "culture": csv_text(row, "Culture") or csv_text(row, "Country"),
                "medium": csv_text(row, "Medium"),
                "dimensions": csv_text(row, "Dimensions"),
                "creditLine": csv_text(row, "Credit Line"),
                "objectURL": csv_text(row, "Link Resource"),
                "department": csv_text(row, "Department"),
                "rightsAndReproduction": csv_text(row, "Rights and Reproduction"),
            }, ensure_ascii=False) + "\n")
    print(f"CSV {src.name}：共 {total} 件，海報 {posters} 件（公有領域 {pd}、其他 {posters - pd}）→ {out.relative_to(ROOT)}")


def stage_objects(args):
    csv_list = PROCESSED / "csv_posters.jsonl"
    if csv_list.exists() and not args.from_search:
        ids = [r["objectID"] for r in map(json.loads, csv_list.open(encoding="utf-8")) if r["isPublicDomain"]]
    else:
        ids = [json.loads(l)["id"] for l in latest_ids_file().open(encoding="utf-8")]
    if args.limit:
        random.Random(args.seed).shuffle(ids)
        ids = ids[: args.limit]
    got = skipped = failed = blocked = 0
    for n, i in enumerate(ids, 1):
        path = RAW / "objects" / f"{i}.json"
        if path.exists():
            skipped += 1
        else:
            try:
                write_new(path, get(OBJECT_URL.format(id=i), accept="application/json"))
                got += 1
                blocked = 0
            except Exception as e:
                failed += 1
                blocked = blocked + 1 if getattr(e, "code", None) == 403 else 0
                print(f"  失敗 {i}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
                if blocked >= MAX_CONSECUTIVE_403:
                    print(f"連續 {blocked} 次 403（網站防護），停止。已下載的檔案保留，稍後重跑會從缺的繼續。", flush=True)
                    break
            time.sleep(args.sleep)
        if n % 250 == 0:
            print(f"  {n}/{len(ids)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def is_poster(d):
    return "poster" in f"{d.get('objectName', '')} {d.get('classification', '')}".lower()


def parse_object(d):
    pd = bool(d.get("isPublicDomain"))
    image_url = d.get("primaryImageSmall") or d.get("primaryImage") or None
    allowed = pd                                   # 授權允許；圖片網址要等抓到作品 JSON 才有
    begin, end = d.get("objectBeginDate"), d.get("objectEndDate")
    return {
        "source": "The Met",
        "source_id": OBJECT_URL.format(id=d["objectID"]),
        "object_number": str(d["objectID"]),          # 檔名與統一 ID 用 objectID（館藏號含空白與點）
        "accession_number": d.get("accessionNumber"),
        "title": d.get("title"),
        "date_text": d.get("objectDate"),
        "year_begin": str(begin) if begin not in (None, "") else None,
        "year_end": str(end) if end not in (None, "") else None,
        "creator": d.get("artistDisplayName") or None,
        "culture": d.get("culture") or d.get("country") or None,
        "medium": d.get("medium") or None,
        "description": None,                          # Met API 沒有作品說明欄位
        "dimensions": d.get("dimensions") or None,
        "license_url": CC0 if pd else None,           # 非公有領域者沒有開放授權 → 只留連結
        "license_note": None if pd else (d.get("rightsAndReproduction") or "非公有領域（Met 未開放）"),
        "image_allowed": allowed,
        "image_url": image_url if allowed else None,
        "page_url": d.get("objectURL"),
        "credit": "The Metropolitan Museum of Art" + (f", {d['creditLine']}" if d.get("creditLine") else ""),
        "image_size_note": "primaryImageSmall（長邊約 600 px）",
    }


def stage_parse(args):
    """以 CSV 篩出的海報為準；公有領域且已抓到作品 JSON 的，用 JSON（含圖片網址）。"""
    csv_list = PROCESSED / "csv_posters.jsonl"
    if not csv_list.exists():
        sys.exit("找不到 csv_posters.jsonl，請先跑 csv 階段")
    out = PROCESSED / "records.jsonl"
    kept = allowed = no_json = 0
    names = {}
    with out.open("w", encoding="utf-8") as f:
        for row in map(json.loads, csv_list.open(encoding="utf-8")):
            path = RAW / "objects" / f"{row['objectID']}.json"
            d = row
            if row["isPublicDomain"]:
                if path.exists():
                    d = json.loads(path.read_text(encoding="utf-8"))
                else:
                    no_json += 1
            rec = parse_object(d)
            kept += 1
            allowed += rec["image_allowed"]
            names[d.get("objectName")] = names.get(d.get("objectName"), 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"海報 {kept} 件 → {out.relative_to(ROOT)}；公有領域 {allowed} 件（其中還沒抓作品 JSON {no_json} 件），只留連結 {kept - allowed} 件")
    for k, n in sorted(names.items(), key=lambda x: -x[1])[:10]:
        print(f"  {n:5d}  {k}")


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
            print(f"  失敗 {r['object_number']}: {type(e).__name__}", flush=True)
        if n % 50 == 0:
            print(f"  {n}/{len(ok)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
        time.sleep(args.sleep)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["csv", "ids", "objects", "parse", "images"])
    ap.add_argument("--from-search", action="store_true", help="objects 階段改用舊的搜尋 id 清單（不建議）")
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="objects 階段最多抽幾件（預設 0 = 全部）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段最多下載幾張（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"csv": stage_csv, "ids": stage_ids, "objects": stage_objects, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
