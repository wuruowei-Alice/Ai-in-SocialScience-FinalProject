"""把各來源的整理檔合併成跨來源統一目錄。

讀：data/processed/<來源>/records.jsonl（各來源抓取程式的 parse 階段產生）
寫：data/processed/catalog.jsonl（每件一行）與 data/processed/catalog_meta.json（統計）

統一 ID 為「來源代號:館藏號」，例如 rijks:RP-P-2015-26-2137。圖片、文字描述、向量都用這個 ID 對應。
data/processed/ 可隨時重新產生，所以這兩個檔每次重跑都會更新；data/raw/ 不會被動到。

用法：python3 src/build_catalog.py
"""
from __future__ import annotations

import collections
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

# 來源名稱 → (ID 代號, data/raw 與 data/processed 底下的資料夾名)
SOURCES = {
    "Rijksmuseum": ("rijks", "rijksmuseum"),
}

# 圖片狀態
DOWNLOADED = "downloaded"                    # 授權允許，且圖檔已在 data/raw
ALLOWED_NOT_DOWNLOADED = "allowed_not_downloaded"  # 授權允許，但這次沒抽到下載
LINK_ONLY = "link_only"                      # 授權不允許下載，只留連結（DECISIONS 第 6 筆）


def to_int(v):
    try:
        return int(str(v)[:4])
    except (TypeError, ValueError):
        return None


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
        "image_status": status,
        "image_path": str(image_file.relative_to(ROOT)) if status == DOWNLOADED else None,
        "page_url": rec.get("page_url"),
        "credit": rec.get("credit"),
        "problems": [p for p, bad in (
            ("缺年代", year is None),
            ("缺標題", not rec.get("title")),
            ("缺授權", not rec.get("license_url")),
        ) if bad],
    }


def main() -> int:
    entries, missing = [], []
    for name, (prefix, folder) in SOURCES.items():
        path = PROCESSED / folder / "records.jsonl"
        if not path.exists():
            missing.append(str(path.relative_to(ROOT)))
            continue
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    entries.append(build_entry(json.loads(line), prefix, folder))

    ids = collections.Counter(e["id"] for e in entries)
    dupes = [i for i, n in ids.items() if n > 1]
    if dupes:
        print(f"錯誤：重複 ID {len(dupes)} 個，例如 {dupes[:3]}", file=sys.stderr)
        return 1

    out = PROCESSED / "catalog.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    meta = {
        "built_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "total": len(entries),
        "by_source": dict(collections.Counter(e["source"] for e in entries)),
        "by_image_status": dict(collections.Counter(e["image_status"] for e in entries)),
        "by_license": dict(collections.Counter(e["license_url"] for e in entries)),
        "by_decade": {str(k): v for k, v in sorted(
            collections.Counter(e["decade"] for e in entries).items(),
            key=lambda kv: (kv[0] is None, kv[0] or 0))},
        "problems": dict(collections.Counter(p for e in entries for p in e["problems"])),
        "missing_sources": missing,
    }
    (PROCESSED / "catalog_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"統一目錄 {meta['total']} 件 → {out.relative_to(ROOT)}")
    for k in ("by_source", "by_image_status", "problems"):
        print(f"  {k}: {meta[k]}")
    if missing:
        print(f"  尚未取得的來源檔：{missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
