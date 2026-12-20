"""把正式部署的容器需要的東西集中到 src/deploy/bundle/（不進 git），Dockerfile 只複製這個資料夾。

容器的磁碟是暫時的，睡著再醒來會回到映像檔的內容，而且執行時不連 Hugging Face，
所以程式、提示、目錄、色票、圖片向量、圖片和模型權重都要事先放進映像檔。

放進去的東西：
    src/            app.py、chatbot.py、retrieval.py、embedding.py、ui/
    prompts/        system_v*.md
    .streamlit/     config.toml
    data/processed/ catalog.jsonl（只留有圖片向量的那些列）、palette.jsonl、embeddings/、
                    annotations.jsonl（離線標註的精簡版：只留檢索與詳細卡會用到的欄位，見 slim_annotation）
    data/raw/…      會被檢索到的圖片（不含被標成重複或排除的）
    hf/hub/         jina-clip-v2 的模型快取（從本機的 Hugging Face 快取複製，保留符號連結）

沒有放進去的：key.env、logs/、knowledge/、文獻、其他來源的 metadata、沒有下載圖片的目錄列。

用法：
    .venv/bin/python src/build_deploy_bundle.py            # 重新產生整個 bundle
    .venv/bin/python src/build_deploy_bundle.py --check    # 只檢查現有的 bundle，不重做
"""

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "src" / "deploy" / "bundle"
HF_HUB = Path.home() / ".cache" / "huggingface" / "hub"
MODEL_REPOS = [
    "models--jinaai--jina-clip-v2",
    "models--jinaai--jina-clip-implementation",
    "models--jinaai--jina-embeddings-v3",
    "models--jinaai--xlm-roberta-flash-implementation",
]
CODE_FILES = ["src/app.py", "src/serve.py", "src/chatbot.py", "src/retrieval.py", "src/embedding.py", "src/eventlog.py", "src/icon.py",
              "src/ui/theme.css", "src/ui/app.css", ".streamlit/config.toml"]
FORBIDDEN = ["key.env", ".env", ".dev.vars", "logs", "knowledge", "literature"]
# 標註檔帶上去的面向：和 src/app.py 詳細卡顯示的一致。氛圍的類別名稱取自書籍、版面類不穩定，都不帶。
ANNOTATION_FACETS = ["object_type", "style", "image_type", "drawing", "print_process", "type_class", "purpose"]


def slim_annotation(rec):
    """標註檔的精簡版：只留 src/retrieval.py 會讀、介面會顯示的欄位。

    不帶：模型回傳的完整 labels（id）、用量、檢查備註、氛圍與版面類的面向，以及混有氛圍詞的 labels_l1／labels_l2。
    """
    labels = rec.get("labels") or {}
    facets = rec.get("facets") or {}
    return {
        "id": rec["id"], "status": rec["status"], "caption": rec.get("caption"),
        "facets": {k: facets.get(k) or [] for k in ANNOTATION_FACETS},
        "print_process_basis": rec.get("print_process_basis"),
        "labels": {"style": {"confidence": (labels.get("style") or {}).get("confidence")}, "has_image": labels.get("has_image")},
        "labels_l1": [], "labels_l2": [],
        "label_version": rec.get("label_version"), "prompt_version": rec.get("prompt_version"), "model": rec.get("model"),
    }


