"""從 Rijksmuseum Data Services 取得海報資料（不需 API key）。

分四個階段，每個階段都可以重跑：已存在的檔案會跳過，data/raw/ 裡的檔案不覆寫。

    python3 src/fetch_rijksmuseum.py ids               # 搜尋所有「附圖片的海報」，存 id 清單
    python3 src/fetch_rijksmuseum.py objects --limit 1200   # 逐件下載 Linked Art 詮釋資料
    python3 src/fetch_rijksmuseum.py parse              # 整理成 data/processed/rijksmuseum/records.jsonl
    python3 src/fetch_rijksmuseum.py images --max 600   # 只下載授權允許的圖片（長邊 1024 px）

授權規則（docs/DECISIONS.md 第 6 筆）：只下載逐件標示為公有領域（PDM）、CC0 或 CC BY 的圖片；
其他授權或沒有授權資訊的作品只保留連結，不下載圖片。

API 文件：https://data.rijksmuseum.nl/docs/search
資料政策：https://data.rijksmuseum.nl/policy
"""

import argparse
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "rijksmuseum"
PROCESSED = ROOT / "data" / "processed" / "rijksmuseum"

SEARCH_URL = "https://data.rijksmuseum.nl/search/collection?type=poster&imageAvailable=true"
USER_AGENT = "AISS115-course-project/0.1 (educational, non-commercial)"
DEFAULT_SLEEP = 0.5
DEFAULT_LIMIT = 1200
DEFAULT_MAX_IMAGES = 600
DEFAULT_SEED = 20261214
IMAGE_SIZE = "!1024,1024"

EN = "http://vocab.getty.edu/aat/300388277"
NL = "http://vocab.getty.edu/aat/300388256"
AAT_DESCRIPTION = "http://vocab.getty.edu/aat/300435452"
ALLOWED_LICENSE = re.compile(r"creativecommons\.org/(publicdomain/(mark|zero)/|licenses/by/\d)")


def today():
    return datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d")


def get(url, accept="application/ld+json", retries=4, user_agent=None):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": user_agent or USER_AGENT})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt < retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            raise


def write_new(path, data):
    """data/raw 只新增、不覆寫。"""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.rename(path)
    return True


def latest_ids_file():
    files = sorted(RAW.glob("search_ids_*.jsonl"))
    if not files:
        sys.exit("找不到 id 清單，請先執行 ids 階段")
    return files[-1]


def stage_ids(args):
    out = RAW / f"search_ids_{today()}.jsonl"
    if out.exists():
        print(f"{out.name} 已存在，跳過")
        return
    url, ids, total = SEARCH_URL, [], None
    while url:
        page = json.loads(get(url))
        total = page.get("partOf", {}).get("totalItems", total)
        ids += [item["id"] for item in page.get("orderedItems", [])]
        url = page.get("next", {}).get("id")
        print(f"  {len(ids)}/{total}", flush=True)
        time.sleep(args.sleep)
    data = "".join(json.dumps({"id": i}) + "\n" for i in ids)
    write_new(out, data.encode("utf-8"))
    print(f"存了 {len(ids)} 個 id（API 回報總數 {total}）到 {out.relative_to(ROOT)}")


