"""從 Paris Musées（巴黎市立博物館群）取得海報（GraphQL API，需要免費 token）。

token 放在 key.env 的 PARISMUSEES_TOKEN（申請：https://apicollections.parismusees.paris.fr/user/register）。
程式只從 key.env 讀取，不印出、不寫進任何檔案。每個階段都可重跑；data/raw/ 裡的檔案不覆寫。

    python3 src/fetch_parismusees.py nodes             # 抓名稱分類為「Affiche」的全部作品（每批 50 件，原樣存檔）
    python3 src/fetch_parismusees.py parse             # 整理成 data/processed/parismusees/records.jsonl
    python3 src/fetch_parismusees.py images --max 300  # 從 CC0 圖片中抽樣下載，縮到長邊 1024 px 存檔

授權規則（docs/DECISIONS.md 第 6、16 筆）：作品圖片標示 field_image_libre（CC0）者才下載；
其他（Tous droits réservés）只留連結。使用條款：https://apicollections.parismusees.paris.fr/cgu
（CC0 可自由使用；請註明作品標題、作者、Paris Musées 與館名，並附 http://parismuseescollections.paris.fr/）
"""

import argparse
import io
import json
import os
import random
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_rijksmuseum import get, today, write_new  # 共用：重試、不覆寫寫檔、台灣日期

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "parismusees"
PROCESSED = ROOT / "data" / "processed" / "parismusees"

API = "https://apicollections.parismusees.paris.fr/graphql"
USER_AGENT = "AISS115-poster-reference/0.2 (https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject; educational, non-commercial) python-urllib"
AFFICHE = "166743"          # taxonomy「denomination」中的 Affiche
BATCH = 50
DEFAULT_SLEEP = 1.0
DEFAULT_MAX_IMAGES = 300
DEFAULT_SEED = 20261214
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"

QUERY = """
query ($offset: Int!, $limit: Int!) {
  nodeQuery(filter: {conditions: [{field: "type", value: "oeuvre"}, {field: "field_denominations", value: "%s"}]},
            limit: $limit, offset: $offset, sort: [{field: "nid", direction: ASC}]) {
    count
    entities {
      entityId entityLabel
      ... on NodeOeuvre {
        absolutePath fieldOeuvreNumInventaire
        fieldDateProduction { startYear endYear century }
        fieldMusee { entity { entityLabel } }
        fieldOeuvreAuteurs { entity { ... on Auteur { fieldAuteurAuteur { entity { entityLabel } } fieldAuteurFonction { entity { entityLabel } } } } }
        fieldMateriauxTechnique { entity { entityLabel } }
        fieldOeuvreDimensions { entity { entityLabel } }
        fieldVisuels { entity { ... on MediaImage { entityLabel publicUrl fieldImageLibre fieldCopyright fieldLegende } } }
      }
    }
  }
}
""" % AFFICHE


def token():
    load_dotenv(ROOT / "key.env")
    t = (os.getenv("PARISMUSEES_TOKEN") or "").strip()
    if not t:
        sys.exit("key.env 沒有 PARISMUSEES_TOKEN")
    return t


