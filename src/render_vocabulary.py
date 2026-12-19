"""檢查標籤清單，並把它轉成給人看的語彙表。

來源：knowledge/labels_<版本>.json（手寫，唯一的資料來源）
輸出：knowledge/vocabulary_<版本>.md（由本程式產生，不要手改）

檢查項目：id 不重複；每個 l2 指到存在的 l1；風格條目的 related 指到存在的版面、
主視覺、字體 id；字體條目用到的免費字型都在 fonts 表裡（有授權紀錄）。

用法：
    python3 src/render_vocabulary.py                 # 預設版本 v0
    python3 src/render_vocabulary.py --version v0 --check   # 只檢查，不寫檔
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_VERSION = "v0"


def load(version):
    return json.loads((ROOT / "knowledge" / f"labels_{version}.json").read_text(encoding="utf-8"))


def check(d):
    errs = []
    F = {f["id"]: f for f in d["facets"]}
    ids = {}
    for f in d["facets"]:
        l1 = [x["id"] for x in f["l1"]]
        l2 = [x["id"] for x in f["l2"]]
        for name, lst in (("l1", l1), ("l2", l2)):
            dup = {x for x in lst if lst.count(x) > 1}
            if dup:
                errs.append(f"{f['id']}.{name} 有重複 id：{sorted(dup)}")
        for x in f["l2"]:
            if x["l1"] not in l1:
                errs.append(f"{f['id']}.{x['id']} 的 l1「{x['l1']}」不存在")
        ids[f["id"]] = {"l1": set(l1), "l2": set(l2)}
    fonts = set(d["fonts"]) - {"_note"}
    for x in F["type_class"]["l2"]:
        for name in x.get("fonts_free", []) + x.get("fonts_cjk", []):
            if name not in fonts:
                errs.append(f"type_class.{x['id']} 的字型「{name}」沒有授權紀錄")
    for x in F["style"]["l2"]:
        rel = x.get("related", {})
        for i in rel.get("layout", []):
            if i not in ids["layout"]["l2"]:
                errs.append(f"style.{x['id']} related.layout「{i}」不存在")
        for i in rel.get("image_type", []):
            if i not in ids["image_type"]["l2"]:
                errs.append(f"style.{x['id']} related.image_type「{i}」不存在")
        for fid in ("rendering", "drawing", "print_process"):
            for i in rel.get(fid, []):
                if i not in ids.get(fid, {"l2": set()})["l2"]:
                    errs.append(f"style.{x['id']} related.{fid}「{i}」不存在")
        for i in rel.get("type", []):
            if i not in ids["type_class"]["l1"] | ids["type_class"]["l2"]:
                errs.append(f"style.{x['id']} related.type「{i}」不存在")
        if not x.get("traits") and not x.get("needs_review"):
            errs.append(f"style.{x['id']} 沒有特徵卻沒標 needs_review")
    return errs


def esc(s):
    return str(s).replace("|", "／")


def render(d):
    F = {f["id"]: f for f in d["facets"]}
    name = {fid: {x["id"]: x["zh"] for x in f["l1"] + f["l2"]} for fid, f in F.items()}
    type_l2 = {x["id"]: x for x in F["type_class"]["l2"]}
    out = []
    w = out.append
    w(f"# 語彙表 {d['version']}（草稿）")
    w("")
    w(f"由 `src/render_vocabulary.py` 從 `knowledge/labels_{d['version']}.json` 產生，**不要手改這個檔**；要改內容請改 JSON 再重新產生。")
    w("")
    w(f"- 日期：{d['date']}")
    w(f"- 狀態：{d['status']}")
    w("- 「待確認」欄打勾的條目，含有沒有文獻依據的描述，或特徵還沒有從原文取得。")
    w("- 第 3 級（可以試試）只從這份表來，不從圖片判斷。免費字型的授權已查；「和這個風格相近」是暫時的判斷。")
    w("")
    if d.get("checks"):
        w("## 做過的檢查")
        w("")
        for c in d["checks"]:
            w(f"- {c}")
        w("")
    w("## 規則")
    w("")
    for k, v in d["rules"].items():
        w(f"- **{k}**：{v}")
    w("")
    w("## 依據代號")
    w("")
    w("| 代號 | 來源 |")
    w("|---|---|")
    for k, v in d["sources"].items():
        w(f"| {k} | {esc(v)} |")
    w("")

    # 整體風格
    f = F["style"]
    l1 = {x["id"]: x for x in f["l1"]}
    w("## 1. 整體風格")
    w("")
    w("標註方式：模型從第 2 級選最多 2 個，並標信心與依據；要把館方的作者、年代一起給模型。")
    w("")
    w("| 第 1 級（白話） | 怎麼形容 | 底下的第 2 級 |")
    w("|---|---|---|")
    for x in f["l1"]:
        kids = "、".join(y["zh"] for y in f["l2"] if y["l1"] == x["id"])
        w(f"| {x['zh']} | {esc(x['plain'])} | {kids} |")
    w("")
    for x in f["l2"]:
        w(f"### {x['zh']}　{x['en']}")
        w("")
        w(f"- 第 1 級：{l1[x['l1']]['zh']}")
        w(f"- AAT 編號：{x['aat'] or '無'}")
        w(f"- 年代：{x['years'] or '未取得'}" + (f"（{x['years_source']}）" if x.get("years_source") else ""))
        if x.get("aliases"):
            w("- 別名：" + "；".join(x["aliases"]) + (f"（{x['aliases_source']}）" if x.get("aliases_source") else ""))
        if x["traits"]:
            w("- 設計特徵：" + "；".join(x["traits"]))
        else:
            w("- 設計特徵：**還沒有**")
        w(f"- 特徵依據：{x['traits_source']}")
        rel = x.get("related", {})
        if rel.get("layout"):
            w("- 常見版面：" + "、".join(name["layout"][i] for i in rel["layout"]))
        if rel.get("image_type"):
            w("- 常見主視覺：" + "、".join(name["image_type"][i] for i in rel["image_type"]))
        for fid, title in (("rendering", "常見畫風"), ("drawing", "常見描繪手法"), ("print_process", "常見印製方式")):
            if rel.get(fid):
                w(f"- {title}：" + "、".join(name[fid][i] for i in rel[fid]))
        ref = list(x.get("try", {}).get("fonts_ref", []))
        free, cjk = [], []
        for i in rel.get("type", []):
            t = type_l2.get(i)
            if t:
                free += [n for n in t.get("fonts_free", []) if n not in free]
                cjk += [n for n in t.get("fonts_cjk", []) if n not in cjk]
        parts = []
        if ref:
            parts.append("代表字型 " + "、".join(ref) + f"（{x['try'].get('fonts_ref_source', '')}）")
        if free:
            parts.append("免費字型 " + "、".join(free[:4]))
        if cjk:
            parts.append("中文 " + "、".join((d["fonts"][n].get("zh") or n) for n in cjk[:3]))
        w("- 可以試試（第 3 級）：" + ("；".join(parts) if parts else "還沒有"))
        s = x["search"]
        w("- 搜尋詞：" + "／".join(["、".join(s["zh"]), "、".join(s["en"]), "、".join(s["ja"])]))
        if x.get("note"):
            w(f"- 備註：{x['note']}")
        w(f"- 待確認：{'是' if x.get('needs_review') else '否'}")
        w("")

    def simple(fid, title, extra_cols=()):
        f = F[fid]
        w(f"## {title}")
        w("")
        a = f["annotate"]
        how = {"model": "模型看圖判斷", "compute": "由色票計算"}[a["by"]]
        w(f"標註方式：{how}；標到第 {a['level'][1]} 級" + (f"，最多 {a['max']} 個。" if a.get("max") else "。"))
        if f.get("guide"):
            w("")
            w(f["guide"])
        if f.get("source_note"):
            w("")
            w(f"依據：{f['source_note']}")
        w("")
        w("| 第 1 級（白話） | 怎麼形容 | 底下的第 2 級 |")
        w("|---|---|---|")
        for x in f["l1"]:
            kids = "、".join(y["zh"] for y in f["l2"] if y["l1"] == x["id"])
            desc = x.get("plain", "") + (f"（{x['definition']}）" if x.get("definition") else "")
            label = x["zh"] + (f" {x['en']}" if x.get("en") else "") + (f"［AAT {x['aat']}］" if x.get("aat") else "")
            w(f"| {label} | {esc(desc)} | {kids} |")
        w("")
        if f["l2"]:
            if any(y.get("definition") for y in f["l2"]):
                extra_cols = tuple(extra_cols) + (("定義", lambda x: x.get("definition", "") + (f"［AAT {x['aat']}］" if x.get("aat") else "")),)
            head = ["第 2 級", "英文", "第 1 級"] + [c[0] for c in extra_cols] + ["依據"]
            w("| " + " | ".join(head) + " |")
            w("|" + "---|" * len(head))
            for x in f["l2"]:
                row = [x["zh"], x["en"], name[fid][x["l1"]]]
                for _, fn in extra_cols:
                    row.append(fn(x))
                row.append(x.get("source", ""))
                w("| " + " | ".join(esc(c) for c in row) + " |")
            w("")

    special = {
        "type_class": (
            ("代表字型（風格參考）", lambda x: "、".join(x.get("fonts_ref", [])) or "—"),
            ("免費字型", lambda x: "、".join(x.get("fonts_free", [])) or "—"),
            ("中文", lambda x: "、".join((d["fonts"][n].get("zh") or n) for n in x.get("fonts_cjk", [])) or "—"),
        ),
        "mood": (
            ("位置（暖冷、軟硬）", lambda x: x.get("position", "")),
            ("原書用詞", lambda x: ", ".join(x.get("words", []))),
        ),
    }
    num = 1
    for f2 in d["facets"]:
        if f2["id"] == "style":
            continue
        num += 1
        simple(f2["id"], f"{num}. {f2['zh']}", special.get(f2["id"], ()))
    if d.get("extra_fields"):
        w("## 其他欄位")
        w("")
        for k, v in d["extra_fields"].items():
            w(f"- `{k}`：{v}（是／否）")
        w("")
    if d.get("flags"):
        w("## 註記（flags）")
        w("")
        for k, v in d["flags"].items():
            w(f"- `{k}`：{v}")
        w("")
    for key in sorted(k for k in d if k.startswith("changes_from_")):
        w(f"## 和上一版的差別（{key[len('changes_from_'):]} 之後）")
        w("")
        for c in d[key]:
            w(f"- {c}")
        w("")

    w("## 字型授權")
    w("")
    w(d["fonts"]["_note"])
    w("")
    w("| 字型 | 中文名 | 授權 | 中日文字集 |")
    w("|---|---|---|---|")
    for k, v in d["fonts"].items():
        if k == "_note":
            continue
        w(f"| {k} | {v.get('zh') or '—'} | {v['license']} | {v.get('cjk', '—')} |")
    w("")
    w("## 媒介提醒")
    w("")
    w(d["media_notes"]["_note"])
    w("")
    for k, v in d["media_notes"].items():
        if k == "_note":
            continue
        w(f"- **{v['zh']}**：" + "；".join(v["notes"]))
    w("")
    w("## 標註輸出格式")
    w("")
    w("```json")
    w(json.dumps(d["output_schema"], ensure_ascii=False, indent=2))
    w("```")
    w("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=DEFAULT_VERSION)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    d = load(a.version)
    errs = check(d)
    for e in errs:
        print("錯誤：", e)
    if errs:
        sys.exit(1)
    F = {f["id"]: f for f in d["facets"]}
    n_review = sum(1 for x in F["style"]["l2"] if x.get("needs_review"))
    print("檢查通過。各面向（第 1 級／第 2 級）：" + "、".join(f"{f['zh']} {len(f['l1'])}／{len(f['l2'])}" for f in d["facets"]))
    print(f"整體風格 {len(F['style']['l2'])} 條，其中待確認 {n_review} 條。")
    if not a.check:
        out = ROOT / "knowledge" / f"vocabulary_{a.version}.md"
        out.write_text(render(d), encoding="utf-8")
        print("已寫入", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
