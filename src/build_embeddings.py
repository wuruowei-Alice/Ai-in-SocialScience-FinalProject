"""離線前處理：把統一目錄裡已下載的海報圖片各算成一個向量。

輸入：data/processed/catalog.jsonl（image_status == "downloaded" 的項目）
輸出：data/processed/embeddings/jina-clip-v2/
        image_vectors.npy   float32，N × 1024，已做 L2 正規化
        image_ids.json      和向量同順序的目錄 ID
        meta.json           模型與版本、裝置、筆數、失敗清單、花費時間

可以中斷後重跑：已有向量的圖會跳過；--force 全部重算。
不呼叫任何付費 API；第一次執行會從 Hugging Face 下載模型權重（約 1.7 GB）。

用法：
    .venv/bin/python src/build_embeddings.py --limit 16     # 先試 16 張
    .venv/bin/python src/build_embeddings.py                # 算完整個圖庫
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import embedding as emb  # noqa: E402

ROOT = emb.ROOT
CATALOG = ROOT / "data" / "processed" / "catalog.jsonl"
MAX_SIDE = 1024  # 模型內部會再縮到 512×512；先縮小只是省記憶體
SAVE_EVERY = 25  # 每幾批存一次，中斷時少重算


def load_downloaded():
    rows = []
    for line in CATALOG.read_text(encoding="utf-8").split("\n"):  # 不用 splitlines：資料裡有 U+2028
        if line.strip():
            row = json.loads(line)
            if row.get("image_status") == "downloaded" and row.get("image_path"):
                rows.append(row)
    return rows


def open_image(path):
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(path)
    im.draft("RGB", (MAX_SIDE, MAX_SIDE))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=0, help="只處理前幾張（測試用）")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--device", default="auto", help="auto、mps、cpu")
    ap.add_argument("--force", action="store_true", help="忽略既有向量，全部重算")
    args = ap.parse_args()

    import numpy as np

    rows = load_downloaded()
    if args.limit:
        rows = rows[: args.limit]
    print(f"目錄中已下載的圖片：{len(rows)} 張")

    done = {}
    old_meta = {}
    if not args.force and emb.VECTORS_PATH.exists() and emb.IDS_PATH.exists():
        ids, vectors, old_meta = emb.load_index()
        same_model = (
            old_meta.get("model_revision") == emb.MODEL_REVISION
            and old_meta.get("code_revision") == emb.CODE_REVISION
        )
        if same_model:
            done = {i: v for i, v in zip(ids, vectors)}
            print(f"既有向量：{len(done)} 筆，會跳過")
        else:
            print("既有向量是用不同版本的模型算的，全部重算")

    todo = [r for r in rows if r["id"] not in done]
    failures = []
    started = time.time()
    load_seconds = 0.0
    device = old_meta.get("device", "")

    if todo:
        model, device, load_seconds = emb.load_model(args.device)
        print(f"模型載入 {load_seconds:.1f} 秒，裝置 {device}；要算 {len(todo)} 張")
        for b, start in enumerate(range(0, len(todo), args.batch_size), 1):
            batch = todo[start : start + args.batch_size]
            images, kept = [], []
            for r in batch:
                try:
                    images.append(open_image(ROOT / r["image_path"]))
                    kept.append(r)
                except Exception as e:  # 壞檔、讀不到：記下來，跳過
                    failures.append({"id": r["id"], "error": f"{type(e).__name__}: {e}"[:200]})
            if images:
                vecs = emb.encode_images(model, images, batch_size=args.batch_size)
                for r, v in zip(kept, vecs):
                    done[r["id"]] = v
            if b % SAVE_EVERY == 0:
                _save(rows, done, failures, device, load_seconds, started, partial=True)
                n = min(start + args.batch_size, len(todo))
                rate = n / (time.time() - started - load_seconds + 1e-9)
                print(f"  {n}/{len(todo)}（每秒 {rate:.1f} 張）", flush=True)

    meta = _save(rows, done, failures, device, load_seconds, started, partial=False)
    print(json.dumps({k: meta[k] for k in ("count", "failed_count", "seconds", "device")}, ensure_ascii=False))
    if failures:
        print("失敗：", json.dumps(failures[:10], ensure_ascii=False))

    ids, vectors, _ = emb.load_index()
    norms = np.linalg.norm(vectors, axis=1)
    print(f"檢查：{vectors.shape}，長度最小 {norms.min():.4f}、最大 {norms.max():.4f}，含 NaN：{bool(np.isnan(vectors).any())}")


def _save(rows, done, failures, device, load_seconds, started, partial):
    import numpy as np

    order = [r["id"] for r in rows if r["id"] in done]
    vectors = np.stack([done[i] for i in order]) if order else np.zeros((0, emb.DIM), dtype="float32")
    meta = {
        "model": emb.MODEL_ID,
        "model_revision": emb.MODEL_REVISION,
        "code_revision": emb.CODE_REVISION,
        "dim": int(vectors.shape[1]) if len(order) else emb.DIM,
        "normalized": True,
        "count": len(order),
        "failed_count": len(failures),
        "failed": failures,
        "device": device,
        "model_load_seconds": round(load_seconds, 1),
        "seconds": round(time.time() - started, 1),
        "partial": partial,
        "image_max_side": MAX_SIDE,
        "built_at_taipei": datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M:%S"),
    }
    emb.save_index(order, vectors, meta)
    return meta


if __name__ == "__main__":
    main()