def graphql(variables, tok):
    req = urllib.request.Request(API, method="POST",
                                 data=json.dumps({"query": QUERY, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json", "auth-token": tok, "User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read())
            if data.get("errors"):
                sys.exit(f"GraphQL 錯誤：{data['errors'][0].get('message')}")
            return data
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            sys.exit(f"HTTP {e.code}（token 無效時會是 403）")


def stage_nodes(args):
    tok, folder, offset, total = token(), RAW / f"nodes_{today()}", 0, None
    while total is None or offset < total:
        path = folder / f"affiche_{offset:05d}.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            data = graphql({"offset": offset, "limit": BATCH}, tok)
            write_new(path, json.dumps(data, ensure_ascii=False).encode())
            time.sleep(args.sleep)
        q = data["data"]["nodeQuery"]
        total = q["count"]
        print(f"  {offset + len(q['entities'])}/{total}", flush=True)
        if not q["entities"]:
            break
        offset += BATCH
    print(f"完成 → {folder.relative_to(ROOT)}")


def label(x):
    return ((x or {}).get("entity") or {}).get("entityLabel")


def parse_node(n):
    visuels = [v["entity"] for v in n.get("fieldVisuels") or [] if v and v.get("entity")]
    free = [v for v in visuels if v.get("fieldImageLibre") and v.get("publicUrl")]
    d = n.get("fieldDateProduction") or {}
    y0, y1 = d.get("startYear"), d.get("endYear")
    date = (f"{y0}–{y1}" if y1 and y1 != y0 else str(y0)) if y0 else d.get("century")
    creators = []
    for a in n.get("fieldOeuvreAuteurs") or []:
        ent = (a or {}).get("entity") or {}
        name, role = label(ent.get("fieldAuteurAuteur")), label(ent.get("fieldAuteurFonction"))
        if name:
            creators.append(f"{name}（{role}）" if role else name)
    museum = label(n.get("fieldMusee"))
    pick = free[0] if free else (visuels[0] if visuels else {})
    return {
        "source": "Paris Musées",
        "source_id": f"parismusees:{n['entityId']}",
        "object_number": str(n["entityId"]),
        "inventory_number": n.get("fieldOeuvreNumInventaire"),
        "title": n.get("entityLabel"),
        "date_text": date,
        "year_begin": str(y0) if y0 else None,
        "creator": "；".join(creators) or None,
        "description": pick.get("fieldLegende"),
        "dimensions": "；".join(filter(None, (label(x) for x in n.get("fieldOeuvreDimensions") or []))) or None,
        "medium": "；".join(filter(None, (label(x) for x in n.get("fieldMateriauxTechnique") or []))) or None,
        "museum": museum,
        "license_url": CC0 if free else None,
        "license_note": "CC0（Paris Musées）" if free else ("Tous droits réservés" if visuels else "無圖片"),
        "image_allowed": bool(free),
        "image_url": free[0]["publicUrl"] if free else None,
        "page_url": n.get("absolutePath"),
        "credit": f"Paris Musées / {museum or '館名不明'}" + (f"；{pick.get('fieldCopyright')}" if pick.get("fieldCopyright") else ""),
        "image_size_note": "原圖約 3000 px，下載後縮到長邊 1024 px" if free else None,
    }


def stage_parse(args):
    folders = sorted(RAW.glob("nodes_*"))
    if not folders:
        sys.exit("找不到 nodes，請先跑 nodes 階段")
    recs = {}
    for f in sorted(folders[-1].glob("*.json")):
        for n in json.loads(f.read_text(encoding="utf-8"))["data"]["nodeQuery"]["entities"]:
            if n:
                recs.setdefault(n["entityId"], parse_node(n))
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "records.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for r in recs.values():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    allowed = sum(r["image_allowed"] for r in recs.values())
    print(f"海報 {len(recs)} 件 → {out.relative_to(ROOT)}；CC0 可下載 {allowed} 件，只留連結 {len(recs) - allowed} 件")


def stage_images(args):
    from PIL import Image
    # 少數原圖超過 Pillow 預設像素上限（DecompressionBombError）；來源是館方網站且已用 draft 縮小解碼，故放寬
    Image.MAX_IMAGE_PIXELS = None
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
        try:
            im = Image.open(io.BytesIO(get(r["image_url"], accept="image/jpeg", user_agent=USER_AGENT)))
            im.draft("RGB", (1024, 1024))  # JPEG 先以縮小比例解碼，避免超大原圖吃光記憶體
            im = im.convert("RGB")
            im.thumbnail((1024, 1024))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            write_new(path, buf.getvalue())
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
    ap.add_argument("stage", choices=["nodes", "parse", "images"])
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help=f"每次請求間隔秒數（預設 {DEFAULT_SLEEP}）")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX_IMAGES, help=f"images 階段最多下載幾張（預設 {DEFAULT_MAX_IMAGES}）")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"抽樣亂數種子（預設 {DEFAULT_SEED}）")
    args = ap.parse_args()
    {"nodes": stage_nodes, "parse": stage_parse, "images": stage_images}[args.stage](args)


if __name__ == "__main__":
    main()
