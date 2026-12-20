"""正式的檢索模組：chatbot 後端的 search_references 工具會呼叫這裡。

找法（docs/DECISIONS.md 第 22 筆）：
    中文原句與英文檢索句各自轉成向量 → 相加 → 正規化 → 和圖庫向量算相似度。
    只給其中一句也可以。

「像這張，但……」：
    參考圖的向量 × ref_weight ＋ 修改要求的文字向量 ×（1 − ref_weight）→ 正規化 → 比對。
    結果不含參考圖本身。

回傳的每一筆候選只放目錄與色票裡真的有的資料；作者、授權、連結一律照目錄原樣，不做任何推測。
標籤與圖說來自離線標註（data/processed/annotations.jsonl，由 src/annotate_catalog.py 產生），是模型看圖標的、
可能有誤：放在 labels_l1、labels_l2、caption 與 annotation。還沒標註的項目，或沒有這個檔時，這幾欄是空的。

用法（終端機試找）：
    .venv/bin/python src/retrieval.py --zh "包浩斯風格的音樂會海報" --en "Bauhaus style concert poster with geometric shapes"
    .venv/bin/python src/retrieval.py --ref rijks:RP-P-2015-26-2137 --zh "暖一點" --en "warm orange and red colours"
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import embedding as emb  # noqa: E402

ROOT = emb.ROOT
CATALOG = ROOT / "data" / "processed" / "catalog.jsonl"
PALETTE = ROOT / "data" / "processed" / "palette.jsonl"
ANNOTATIONS = ROOT / "data" / "processed" / "annotations.jsonl"
# annotation 裡放哪些面向（名稱是標註檔 facets 的鍵）。版面、欄數、密度不放：同一份清單重跑，
# 版面選到的組合常常不一樣，不適合當資料顯示（docs/DECISIONS.md 第 28 筆）。
ANNOTATION_FACETS = ["object_type", "style", "image_type", "drawing", "print_process", "type_class", "mood", "purpose"]

METHOD = "merge_zh_en_v1"  # 寫進每次檢索的紀錄，之後換找法時改這個名字
DEFAULT_K = 12
# 「像這張，但……」時參考圖占的比重。2026-12-19 用「暖一點」試過 0.3–0.8：
# 0.6–0.7 時結果有變暖、也還像參考圖；0.5 以下開始不像。只用 2 張參考圖算數字、1 張看圖，依據很薄，之後要再測。
DEFAULT_REF_WEIGHT = 0.6


def _read_jsonl(path):
    rows = []
    for line in path.read_text(encoding="utf-8").split("\n"):  # 不用 splitlines：資料裡有 U+2028
        if line.strip():
            rows.append(json.loads(line))
    return rows


class Retriever:
    def __init__(self, device="auto"):
        self.ids, self.vectors, self.index_meta = emb.load_index()
        self.pos = {i: n for n, i in enumerate(self.ids)}
        self.catalog = {r["id"]: r for r in _read_jsonl(CATALOG)}
        self.palette = {r["id"]: r for r in _read_jsonl(PALETTE)} if PALETTE.exists() else {}
        self.annotations = ({r["id"]: r for r in _read_jsonl(ANNOTATIONS) if r.get("status") == "ok"}
                            if ANNOTATIONS.exists() else {})
        self._device = device
        self._model = None

    @property
    def model(self):
        if self._model is None:
            self._model, self._device, _ = emb.load_model(self._device)
        return self._model

    def warm_up(self):
        """先載入模型並跑一次，讓第一個使用者不用等。"""
        emb.encode_queries(self.model, ["暖機"])

    def _text_vector(self, query_zh, query_en):
        import numpy as np

        texts = [t.strip() for t in (query_zh, query_en) if t and t.strip()]
        if not texts:
            return None
        v = emb.encode_queries(self.model, texts).sum(axis=0)
        return v / np.linalg.norm(v)

    def search(self, query_zh=None, query_en=None, reference_id=None, k=DEFAULT_K,
               ref_weight=DEFAULT_REF_WEIGHT, year_from=None, year_to=None):
        """回傳 {"method", "used", "candidates": [...]}。找不到可用的輸入時 candidates 是空的，並附 error。"""
        import numpy as np

        text_vec = self._text_vector(query_zh, query_en)
        used = {"query_zh": query_zh, "query_en": query_en, "reference_id": reference_id,
                "ref_weight": None, "year_from": year_from, "year_to": year_to}

        if reference_id:
            if reference_id not in self.pos:
                return {"method": METHOD, "used": used, "candidates": [],
                        "error": f"找不到參考作品 {reference_id}"}
            ref_vec = self.vectors[self.pos[reference_id]]
            if text_vec is None:
                q = ref_vec
                used["ref_weight"] = 1.0
            else:
                q = ref_weight * ref_vec + (1 - ref_weight) * text_vec
                q = q / np.linalg.norm(q)
                used["ref_weight"] = ref_weight
        elif text_vec is not None:
            q = text_vec
        else:
            return {"method": METHOD, "used": used, "candidates": [], "error": "沒有查詢句也沒有參考作品"}

        scores = self.vectors @ q
        candidates = []
        for j in np.argsort(-scores):
            item_id = self.ids[j]
            item = self.catalog.get(item_id)
            if item is None or item_id == reference_id or item.get("duplicate_of") or item.get("excluded"):
                continue
            year = item.get("year")
            if (year_from or year_to) and year is None:
                continue
            if year_from and year < year_from:
                continue
            if year_to and year > year_to:
                continue
            candidates.append(self._candidate(item, float(scores[j])))
            if len(candidates) >= k:
                break
        return {"method": METHOD, "used": used, "candidates": candidates}

    def _candidate(self, item, score):
        pal = self.palette.get(item["id"], {})
        colors = list(pal.get("colors") or [])
        ground = pal.get("ground_index")
        ground_color = None
        if colors and ground is not None and 0 <= ground < len(colors):
            ground_color = colors[ground]
            colors.append(colors.pop(ground))  # 底色（多半是紙）排最後，其餘照面積
        year = item.get("year")
        return {
            "id": item["id"],
            "title": item.get("title") or "（無題名）",
            "year": str(year) if year else (item.get("date_text") or "年代不明"),
            "creator": item.get("creator") or "作者不明",
            "institution": item.get("credit") or item.get("source"),
            "license": item.get("license_label"),
            "license_url": item.get("license_url"),
            "url": item.get("page_url"),
            "colors": colors,
            "ground_color": ground_color,  # 有的話也是 colors 的最後一個
            **self._annotation_fields(item["id"]),
            "image_path": item.get("image_path"),
            "score": round(score, 4),
        }

    def get_candidate(self, item_id):
        """一件作品的資料（和 search 回傳的候選同一個格式，沒有分數）。不在圖庫、重複或被排除時回傳 None。"""
        item = self.catalog.get(item_id)
        if item is None or item_id not in self.pos or item.get("duplicate_of") or item.get("excluded"):
            return None
        c = self._candidate(item, 0.0)
        c["score"] = None
        return c

    def _annotation_fields(self, item_id):
        """離線標註的欄位。都是模型看圖標的，可能有誤；沒有標註時回傳空值。"""
        ann = self.annotations.get(item_id)
        if not ann:
            return {"labels_l1": [], "labels_l2": [], "caption": None, "annotation": None}
        facets = ann.get("facets") or {}
        info = {k: facets.get(k) or [] for k in ANNOTATION_FACETS}
        style = (ann.get("labels") or {}).get("style") or {}
        info["style_confidence"] = style.get("confidence")       # high／medium／low
        # 印製方式只有依據是館方寫明或從圖片看出來時才有值（標註檔已經濾過）；依據一併附上
        info["print_process_basis"] = ann.get("print_process_basis") if info["print_process"] else None
        info["has_image"] = (ann.get("labels") or {}).get("has_image")
        info["label_version"] = ann.get("label_version")
        info["model"] = ann.get("model")
        return {"labels_l1": ann.get("labels_l1") or [], "labels_l2": ann.get("labels_l2") or [],
                "caption": ann.get("caption"), "annotation": info}


_shared = None
_shared_lock = None


def get_shared(device="auto"):
    """整個程序共用的 Retriever（含已載入並暖機的模型）。第一次呼叫時建立，之後直接回傳同一個。

    線上的容器在啟動時就由 src/serve.py 在背景呼叫它，所以第一位使用者進來時模型多半已經載好；
    還沒載好的話，這裡會等到載完（不會載兩次）。
    """
    import threading

    global _shared, _shared_lock
    if _shared_lock is None:
        _shared_lock = threading.Lock()
    with _shared_lock:
        if _shared is None:
            r = Retriever(device)
            r.warm_up()
            _shared = r
        return _shared


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zh", help="中文原句")
    ap.add_argument("--en", help="英文檢索句")
    ap.add_argument("--ref", help="參考作品的 id")
    ap.add_argument("--ref-weight", type=float, default=DEFAULT_REF_WEIGHT)
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--year-from", type=int)
    ap.add_argument("--year-to", type=int)
    ap.add_argument("--json", action="store_true", help="輸出完整 JSON")
    args = ap.parse_args()

    r = Retriever()
    out = r.search(args.zh, args.en, args.ref, k=args.k, ref_weight=args.ref_weight,
                   year_from=args.year_from, year_to=args.year_to)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    if out.get("error"):
        print("錯誤：", out["error"])
    for n, c in enumerate(out["candidates"], 1):
        print(f"{n:2d}. {c['score']:.3f}  {c['id']}  {c['title'][:44]}｜{c['year']}｜{c['license']}｜{' '.join(c['colors'][:3])}")


if __name__ == "__main__":
    main()
