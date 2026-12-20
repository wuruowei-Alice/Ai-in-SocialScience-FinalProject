"""把各來源的整理檔合併成跨來源統一目錄。

讀：data/processed/<來源>/records.jsonl（各來源抓取程式的 parse 階段產生）
寫：data/processed/catalog.jsonl（每件一行）與 data/processed/catalog_meta.json（統計）
另讀 curation/excluded_items.csv（人工判定要排除的項目，進 git）：列在裡面的項目照樣留在目錄，
但加上 "excluded" 欄位（排除原因，例如 not_poster）；檢索與標註會跳過，不刪任何資料。

統一 ID 為「來源代號:館藏號」，例如 rijks:RP-P-2015-26-2137。圖片、文字描述、向量都用這個 ID 對應。
data/processed/ 可隨時重新產生，所以這兩個檔每次重跑都會更新；data/raw/ 不會被動到。

用法：python3 src/build_catalog.py
"""
from __future__ import annotations

import collections
import csv
import datetime
import json
import pathlib
import re
import sys
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
EXCLUDED = ROOT / "curation" / "excluded_items.csv"

# 來源名稱 → (ID 代號, data/raw 與 data/processed 底下的資料夾名)
SOURCES = {
    "Rijksmuseum": ("rijks", "rijksmuseum"),
    "The Met": ("met", "met"),
    "Smithsonian": ("si", "smithsonian"),
    "Europeana": ("euro", "europeana"),
    "Japan Search": ("jps", "japansearch"),
    "Wikimedia Commons": ("commons", "commons"),
    "Library of Congress": ("loc", "loc"),
    "Wellcome Collection": ("wellcome", "wellcome"),
    "Paris Musées": ("pm", "parismusees"),
}

# 圖片狀態
DOWNLOADED = "downloaded"                    # 授權允許，且圖檔已在 data/raw
ALLOWED_NOT_DOWNLOADED = "allowed_not_downloaded"  # 授權允許，但這次沒抽到下載
LINK_ONLY = "link_only"                      # 授權不允許下載，只留連結（DECISIONS 第 6 筆）

# 跨來源重複（DECISIONS 第 18 筆）：只用館藏號或原站網址比對「確定重複」，標題＋年代相同只標「可能重複」。不刪資料。
# 主筆優先順序：已下載圖片 > 直接來自收藏機構 > 彙整平台（Europeana、Commons）
AGGREGATORS = {"Europeana": 1, "Wikimedia Commons": 2}
REF_PATTERNS = [   # 在說明、出處文字中找到的原站網址 → (來源代號, 館藏號)
    ("loc", re.compile(r"lccn\.loc\.gov/(\w+)|loc\.gov/(?:pictures/)?item/(\w+)", re.I)),
    ("met", re.compile(r"metmuseum\.org/art/collection/search/(\d+)", re.I)),
    ("rijks", re.compile(r"rijksmuseum\.nl/\w+/(?:collectie|collection)/([A-Z]{1,4}-[\w.-]+)", re.I)),
    ("wellcome", re.compile(r"wellcomecollection\.org/works/(\w+)", re.I)),
]


def id_key(prefix, obj):
    return (prefix, re.sub(r"[^A-Z0-9]", "", str(obj).upper()))


def title_key(title):
    t = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t if len(t) >= 15 else None


def match_keys(rec: dict, prefix: str, obj) -> set:
    """這一筆可對應到哪些「來源代號＋館藏號」：自己的，加上它指向的原收藏機構。"""
    keys = {id_key(prefix, obj)}
    if rec.get("source") == "Europeana" and rec.get("data_provider") == "Rijksmuseum" and rec.get("europeana_id"):
        keys.add(id_key("rijks", rec["europeana_id"].rsplit("/", 1)[-1]))
    text = " ".join(str(rec.get(k) or "") for k in ("credit", "description", "source_url"))
    for p, rx in REF_PATTERNS:
        for m in rx.finditer(text):
            keys.add(id_key(p, next(g for g in m.groups() if g)))
    return keys


