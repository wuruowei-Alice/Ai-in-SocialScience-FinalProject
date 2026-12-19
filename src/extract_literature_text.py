"""把 docs/literature/fulltext/ 裡的 PDF 轉成純文字，方便搜尋與核對。

- 有文字層的 PDF：用 pdftotext。
- 掃描檔（平均每頁不到 MIN_CHARS_PER_PAGE 個字）：用 pdftoppm 轉圖，再用 tesseract 辨識。
- 輸出到 docs/literature/fulltext/text/<檔名>.txt，每頁前面有「=== page N ===」。
  這個資料夾在 fulltext/ 底下，同樣不進 git（多數是有版權的書）。
- 已經有輸出的檔案會跳過；要重做請加 --force。

需要的外部工具：pdftotext、pdftoppm、pdfinfo（poppler），tesseract。

用法：
    python3 -I src/extract_literature_text.py                # 全部
    python3 -I src/extract_literature_text.py dondis1973.pdf # 指定檔案
"""
import argparse
import concurrent.futures as cf
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "docs" / "literature" / "fulltext"
OUT_DIR = SRC_DIR / "text"
MIN_CHARS_PER_PAGE = 200   # 低於這個數字就當成掃描檔
OCR_DPI = 200
OCR_LANG = "eng"
WORKERS = 6


def page_count(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else 0


def text_layer(pdf, n):
    pages = []
    for i in range(1, n + 1):
        r = subprocess.run(["pdftotext", "-layout", "-f", str(i), "-l", str(i), str(pdf), "-"],
                           capture_output=True, text=True)
        pages.append(r.stdout)
    return pages


def ocr_page(args):
    pdf, i, lang = args
    with tempfile.TemporaryDirectory() as d:
        base = pathlib.Path(d) / "p"
        subprocess.run(["pdftoppm", "-r", str(OCR_DPI), "-f", str(i), "-l", str(i), "-gray", "-png",
                        str(pdf), str(base)], capture_output=True)
        imgs = sorted(pathlib.Path(d).glob("p*.png"))
        if not imgs:
            return i, ""
        r = subprocess.run(["tesseract", str(imgs[0]), "-", "-l", lang, "--psm", "3"],
                           capture_output=True, text=True)
        return i, r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", help="fulltext/ 裡的檔名；不給就處理全部 PDF")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--lang", default=OCR_LANG)
    a = ap.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    pdfs = [SRC_DIR / f for f in a.files] if a.files else sorted(SRC_DIR.glob("*.pdf"))
    for pdf in pdfs:
        out = OUT_DIR / (pdf.stem + ".txt")
        if out.exists() and not a.force:
            print(f"跳過（已有）  {pdf.name}")
            continue
        n = page_count(pdf)
        if n == 0:
            print(f"讀不到頁數    {pdf.name}")
            continue
        pages = text_layer(pdf, n)
        chars = sum(len(p.strip()) for p in pages)
        method = "pdftotext"
        if chars / n < MIN_CHARS_PER_PAGE:
            method = f"tesseract({a.lang})"
            with cf.ThreadPoolExecutor(WORKERS) as ex:
                res = dict(ex.map(ocr_page, [(pdf, i, a.lang) for i in range(1, n + 1)]))
            pages = [res.get(i, "") for i in range(1, n + 1)]
            chars = sum(len(p.strip()) for p in pages)
        with out.open("w", encoding="utf-8") as f:
            for i, p in enumerate(pages, 1):
                f.write(f"\n=== page {i} ===\n{p}")
        print(f"{method:16s} {n:4d} 頁 {chars:8d} 字  {pdf.name}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