def stage_objects(args):
    ids = [json.loads(line)["id"] for line in latest_ids_file().open(encoding="utf-8")]
    random.Random(args.seed).shuffle(ids)  # 固定亂數，抽樣涵蓋不同年代
    ids = ids[: args.limit]
    got = skipped = failed = 0
    for n, uri in enumerate(ids, 1):
        path = RAW / "objects" / f"{uri.rsplit('/', 1)[-1]}.json"
        if path.exists():
            skipped += 1
            continue
        try:
            write_new(path, get(uri))
            got += 1
        except Exception as e:
            failed += 1
            print(f"  失敗 {uri}: {type(e).__name__}", flush=True)
        if n % 50 == 0:
            print(f"  {n}/{len(ids)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
        time.sleep(args.sleep)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def lang_texts(items, lang):
    out = []
    for it in items or []:
        langs = [l.get("id") for l in it.get("language", [])]
        if lang in langs and it.get("content"):
            out.append(it["content"])
    return out


def first(xs):
    return xs[0] if xs else None


def parse_object(d):
    names = [n for n in d.get("identified_by", []) if n.get("type") == "Name"]
    title = first(lang_texts(names, EN)) or first(lang_texts(names, NL)) or first([n.get("content") for n in names])
    # 館藏號要取分類為 accession number（aat 300312355）的那個；有些作品還有序號類 Identifier（如「2」）排在前面
    idents = [i for i in d.get("identified_by", []) if i.get("type") == "Identifier"]
    accession = [i.get("content") for i in idents
                 if any(c.get("id", "").endswith("/aat/300312355") for c in i.get("classified_as", []))]
    object_number = first(accession) or first([i.get("content") for i in idents])

    pb = d.get("produced_by", {}) or {}
    ts = pb.get("timespan", {}) or {}
    date_text = first(lang_texts(ts.get("identified_by"), EN))
    year_begin = (ts.get("begin_of_the_begin") or "")[:4] or None
    year_end = (ts.get("end_of_the_end") or "")[:4] or None
    creator = "; ".join(lang_texts(pb.get("referred_to_by"), EN)) or None
    roles = [t for p in pb.get("part", []) for t in lang_texts(p.get("referred_to_by"), EN)]

    refs = d.get("referred_to_by", [])
    desc_nl = first([r.get("content") for r in refs
                     if AAT_DESCRIPTION in json.dumps(r.get("classified_as", [])) and NL in json.dumps(r.get("language", []))])
    dims = first([t for t in lang_texts(refs, EN) if "height" in t or "width" in t])

    license_url = image_url = page_url = None
    for s in d.get("subject_of", []):
        for dc in s.get("digitally_carried_by", []):
            for a in dc.get("access_point", []):
                aid = a.get("id", "")
                if aid.startswith("https://iiif.micr.io/"):
                    image_url = aid
                    for r in dc.get("referred_to_by", []):
                        c = r.get("content", "")
                        if c.startswith("http"):
                            license_url = c
                elif "rijksmuseum.nl" in aid and "/collectie/" in aid:
                    page_url = aid

    allowed = bool(license_url and ALLOWED_LICENSE.search(license_url) and image_url)
    return {
        "source": "Rijksmuseum",
        "source_id": d.get("id"),
        "object_number": object_number,
        "title": title,
        "date_text": date_text,
        "year_begin": year_begin,
        "year_end": year_end,
        "creator": creator,
        "roles": roles,
        "description_nl": desc_nl,
        "dimensions": dims,
        "license_url": license_url,
        "image_allowed": allowed,
        "image_url": image_url if allowed else None,
        "page_url": page_url,
        "credit": "Rijksmuseum",
    }


def stage_parse(args):
    files = sorted((RAW / "objects").glob("*.json"))
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    licenses = {}
    with out.open("w", encoding="utf-8") as f:
        for p in files:
            rec = parse_object(json.loads(p.read_text(encoding="utf-8")))
            licenses[rec["license_url"]] = licenses.get(rec["license_url"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    allowed = sum(n for k, n in licenses.items() if k and ALLOWED_LICENSE.search(k))
    print(f"整理 {len(files)} 件 → {out.relative_to(ROOT)}；可下載圖片 {allowed} 件")
    for k, n in sorted(licenses.items(), key=lambda x: -x[1]):
        print(f"  {n:5d}  {k}")


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    ok = [r for r in recs if r["image_allowed"]]
    random.Random(args.seed).shuffle(ok)
    ok = ok[: args.max]
    got = skipped = failed = 0
    for n, r in enumerate(ok, 1):
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", r["object_number"] or r["source_id"].rsplit("/", 1)[-1])
        path = RAW / "images" / f"{safe}.jpg"
        if path.exists():
            skipped += 1
            continue
        url = r["image_url"].replace("/full/max/0/default.jpg", f"/full/{IMAGE_SIZE}/0/default.jpg")
        try:
            write_new(path, get(url, accept="image/jpeg"))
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
    ap.add_argument("stage", choices=["ids", "objects", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"objects 階段最多抽幾件（預設 {DEFAULT_LIMIT}）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段最多下載幾張（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"ids": stage_ids, "objects": stage_objects, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