def mark_duplicates(entries: list, keys: list) -> dict:
    parent = list(range(len(entries)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first = {}
    for i, ks in enumerate(keys):
        for k in ks:
            if k in first:
                parent[find(i)] = find(first[k])
            else:
                first[k] = i
    groups = collections.defaultdict(list)
    for i in range(len(entries)):
        groups[find(i)].append(i)
    rank = lambda i: (entries[i]["image_status"] != DOWNLOADED, AGGREGATORS.get(entries[i]["source"], 0), entries[i]["id"])
    n_dup = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=rank)
        main = entries[members[0]]
        main["duplicates"] = [entries[i]["id"] for i in members[1:]]
        for i in members[1:]:
            entries[i]["duplicate_of"] = main["id"]
            n_dup += 1
    # 可能重複：標題（正規化、至少 15 字元）＋年代相同、來源不同、且尚未判定為確定重複
    by_title = collections.defaultdict(list)
    for e in entries:
        tk = title_key(e["title"])
        if tk and e["year"]:
            by_title[(tk, e["year"])].append(e)
    n_maybe = 0
    for group in by_title.values():
        if len({e["source"] for e in group}) < 2:
            continue
        for e in group:
            others = [o["id"] for o in group if o is not e and o["source"] != e["source"]
                      and e.get("duplicate_of") != o["id"] and o.get("duplicate_of") != e["id"]
                      and not (e.get("duplicate_of") and e.get("duplicate_of") == o.get("duplicate_of"))]
            if others:
                e["possible_duplicates"] = others
                n_maybe += 1
    return {"duplicate_of_set": n_dup, "groups": sum(1 for m in groups.values() if len(m) > 1), "possible": n_maybe}


def to_int(v):
    try:
        return int(str(v)[:4])
    except (TypeError, ValueError):
        return None


def license_label(url, note):
    if note and url and "creativecommons.org" in url:
        return note                      # 例如 Commons 的「CC BY 4.0」
    if note and not url:
        return note                      # 例如 Commons 的「Public domain」、Met 的權利聲明
    if url:
        if "publicdomain/mark" in url: return "PDM 1.0"
        if "publicdomain/zero" in url: return "CC0"
        if "licenses/by/" in url: return "CC BY"
        if "InC" in url: return "In Copyright"
        return url
    return note or "授權不明"


def build_entry(rec: dict, prefix: str, folder: str) -> dict:
    obj = rec.get("object_number") or rec.get("source_id")
    image_file = RAW / folder / "images" / f"{obj}.jpg"
    if not rec.get("image_allowed"):
        status = LINK_ONLY
    elif image_file.exists():
        status = DOWNLOADED
    else:
        status = ALLOWED_NOT_DOWNLOADED
    year = to_int(rec.get("year_begin"))
    return {
        "id": f"{prefix}:{obj}",
        "source": rec.get("source"),
        "object_number": obj,
        "title": rec.get("title"),
        "creator": rec.get("creator"),
        "date_text": rec.get("date_text"),
        "year": year,
        "decade": year // 10 * 10 if year is not None else None,
        "dimensions": rec.get("dimensions"),
        "description": rec.get("description_nl") or rec.get("description"),
        "description_lang": "nl" if rec.get("description_nl") else None,
        "license_url": rec.get("license_url"),
        "license_label": license_label(rec.get("license_url"), rec.get("license_note")),
        "image_status": status,
        "image_path": str(image_file.relative_to(ROOT)) if status == DOWNLOADED else None,
        "page_url": rec.get("page_url"),
        "credit": rec.get("credit"),
        "image_size_note": rec.get("image_size_note"),   # 例如 Met 約 600 px、Europeana 縮圖約 400 px
        "problems": [p for p, bad in (
            ("缺年代", year is None),
            ("缺標題", not rec.get("title")),
            ("缺授權", not rec.get("license_url") and not rec.get("license_note")),
        ) if bad],
    }


def read_excluded() -> dict:
    """回傳 {ID: 排除原因}。檔案不存在時回傳空的。"""
    if not EXCLUDED.exists():
        return {}
    with EXCLUDED.open(encoding="utf-8", newline="") as f:
        return {r["id"].strip(): r["reason"].strip() for r in csv.DictReader(f) if r.get("id", "").strip()}


def main() -> int:
    entries, keys, missing = [], [], []
    for name, (prefix, folder) in SOURCES.items():
        path = PROCESSED / folder / "records.jsonl"
        if not path.exists():
            missing.append(str(path.relative_to(ROOT)))
            continue
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    e = build_entry(rec, prefix, folder)
                    entries.append(e)
                    keys.append(match_keys(rec, prefix, e["object_number"]))

    ids = collections.Counter(e["id"] for e in entries)
    dupes = [i for i, n in ids.items() if n > 1]
    if dupes:
        print(f"錯誤：重複 ID {len(dupes)} 個，例如 {dupes[:3]}", file=sys.stderr)
        return 1

    dup_stats = mark_duplicates(entries, keys)

    excluded = read_excluded()
    for e in entries:
        if e["id"] in excluded:
            e["excluded"] = excluded[e["id"]]
    unknown = sorted(set(excluded) - set(ids))
    if unknown:
        print(f"警告：排除清單有 {len(unknown)} 個 ID 不在目錄裡，例如 {unknown[:3]}", file=sys.stderr)

    out = PROCESSED / "catalog.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    meta = {
        "built_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "total": len(entries),
        "by_source": dict(collections.Counter(e["source"] for e in entries)),
        "by_image_status": dict(collections.Counter(e["image_status"] for e in entries)),
        "by_license": dict(collections.Counter(e["license_label"] for e in entries)),
        "by_decade": {str(k): v for k, v in sorted(
            collections.Counter(e["decade"] for e in entries).items(),
            key=lambda kv: (kv[0] is None, kv[0] or 0))},
        "problems": dict(collections.Counter(p for e in entries for p in e["problems"])),
        "duplicates": dup_stats,
        "excluded": dict(collections.Counter(e["excluded"] for e in entries if e.get("excluded"))),
        "missing_sources": missing,
    }
    (PROCESSED / "catalog_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"統一目錄 {meta['total']} 件 → {out.relative_to(ROOT)}")
    for k in ("by_source", "by_image_status", "problems", "duplicates", "excluded"):
        print(f"  {k}: {meta[k]}")
    if missing:
        print(f"  尚未取得的來源檔：{missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