def folder_size(path):
    """實際占用的大小（符號連結不重複計算）。"""
    return sum(p.lstat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def build():
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    BUNDLE.mkdir(parents=True)

    for rel in CODE_FILES:
        dst = BUNDLE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
    (BUNDLE / "prompts").mkdir()
    for p in sorted((ROOT / "prompts").glob("system_v*.md")):
        shutil.copy2(p, BUNDLE / "prompts" / p.name)

    processed = BUNDLE / "data" / "processed"
    processed.mkdir(parents=True)
    ids = set(json.loads((ROOT / "data/processed/embeddings/jina-clip-v2/image_ids.json").read_text(encoding="utf-8")))
    kept, images = [], []
    for line in (ROOT / "data/processed/catalog.jsonl").read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        row = json.loads(line)
        if row["id"] in ids:
            kept.append(line)
            if not (row.get("duplicate_of") or row.get("excluded")) and row.get("image_path"):
                images.append(row["image_path"])
    (processed / "catalog.jsonl").write_text("\n".join(kept) + "\n", encoding="utf-8")
    shutil.copy2(ROOT / "data/processed/palette.jsonl", processed / "palette.jsonl")
    # 離線標註：只帶會被檢索到的那些圖（不含重複與排除的），而且只留精簡欄位。沒有標註檔就不帶，介面那一段不會出現。
    annotations = 0
    ann_src = ROOT / "data/processed/annotations.jsonl"
    if ann_src.exists():
        shown = {json.loads(l)["id"] for l in kept
                 if not (json.loads(l).get("duplicate_of") or json.loads(l).get("excluded"))}
        latest = {}
        for line in ann_src.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                rec = json.loads(line)
                latest[rec["id"]] = rec
        rows = [slim_annotation(r) for i, r in latest.items() if i in shown and r.get("status") == "ok"]
        (processed / "annotations.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        annotations = len(rows)
    shutil.copytree(ROOT / "data/processed/embeddings", processed / "embeddings")

    missing = []
    for rel in images:
        src, dst = ROOT / rel, BUNDLE / rel
        if not src.exists():
            missing.append(rel)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    hub = BUNDLE / "hf" / "hub"
    hub.mkdir(parents=True)
    for repo in MODEL_REPOS:
        if not (HF_HUB / repo).exists():
            sys.exit(f"本機沒有模型快取 {repo}；先執行一次 src/build_embeddings.py 或 src/search_trial.py")
        # cp -a 保留快取裡 snapshots → blobs 的符號連結，不然權重會被複製兩份
        subprocess.run(["cp", "-a", str(HF_HUB / repo), str(hub / repo)], check=True)

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", *CODE_FILES, "prompts"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip())
    manifest = {
        "built_at_taipei": datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M:%S"),
        "git_commit": commit,
        "uncommitted_changes_in_bundled_code": dirty,
        "catalog_rows": len(kept),
        "images": len(images) - len(missing),
        "images_missing": missing,
        "annotations": annotations,
        "prompts": sorted(p.name for p in (BUNDLE / "prompts").iterdir()),
        "size_mb": {name: round(folder_size(BUNDLE / name) / 1e6, 1) for name in ("src", "data", "hf")},
    }
    (BUNDLE / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def check():
    """確認 bundle 裡沒有不該帶上去的東西，而且需要的檔案都在。回傳問題清單。"""
    problems = []
    if not BUNDLE.exists():
        return ["bundle 不存在"]
    for p in BUNDLE.rglob("*"):
        parts = set(p.relative_to(BUNDLE).parts)
        if parts & set(FORBIDDEN):
            problems.append(f"不該出現：{p.relative_to(BUNDLE)}")
    for rel in CODE_FILES + ["data/processed/catalog.jsonl", "data/processed/palette.jsonl",
                             "data/processed/embeddings/jina-clip-v2/image_vectors.npy", "manifest.json"]:
        if not (BUNDLE / rel).exists():
            problems.append(f"缺少：{rel}")
    ann = BUNDLE / "data/processed/annotations.jsonl"
    if ann.exists():
        for line in ann.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                rec = json.loads(line)
                extra = set(rec.get("facets") or {}) - set(ANNOTATION_FACETS)
                if extra or rec.get("labels_l1") or rec.get("labels_l2") or "usage" in rec:
                    problems.append(f"標註檔帶了不該帶的欄位：{rec['id']} {sorted(extra)}")
                    break
    elif (ROOT / "data/processed/annotations.jsonl").exists():
        problems.append("缺少：data/processed/annotations.jsonl（本機有標註檔，但 bundle 裡沒有）")
    for p in (BUNDLE / "hf").rglob("*"):
        if p.is_symlink() and not p.exists():
            problems.append(f"模型快取的連結斷了：{p.relative_to(BUNDLE)}")
    for p in BUNDLE.rglob("*"):
        if p.is_file() and not p.is_symlink() and p.suffix in (".py", ".md", ".toml", ".css", ".json", ".jsonl") and p.stat().st_size < 30e6:
            text = p.read_text(encoding="utf-8", errors="ignore")
            if "sk-ant-" in text:
                problems.append(f"疑似含有金鑰：{p.relative_to(BUNDLE)}")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="只檢查現有的 bundle")
    args = ap.parse_args()
    if not args.check:
        print(json.dumps(build(), ensure_ascii=False, indent=2))
    problems = check()
    print("檢查：", "沒有發現問題" if not problems else "\n  ".join(["發現問題："] + problems))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
