"""查風格詞在 Getty AAT 的編號，以及 AAT 收錄的繁體中文偏好譯名與範圍註。

    python3 src/lookup_aat.py                       # 查預設的候選風格詞
    python3 src/lookup_aat.py "Art Deco" "Bauhaus"  # 只查指定的詞

來源：
- Getty AAT 網路服務（AATGetTermMatch）：用英文詞找編號。AAT 以 ODC-By 1.0 開放。
- Getty AAT 的 JSON（vocab.getty.edu/aat/<編號>.json）：用編號讀繁體中文詞與中文範圍註。
  這些中文內容是 AAT-Taiwan（中央研究院）貢獻給 Getty 的。AAT-Taiwan 網站本身（aat.teldap.tw）
  2026-12-15 對程式請求回傳 401，所以不直接讀它。

原始回應存在 data/raw/aat/（已存在就不重抓、不覆寫）；整理結果寫到 data/processed/aat/style_terms.jsonl。
只留「風格與時代層面」的條目。查不到的詞照實記為 not_found，不猜。
"""

import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "aat"
OUT = ROOT / "data" / "processed" / "aat" / "style_terms.jsonl"
USER_AGENT = "AISS115-poster-reference/0.2 (https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject; educational, non-commercial) python-urllib"
SLEEP = 1.5

# 海報史常見的風格與流派（候選，之後建標籤清單時再刪減）
DEFAULT_TERMS = [
    "Art Nouveau", "Jugendstil", "Vienna Secession", "Arts and Crafts", "Symbolist", "Japonisme",
    "Ukiyo-e", "Art Deco", "Plakatstil", "Sachplakat", "Expressionist", "Futurist", "Cubist",
    "Dada", "Constructivist", "Suprematist", "De Stijl", "Bauhaus", "Surrealist",
    "New Objectivity", "Socialist Realism", "Modernist", "International Style",
    "International Typographic Style", "Swiss Style", "Streamlined Moderne", "Pop",
    "Psychedelic", "Op Art", "Postmodern", "Minimal", "Victorian", "Belle Epoque",
    "Realist", "Impressionist", "Post-Impressionist",
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="replace")


def cached(path, url):
    if path.exists():
        return path.read_text(encoding="utf-8")
    text = get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    time.sleep(SLEEP)
    return text


def slug(term):
    return re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-")


def match(term, any_facet=False):
    """回傳 [(編號, 英文偏好詞, 上位層級字串)]。預設只留風格與時代層面；any_facet=True 時不限層面。"""
    q = urllib.parse.quote(f'"{term}"')
    url = f"http://vocabsservices.getty.edu/AATService.asmx/AATGetTermMatch?term={q}&logop=and&notes="
    xml = cached(RAW / f"match_{slug(term)}.xml", url)
    out = []
    for subj in re.findall(r"<Subject>(.*?)</Subject>", xml, flags=re.S):
        sid = re.search(r"<Subject_ID>(\d+)</Subject_ID>", subj)
        pref = re.search(r"<Preferred_Term[^>]*>(.*?)</Preferred_Term>", subj, flags=re.S)
        parent = re.search(r"<Preferred_Parent>(.*?)</Preferred_Parent>", subj, flags=re.S)
        if not (sid and pref and parent):
            continue
        parent_s = html.unescape(parent.group(1))
        if not any_facet and "Styles and Periods Facet" not in parent_s:
            continue
        out.append((sid.group(1), html.unescape(pref.group(1)).strip(), parent_s))
    return out


def chinese(aat_id):
    """讀 Getty AAT 的 JSON：繁體中文偏好詞、非偏好詞、中文範圍註。沒有中文詞回傳 None。"""
    text = cached(RAW / f"aat_{aat_id}.json", f"https://vocab.getty.edu/aat/{aat_id}.json")
    d = json.loads(text)

    def is_zh(o):
        return any(x.get("_label") == "Chinese (traditional)" for x in o.get("language", []))

    def kinds(o):
        return [x.get("_label", "") for x in o.get("classified_as", [])]

    pref, nonpref = [], []
    for n in d.get("identified_by", []):
        if n.get("type") == "Name" and is_zh(n):
            (pref if any(k.startswith("descriptors") for k in kinds(n)) else nonpref).append(n.get("content"))
    note = None
    for n in d.get("subject_of", []) + d.get("referred_to_by", []):
        if is_zh(n) and "descriptive note" in kinds(n):
            note = n.get("content")
            break
    if not pref:
        return None
    return {"zh_preferred": pref[0], "zh_non_preferred": nonpref, "zh_scope_note": note}


def main():
    # 用法補充：--any-facet 不限層面（查技法、物件類型等）；--out 檔名 另存，不覆蓋風格詞的結果。
    args = sys.argv[1:]
    any_facet = "--any-facet" in args
    out = OUT
    if "--out" in args:
        out = OUT.parent / args[args.index("--out") + 1]
        del args[args.index("--out"):args.index("--out") + 2]
    args = [a for a in args if a != "--any-facet"]
    # 其他以 - 開頭的參數（例如 --help）不是查詢詞：印出說明就結束，不查詢、不寫檔。
    if any(a.startswith("-") for a in args):
        sys.exit(__doc__)
    if any_facet and out == OUT:
        sys.exit("--any-facet 要搭配 --out 另存，避免覆蓋風格詞的結果。")
    terms = args or DEFAULT_TERMS
    rows = []
    for term in terms:
        try:
            hits = match(term, any_facet)[:6] if any_facet else match(term)
        except Exception as e:
            rows.append({"query": term, "status": f"error:{type(e).__name__}"})
            print(f"{term}: 查詢失敗 {type(e).__name__}")
            continue
        if not hits:
            rows.append({"query": term, "status": "not_found"})
            print(f"{term}: 風格與時代層面查無此詞")
            continue
        for aat_id, pref, parent in hits:
            row = {"query": term, "status": "ok", "aat_id": aat_id, "en_preferred": pref,
                   "parent": (re.findall(r"(.+?\[\d+\])(?:, |$)", parent) + ["", ""])[1]}
            try:
                tw = chinese(aat_id)
            except Exception as e:
                tw = None
                row["zh_error"] = type(e).__name__
            if tw:
                row.update(tw)
            rows.append(row)
            print(f"{term}: {aat_id} {pref} → {row.get('zh_preferred', '（無中文偏好詞）')}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"共 {len(rows)} 列，寫入 {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
