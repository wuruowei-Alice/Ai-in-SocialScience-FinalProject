"""下載開放取用的文獻原文到 docs/literature/fulltext/（只留本機，不進 git）。

清單對應 docs/literature/checklist.md 的 A 區。已存在的檔案不重抓、不覆寫。
只抓開放取用的來源（arXiv、開放取用期刊、機構公開網頁）；被網站擋下時照實回報，不繞過。

    python3 src/fetch_literature.py            # 下載全部
    python3 src/fetch_literature.py --only tojima2026 atypi2021

arXiv 的程式存取規範：每 3 秒最多一次請求。
"""

import argparse
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "literature" / "fulltext"
USER_AGENT = "AISS115-poster-reference/0.2 (https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject; educational, non-commercial) python-urllib"
SLEEP = 4.0

# 代號（與 checklist.md 相同）→（網址, 副檔名）
ITEMS = {
    "lin2024-designprobe": ("https://arxiv.org/pdf/2404.14801", "pdf"),
    "feng2026-posteriq": ("https://arxiv.org/pdf/2603.24078", "pdf"),
    "arnold2024": ("https://arxiv.org/pdf/2411.04663", "pdf"),
    "wilber2017-bam": ("https://arxiv.org/pdf/1704.08614", "pdf"),
    "deganutti2026-gdb": ("https://arxiv.org/pdf/2604.04192", "pdf"),
    "strafforello2024": ("https://arxiv.org/pdf/2409.03521", "pdf"),
    "spinaci2025": ("https://arxiv.org/pdf/2509.18839", "pdf"),
    "karayev2014": ("https://arxiv.org/pdf/1311.3715", "pdf"),
    "yamaguchi2021": ("https://arxiv.org/pdf/2108.01249", "pdf"),
    "hsu2023": ("https://arxiv.org/pdf/2303.15937", "pdf"),
    "hirsch2026-lica": ("https://arxiv.org/pdf/2603.16098", "pdf"),
    "bin2024": ("https://arxiv.org/pdf/2408.00491", "pdf"),
    "tojima2026": ("https://www.mdpi.com/2504-4990/8/12/405/pdf", "pdf"),
    "hkedb": ("https://www.edb.gov.hk/attachment/tc/curriculum-development/kla/arts-edu/resources/va-curri/visual_arts_glossary20171206.pdf", "pdf"),
    "atypi2021": ("https://atypi.org/2021/04/27/atypi-de-adopted-the-vox-atypi-typeface-classification-system/", "html"),
    "cdwa-style": ("https://www.getty.edu/publications/categories-description-works-art/categories/object-architecture-group/5/", "html"),
    "dixon2008": ("https://ualresearchonline.arts.ac.uk/id/eprint/5726/", "html"),
    "iconclass": ("https://iconclass.org/help/outline", "html"),
    "dixon2008-article": ("https://ualresearchonline.arts.ac.uk/id/eprint/5726/1/Dixon_2_-_Describing_Typeforms_%28article%29.pdf", "pdf"),  # CC BY
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), r.headers.get("Content-Type", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="只下載這些代號")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    todo = args.only or list(ITEMS)
    ok = skipped = failed = 0
    for key in todo:
        if key not in ITEMS:
            print(f"{key}: 不在清單裡")
            failed += 1
            continue
        url, ext = ITEMS[key]
        dest = OUT / f"{key}.{ext}"
        if dest.exists():
            print(f"{key}: 已存在，略過")
            skipped += 1
            continue
        try:
            body, ctype = fetch(url)
        except urllib.error.HTTPError as e:
            print(f"{key}: 失敗 HTTP {e.code}")
            failed += 1
            time.sleep(SLEEP)
            continue
        except Exception as e:  # 連線逾時等
            print(f"{key}: 失敗 {type(e).__name__}")
            failed += 1
            time.sleep(SLEEP)
            continue
        if ext == "pdf" and not body.startswith(b"%PDF"):
            print(f"{key}: 回傳的不是 PDF（{ctype}），不存檔")
            failed += 1
        else:
            dest.write_bytes(body)
            print(f"{key}: 已下載 {len(body) / 1e6:.1f} MB")
            ok += 1
        time.sleep(SLEEP)
    print(f"完成：下載 {ok}、略過 {skipped}、失敗 {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
