"""從 Wellcome Collection（英國）取得海報（Catalogue API，不需 key）。

每個階段都可重跑；data/raw/ 裡的檔案不覆寫。

    python3 src/fetch_wellcome.py works            # 抓類型為 Posters、授權為 PDM 或 CC BY 的作品（每頁 100 件，原樣存檔）
    python3 src/fetch_wellcome.py parse            # 整理成 data/processed/wellcome/records.jsonl
    python3 src/fetch_wellcome.py images           # 下載圖片（IIIF，長邊 1024 px）

授權規則（docs/DECISIONS.md 第 6、16 筆）：依每件 DigitalLocation 的 license 欄位，只收 pdm 與 cc-by；
CC BY-NC、In copyright 等這次不收（Wellcome 的海報以公衛宣傳為主，先只收可下載圖片的部分）。

API 文件：https://developers.wellcomecollection.org/docs/catalogue
授權說明：https://wellcomecollection.org/works（每件頁面標示）
"""

import argparse
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "wellcome"
PROCESSED = ROOT / "data" / "processed" / "wellcome"

API = "https://api.wellcomecollection.org/catalogue/v2/works"
USER_AGENT = "AISS115-poster-reference/0.2 (https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject; educational, non-commercial) python-urllib"
LICENSES = ["pdm", "cc-by"]
LICENSE_URL = {"pdm": "https://creativecommons.org/publicdomain/mark/1.0/", "cc-by": "https://creativecommons.org/licenses/by/4.0/"}
DEFAULT_SLEEP = 1.0
MAX_CONSECUTIVE_403 = 5


def stage_works(args):
    folder = RAW / f"works_{today()}"
    for lic in LICENSES:
        params = {"genres.label": "Posters", "items.locations.license": lic, "pageSize": "100",
                  "include": "items,contributors,production,genres,notes,subjects"}  # thumbnail 欄位預設就有
        url, n = API + "?" + urllib.parse.urlencode(params), 1
        while url:
            path = folder / f"{lic}_{n:03d}.json"
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = json.loads(get(url, accept="application/json", user_agent=USER_AGENT))
                write_new(path, json.dumps(data, ensure_ascii=False).encode())
                time.sleep(args.sleep)
            print(f"  {lic} 第 {n}/{data.get('totalPages')} 頁：{len(data.get('results', []))} 件", flush=True)
            url, n = data.get("nextPage"), n + 1
    print(f"完成 → {folder.relative_to(ROOT)}")


def digital_location(w):
    """單張圖是 iiif-image（info.json）；多頁或掃描件是 iiif-presentation（manifest），授權都標在這裡。"""
    for it in w.get("items", []):
        for loc in it.get("locations", []):
            if (loc.get("locationType") or {}).get("id") in ("iiif-image", "iiif-presentation") and loc.get("license"):
                return loc
    return None


def image_url_for(w, loc):
    if loc["locationType"]["id"] == "iiif-image":
        return re.sub(r"/info\.json$", "/full/!1024,1024/0/default.jpg", loc["url"])
    # manifest 型：用作品縮圖的同一張圖（第 1 頁），改走 IIIF Image API 取長邊 1024 px
    thumb = (w.get("thumbnail") or {}).get("url") or ""
    m = re.match(r"https://iiif\.wellcomecollection\.org/thumbs/([^/]+)/", thumb)
    return f"https://iiif.wellcomecollection.org/image/{m.group(1)}/full/!1024,1024/0/default.jpg" if m else None


def parse_work(w):
    loc = digital_location(w) or {}
    lic = (loc.get("license") or {}).get("id")
    image_url = image_url_for(w, loc) if lic in LICENSES else None
    allowed = bool(image_url)
    dates = [d.get("label") for p in w.get("production", []) for d in p.get("dates", []) if d.get("label")]
    date = dates[0] if dates else None
    m = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", date or " ".join(p.get("label", "") for p in w.get("production", [])))
    places = [pl.get("label") for p in w.get("production", []) for pl in p.get("places", [])]
    return {
        "source": "Wellcome Collection",
        "source_id": f"wellcome:{w['id']}",
        "object_number": w["id"],
        "title": w.get("title"),
        "date_text": date,
        "year_begin": m.group(1) if m else None,
        "creator": "；".join(c["agent"]["label"] for c in w.get("contributors", []) if c.get("agent")) or None,
        "description": w.get("description") and re.sub(r"<[^>]+>", " ", w["description"]).strip(),
        "dimensions": w.get("physicalDescription"),
        "place": places[0] if places else None,
        "license_url": LICENSE_URL.get(lic),
        "license_note": (loc.get("license") or {}).get("label"),
        "image_allowed": allowed,
        "image_url": image_url,
        "page_url": f"https://wellcomecollection.org/works/{w['id']}",
        "credit": loc.get("credit") or "Wellcome Collection",
    }


def stage_parse(args):
    folders = sorted(RAW.glob("works_*"))
    if not folders:
        sys.exit("找不到 works，請先跑 works 階段")
    recs = {}
    for f in sorted(folders[-1].glob("*.json")):
        for w in json.loads(f.read_text(encoding="utf-8")).get("results", []):
            recs.setdefault(w["id"], parse_work(w))
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for r in recs.values():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    allowed = sum(r["image_allowed"] for r in recs.values())
    print(f"海報 {len(recs)} 件 → {out.relative_to(ROOT)}；可下載圖片 {allowed} 件")


def stage_images(args):
    recs = [json.loads(l) for l in (PROCESSED / "records.jsonl").open(encoding="utf-8")]
    ok = [r for r in recs if r["image_allowed"]]
    got = skipped = failed = streak = 0
    for n, r in enumerate(ok, 1):
        path = RAW / "images" / f"{r['object_number']}.jpg"
        if path.exists():
            skipped += 1
            continue
        try:
            write_new(path, get(r["image_url"], accept="image/jpeg", user_agent=USER_AGENT))
            got += 1
            streak = 0
        except Exception as e:
            failed += 1
            print(f"  失敗 {r['object_number']}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            # CloudFront 回 403「Request blocked」代表請求太密集被擋：連續 5 次就停，過一陣子再重跑，不繞過
            streak = streak + 1 if getattr(e, "code", None) == 403 else 0
            if streak >= MAX_CONSECUTIVE_403:
                print(f"連續 {streak} 次 403，先停止；稍後用較長的 --sleep 重跑", flush=True)
                break
        if n % 50 == 0:
            print(f"  {n}/{len(ok)}（新下載 {got}、已有 {skipped}、失敗 {failed}）", flush=True)
        time.sleep(args.sleep)
    print(f"完成：新下載 {got}、已有 {skipped}、失敗 {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["works", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    args = ap.parse_args()
    {"works": stage_works, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
