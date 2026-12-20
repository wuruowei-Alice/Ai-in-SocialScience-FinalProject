"""嵌入模型的共用部分：載入 jina-clip-v2、把圖片或文字轉成向量、讀寫向量檔。

離線前處理（src/build_embeddings.py）與查詢（src/search_trial.py，之後的 chatbot 後端）都從這裡載入模型，
確保兩邊用的是同一個模型、同一個版本、同一種正規化方式。

模型：jinaai/jina-clip-v2（CC BY-NC 4.0，見 docs/DECISIONS.md 第 20 筆）。
它的程式碼不在 transformers 套件裡，而是放在 Hugging Face 的 jinaai/jina-clip-implementation，
載入時要 trust_remote_code=True（執行 Jina AI 放在該處的程式）。這裡用版本編號把模型與程式碼都固定住，
之後對方更新不會默默換掉我們用的版本。要升級時改下面兩個常數，並重算整個圖庫的向量。
"""

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MODEL_ID = "jinaai/jina-clip-v2"
MODEL_REVISION = "e10d47f5691d0454a0fb5d13f46f2199b74cb436"  # 2026-12-19 查到的 main
CODE_REVISION = "39e6a55ae971b59bea6e44675d237c99762e7ee2"  # jinaai/jina-clip-implementation
MODEL_SLUG = "jina-clip-v2"
DIM = 1024

EMBED_DIR = ROOT / "data" / "processed" / "embeddings" / MODEL_SLUG
VECTORS_PATH = EMBED_DIR / "image_vectors.npy"
IDS_PATH = EMBED_DIR / "image_ids.json"
META_PATH = EMBED_DIR / "meta.json"


def pick_device(name="auto"):
    import torch

    if name != "auto":
        return name
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def load_model(device="auto", text_only=None):
    """回傳 (model, device, 載入秒數)。第一次執行會從 Hugging Face 下載權重（約 1.7 GB）。

    text_only：只留文字端，把圖片端從記憶體放掉（約少 300M 個參數）。線上服務只需要把查詢句轉成向量，
    館藏圖片的向量是事先算好的，所以可以這樣省記憶體；設了之後 encode_images 不能用。
    沒有指定時看環境變數 EMBED_TEXT_ONLY（等於 1 就開）。
    """
    import gc
    import os

    import torch

    if text_only is None:
        text_only = os.getenv("EMBED_TEXT_ONLY") == "1"
    from transformers import AutoImageProcessor, AutoModel, AutoTokenizer

    device = pick_device(device)
    started = time.time()
    model = AutoModel.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        code_revision=CODE_REVISION,
        trust_remote_code=True,
    )
    # 不在 from_pretrained 傳 torch_dtype：這個模型自己的設定類別會把它當成字串處理而出錯。
    # 載入後統一轉成 float32（設定檔預設是 bfloat16，Mac 的 MPS 與 CPU 用 float32 較穩）。
    if text_only:
        model.vision_model = None
        gc.collect()
    model.eval()
    model.to(device=device, dtype=torch.float32)
    # 分詞器與圖片前處理也在這裡用同一個版本載入。模型自己會在第一次用到時才載入，
    # 而且不帶版本編號；先放好就不會抓到別的版本，離線時也不會因為沒快取而失敗。
    model.tokenizer = AutoTokenizer.from_pretrained(
        MODEL_ID, revision=MODEL_REVISION, code_revision=CODE_REVISION, trust_remote_code=True
    )
    if not text_only:
        model.preprocess = AutoImageProcessor.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION, code_revision=CODE_REVISION, trust_remote_code=True
        )
    return model, device, time.time() - started


def _normalize(arr):
    import numpy as np

    arr = np.asarray(arr, dtype="float32")
    if arr.ndim == 1:
        arr = arr[None, :]
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


def encode_images(model, images, batch_size=8):
    """images：PIL.Image 的清單。回傳 L2 正規化後的 float32 陣列（N × 1024）。"""
    import torch

    with torch.inference_mode():
        out = model.encode_image(images, batch_size=batch_size, convert_to_numpy=True)
    return _normalize(out)


def encode_queries(model, texts, batch_size=8):
    """texts：查詢句的清單。用模型卡建議的 retrieval.query 任務。回傳正規化後的陣列。"""
    import torch

    with torch.inference_mode():
        out = model.encode_text(
            list(texts), task="retrieval.query", batch_size=batch_size, convert_to_numpy=True
        )
    return _normalize(out)


def load_index():
    """回傳 (ids, vectors, meta)。向量已正規化，所以內積就是餘弦相似度。"""
    import numpy as np

    ids = json.loads(IDS_PATH.read_text(encoding="utf-8"))
    vectors = np.load(VECTORS_PATH)
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    if len(ids) != len(vectors):
        raise ValueError(f"向量檔與 ID 清單筆數不一致：{len(vectors)} 與 {len(ids)}")
    return ids, vectors, meta


def save_index(ids, vectors, meta):
    import numpy as np

    EMBED_DIR.mkdir(parents=True, exist_ok=True)
    tmp = VECTORS_PATH.with_suffix(".tmp.npy")
    np.save(tmp, np.asarray(vectors, dtype="float32"))
    tmp.replace(VECTORS_PATH)
    IDS_PATH.write_text(json.dumps(ids, ensure_ascii=False), encoding="utf-8")
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
