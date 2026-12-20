"""用模型對一小批海報試標，檢查標籤清單好不好用。

流程：從統一目錄分年代抽樣 → 圖片縮到長邊 1024 → 連同館方資料送給模型 →
模型照 knowledge/labels_<版本>.json 的清單回傳結構化結果 → 存成 results.jsonl 與人工檢查用的 report.html。

認證：先讀 key.env（沒有也沒關係），再用 anthropic.Anthropic()。
它會自動找 ANTHROPIC_API_KEY，或 `ant auth login` 留下的登入資訊。程式不會印出 key。

可以一次比較多個模型：同一批圖、同一份提示，每個模型各存一份結果，最後產生並排比較的 report.html
與 summary.json（各模型的用量、估計費用、彼此的一致程度）。為了比較，沒有開啟拒答時自動換模型的功能；
模型拒答會記成失敗。

用法：
    .venv/bin/python src/annotate_trial.py --dry-run     # 不呼叫 API，只檢查流程並輸出提示與格式
    .venv/bin/python src/annotate_trial.py --estimate --models claude-haiku-5-5,claude-sonnet-5-5,claude-opus-5-5
                                                         # 只用免費的 token 計算端點估輸入量與費用
    .venv/bin/python src/annotate_trial.py               # 正式跑 30 張（會花 API 費用）
    .venv/bin/python src/annotate_trial.py --models claude-sonnet-5-5,claude-opus-5-5 --run-id <既有的資料夾名>
                                                         # 把其他模型加進同一次試標（已有結果的模型會跳過）
    .venv/bin/python src/annotate_trial.py --ids-file tests/annotate/sample30_20261219.txt --labels-version v3 --prompt-version annotate_v5
                                                         # 用固定的圖片清單，不重新抽樣；比較不同版本時用這個
"""
import argparse
import base64
import collections
import concurrent.futures as cf
import hashlib
import html
import io
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent

# 2026-12-20 使用者定案的組合（docs/DECISIONS.md 第 28 筆）。重現舊的試標要明確指定版本。
DEFAULT_LABEL_VERSION = "v3"
DEFAULT_PROMPT_VERSION = "annotate_v5"
# 離線標註用 Haiku：docs/service-design.md 第 2 節規則 5 的決定。
DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_EFFORT = "medium"
DEFAULT_N = 30
DEFAULT_SEED = 20261219
MAX_TOKENS = 8000
MAX_SIDE = 1024
WORKERS = 3
# 分年代抽樣用的區間；None 表示沒有年代。
BANDS = [(0, 1869), (1870, 1899), (1900, 1919), (1920, 1939), (1940, 1959),
         (1960, 1979), (1980, 1999), (2000, 2100), (None, None)]
# 美元／百萬 tokens，僅供估算。來源：claude-api skill 價格表（快取日期 2026-11-03）。
# 快取寫入、讀取以輸入價的 1.25 倍、0.1 倍估算。
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


FLAGS = ["not_poster", "photo_of_object", "low_legibility"]
REFERENCE_MODES = ("full", "none")   # full：清單附上取自文獻的年代、特徵、用詞；none：只有名稱


def flags_of(labels):
    """模型可以標的註記。清單有 flags 欄位（labels_v2 起）就用清單的，否則用預設值。"""
    return list(labels["flags"]) if labels.get("flags") else FLAGS


def load_labels(version):
    return json.loads((ROOT / "knowledge" / f"labels_{version}.json").read_text(encoding="utf-8"))


def facet_map(labels):
    return {f["id"]: f for f in labels["facets"]}


def model_facets(labels):
    """由模型看圖判斷的面向（色彩由色票計算，不在這裡）。"""
    return [f for f in labels["facets"] if f["annotate"]["by"] == "model"]


def arm_key(model, reference):
    return model if reference == "full" else f"{model}+noref"


def arm_name(key):
    m = key.replace("claude-", "")
    return m.replace("+noref", "（只給名稱）") if "+noref" in key else m


def labels_text(labels, reference="full"):
    """把標籤清單寫成給模型看的文字。

    reference="full"：每個詞附上取自文獻的年代、特徵、定義或代表用詞。
    reference="none"：只有 id、中英文名稱與所屬大類，用來比較「只調指令」和「加參考資料」的差別。
    字型、搜尋詞這些第 3 級內容兩種模式都不放。
    """
    full = reference == "full"
    out = []
    for f in model_facets(labels):
        level = f["annotate"]["level"]
        head = f"## {f['zh']}（{f['id']}，選 {level} 的 id"
        if labels.get("show_limits"):   # labels_v3 起：把上限寫在標題，舊版的提示不變
            mx = f["annotate"].get("max", 1)
            head += "，單選" if mx == 1 else f"，最多 {mx} 個"
        out.append(head + "）")
        if full and f.get("guide"):
            out.append(f["guide"])
        l1 = {x["id"]: x for x in f["l1"]}
        for x in f[level]:
            if level == "l1":
                line = f"- {x['id']}：{x['zh']}"
                if x.get("en"):
                    line += f"（{x['en']}）"
                if x.get("plain"):
                    line += f"：{x['plain']}"
                if full and x.get("definition"):
                    line += f"。{x['definition']}"
            else:
                line = f"- {x['id']}：{x['zh']}（{x['en']}），大類「{l1[x['l1']]['zh']}」"
                if full:
                    if x.get("years"):
                        line += f"，年代 {x['years']}"
                    if x.get("traits"):
                        line += "，特徵：" + "；".join(x["traits"])
                    if x.get("definition"):
                        line += f"。{x['definition']}"
                    if x.get("words"):
                        line += "，例如 " + "、".join(x["words"])
            out.append(line)
        if f["annotate"].get("allow_unsure"):
            out.append("- unsure：沒有把握")
        out.append("")
    return "\n".join(out).rstrip()


def build_schema(labels):
    """structured outputs 用的 JSON schema。不支援 maxItems，數量上限在程式裡另外檢查。"""
    arr = lambda enum: {"type": "array", "items": {"type": "string", "enum": enum}}
    props = {}
    for f in model_facets(labels):
        an = f["annotate"]
        ids = [x["id"] for x in f[an["level"]]] + (["unsure"] if an.get("allow_unsure") else [])
        if f["id"] == "style":
            props["style"] = {
                "type": "object",
                "properties": {
                    "l2": arr(ids),
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "basis": arr(["creator", "year", "image"]),
                },
                "required": ["l2", "confidence", "basis"],
                "additionalProperties": False,
            }
        elif an.get("max", 1) == 1:
            props[f["id"]] = {"type": "string", "enum": ids}
        else:
            props[f["id"]] = arr(ids)
    for name in labels.get("extra_fields", {}):
        props[name] = {"type": "boolean"}
    props["flags"] = arr(flags_of(labels))
    props["caption"] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def values_of(lab, fid):
    """把某個面向的標註統一成 list。"""
    v = lab.get(fid)
    if v is None:
        return []
    if fid == "style":
        return list(v["l2"])
    return list(v) if isinstance(v, list) else [v]


def sample(n, seed):
    rows = [json.loads(l) for l in (ROOT / "data/processed/catalog.jsonl").open(encoding="utf-8")]
    pool = [r for r in rows if r.get("image_path") and not r.get("duplicate_of") and not r.get("excluded") and (ROOT / r["image_path"]).exists()]
    rnd = random.Random(seed)
    groups = []
    for a, b in BANDS:
        g = [r for r in pool if (r.get("year") is None if a is None else (r.get("year") is not None and a <= r["year"] <= b))]
        rnd.shuffle(g)
        groups.append(g)
    picked, i = [], 0
    while len(picked) < n and any(groups):
        g = groups[i % len(groups)]
        if g:
            picked.append(g.pop())
        i += 1
    return picked, len(pool)


def load_ids(path):
    """讀固定的圖片清單：一行一個目錄 ID，# 之後是註解，空行略過。"""
    ids = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip()
        if s and s not in ids:
            ids.append(s)
    return ids


def pick_ids(ids):
    """照清單的順序從目錄取出紀錄。取不到的不補別張，回傳略過的 ID 與原因。

    用固定清單是為了讓不同版本比的是同一批圖：分層抽樣在目錄有增減（例如排除非海報）之後，
    同一個亂數種子也會抽到不同的圖。
    """
    rows = {}
    for l in (ROOT / "data/processed/catalog.jsonl").open(encoding="utf-8"):
        r = json.loads(l)
        rows[r["id"]] = r
    picked, skipped = [], []
    for i in ids:
        r = rows.get(i)
        if r is None:
            skipped.append({"id": i, "reason": "不在目錄裡"})
        elif r.get("excluded"):
            skipped.append({"id": i, "reason": f"目錄已排除（{r['excluded']}）"})
        elif r.get("duplicate_of"):
            skipped.append({"id": i, "reason": f"重複（同 {r['duplicate_of']}）"})
        elif not r.get("image_path") or not (ROOT / r["image_path"]).exists():
            skipped.append({"id": i, "reason": "沒有圖檔"})
        else:
            picked.append(r)
    return picked, skipped


def encode_image(path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii"), im.size


def metadata_text(r):
    desc = (r.get("description") or "").strip().replace("\n", " ")
    lines = [
        f"標題：{r.get('title') or '（無）'}",
        f"作者：{r.get('creator') or '（無）'}",
        f"年代：{r.get('date_text') or r.get('year') or '（無）'}",
        f"典藏來源：{r.get('source')}",
    ]
    if desc:
        lines.append(f"館方說明：{desc[:400]}")
    return "以下是典藏館提供的資料，只供參考：\n" + "\n".join(lines)


def post_process(labels, out, record=None):
    """檢查數量上限與年代，並補上中文的第 1、2 級標籤。

    標籤帶有 earliest_year（labels_v2 起的印製方式）時，和目錄的年代比對；
    年代較早就在 notes 記一筆，不改標註。面向標了 index: false 的不放進檢索用的中文標籤。
    """
    year = (record or {}).get("year")
    notes, l1, l2 = [], [], []
    for f in model_facets(labels):
        an = f["annotate"]
        fid, level, mx = f["id"], an["level"], an.get("max", 1)
        lst = out["style"]["l2"] if fid == "style" else out.get(fid)
        if isinstance(lst, list) and len(lst) > mx:
            notes.append(f"{fid} 選了 {len(lst)} 個，超過上限 {mx}，只留前 {mx} 個")
            del lst[mx:]
        by = {x["id"]: x for x in f[level]}
        parent = {x["id"]: x["zh"] for x in f["l1"]}
        for i in values_of(out, fid):
            x = by.get(i)
            if not x:
                continue
            if x.get("earliest_year") and isinstance(year, int) and year < x["earliest_year"]:
                notes.append(f"{fid} 標了「{x['zh']}」，但目錄年代 {year} 早於它最早可能的年代 {x['earliest_year']}，請人工確認")
            if f.get("index") is False:
                continue
            if level == "l2":
                l2.append(x["zh"])
                l1.append(parent[x["l1"]])
            else:
                l1.append(x["zh"])
    dedup = lambda xs: list(dict.fromkeys(xs))
    return dedup(l1), dedup(l2), notes


def call_model(client, model, effort, system_text, schema, r):
    import anthropic
    rec = {"id": r["id"], "error": None}
    t0 = time.monotonic()
    try:
        data, size = encode_image(ROOT / r["image_path"])
        resp = client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
                {"type": "text", "text": metadata_text(r)},
            ]}],
        )
        u = resp.usage
        rec["usage"] = {
            "input": u.input_tokens, "output": u.output_tokens,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
        }
        rec["stop_reason"] = resp.stop_reason
        rec["image_size_sent"] = list(size)
        if resp.stop_reason == "refusal":
            rec["error"] = "模型拒絕回答"
        elif resp.stop_reason == "max_tokens":
            rec["error"] = "輸出被 max_tokens 截斷"
        else:
            text = next(b.text for b in resp.content if b.type == "text")
            rec["labels"] = json.loads(text)
    except anthropic.AuthenticationError:
        rec["error"] = "AuthenticationError（沒有可用的登入或 key）"
    except anthropic.PermissionDeniedError:
        rec["error"] = "PermissionDeniedError"
    except anthropic.NotFoundError:
        rec["error"] = "NotFoundError（模型名稱或端點不存在）"
    except anthropic.RateLimitError:
        rec["error"] = "RateLimitError"
    except anthropic.BadRequestError as e:
        rec["error"] = f"BadRequestError：{e.message[:300]}"
    except anthropic.APIStatusError as e:
        rec["error"] = f"APIStatusError {e.status_code}"
    except anthropic.APIConnectionError:
        rec["error"] = "APIConnectionError（連不上 API）"
    except Exception as e:  # 圖片讀不到、JSON 解析失敗等
        rec["error"] = f"{type(e).__name__}"
    rec["seconds"] = round(time.monotonic() - t0, 1)
    return rec


def request_parts(system_text, r):
    data, _ = encode_image(ROOT / r["image_path"])
    return [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
        {"type": "text", "text": metadata_text(r)},
    ]}]


def cost_usd(model, u):
    if model not in PRICES:
        return None
    pi, po = PRICES[model]
    return (u.get("input", 0) * pi + u.get("cache_write", 0) * pi * 1.25
            + u.get("cache_read", 0) * pi * 0.1 + u.get("output", 0) * po) / 1e6


def estimate(client, models, system_text, picked, n):
    """用免費的 count_tokens 端點量輸入 token；輸出量只能用假設的範圍。"""
    probe = picked[:3]
    print("輸入量由 count_tokens 實測（取前 3 張平均）；每張的輸出量用 800 與 3,000 tokens 兩個假設算下限與上限。")
    total_lo = total_hi = 0.0
    for m in models:
        sys_tok = client.messages.count_tokens(model=m, system=system_text,
                                               messages=[{"role": "user", "content": "x"}]).input_tokens
        per = [client.messages.count_tokens(model=m, system=system_text,
                                            messages=request_parts(system_text, r)).input_tokens for r in probe]
        img_tok = sum(per) / len(per) - sys_tok
        if m not in PRICES:
            print(f"  {m}: 系統提示約 {sys_tok}，每張另加約 {img_tok:.0f}；沒有價目，無法估費用")
            continue
        lo = cost_usd(m, {"cache_write": sys_tok, "cache_read": sys_tok * (n - 1), "input": img_tok * n, "output": 800 * n})
        hi = cost_usd(m, {"input": (sys_tok + img_tok) * n, "output": 3000 * n})  # 上限假設快取完全沒中
        total_lo += lo
        total_hi += hi
        print(f"  {m}: 系統提示約 {sys_tok} tokens，每張圖加資料約 {img_tok:.0f} tokens；{n} 張估計 US$ {lo:.3f}–{hi:.3f}")
    print(f"  合計估計 US$ {total_lo:.2f}–{total_hi:.2f}")


def jaccard(a, b):
    a, b = set(a), set(b)
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def summarize(labels, arms, picked, res_by_arm):
    """各組的用量、費用、信心分布，以及兩兩之間的一致程度。"""
    facets = model_facets(labels)
    out = {"arms": {}, "pairs": {}}
    for k in arms:
        rs = res_by_arm[k]
        ok = [r for r in rs if r.get("labels")]
        tot = collections.Counter()
        for r in rs:
            tot.update(r.get("usage", {}))
        c = cost_usd(k.split("+")[0], tot)
        out["arms"][k] = {
            "ok": len(ok), "failed": len(rs) - len(ok), "usage": dict(tot),
            "cost_usd_estimate": None if c is None else round(c, 4),
            "seconds_median": sorted(r.get("seconds", 0) for r in rs)[len(rs) // 2] if rs else None,
            "style_confidence": dict(collections.Counter(r["labels"]["style"]["confidence"] for r in ok)),
            "style_unsure": sum(1 for r in ok if "unsure" in r["labels"]["style"]["l2"]),
            "style_no_distinct": sum(1 for r in ok if "no_distinct_style" in r["labels"]["style"]["l2"]),
            "flags": dict(collections.Counter(x for r in ok for x in r["labels"]["flags"])),
        }
    for i, a in enumerate(arms):
        for b in arms[i + 1:]:
            ra = {r["id"]: r["labels"] for r in res_by_arm[a] if r.get("labels")}
            rb = {r["id"]: r["labels"] for r in res_by_arm[b] if r.get("labels")}
            ids = [r["id"] for r in picked if r["id"] in ra and r["id"] in rb]
            if not ids:
                continue
            n = len(ids)
            pair = {"n": n,
                    "style_same_first": sum(1 for k in ids if ra[k]["style"]["l2"][:1] == rb[k]["style"]["l2"][:1]) / n}
            for f in facets:
                pair[f["id"]] = sum(jaccard(values_of(ra[k], f["id"]), values_of(rb[k], f["id"])) for k in ids) / n
            for name in labels.get("extra_fields", {}):
                pair[name] = sum(1 for k in ids if ra[k].get(name) == rb[k].get(name)) / n
            out["pairs"][f"{a} vs {b}"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in pair.items()}
    return out


def write_report(path, labels, picked, arms, res_by_arm, meta, summary):
    facets = model_facets(labels)
    zh = {f["id"]: {x["id"]: x["zh"] for x in f["l1"] + f["l2"]} for f in facets}
    for f in facets:
        zh[f["id"]]["unsure"] = "不確定"
    extra = labels.get("extra_fields", {})
    e = html.escape
    J = lambda fid, ids: e("、".join(zh[fid].get(x, x) for x in ids) or "—")

    def cell(res):
        lab = (res or {}).get("labels")
        if not lab:
            return f"<p class='err'>{e((res or {}).get('error') or '（沒有呼叫模型）')}</p>"
        s = lab["style"]
        parts = [f"<p><b>風格</b> {J('style', s['l2'])}<br><span class='md'>信心 {e(s['confidence'])}｜依據 {e('、'.join(s['basis']))}</span></p>"]
        for f in facets:
            if f["id"] != "style":
                parts.append(f"<p><b>{e(f['zh'])}</b> {J(f['id'], values_of(lab, f['id']))}</p>")
        for name, title in extra.items():
            parts.append(f"<p><b>{e(title)}</b> {'是' if lab.get(name) else '否'}</p>")
        parts.append(f"<p><b>註記</b> {e('、'.join(lab['flags']) or '無')}</p>")
        parts.append(f"<p class='cap'>{e(lab['caption'])}</p>")
        parts += [f"<p class='md'>{e(n)}</p>" for n in res.get("notes", [])]
        return "".join(parts)

    by = {k: {r["id"]: r for r in res_by_arm.get(k, [])} for k in arms}
    rows = []
    for i, r in enumerate(picked, 1):
        img = os.path.relpath(ROOT / r["image_path"], path.parent)
        cols = "".join(
            f"<div class='col'><h4>{e(arm_name(k))}</h4>{cell(by[k].get(r['id']))}"
            f"<p class='rv'><select data-id='{e(r['id'])}' data-model='{e(k)}'><option value=''>—</option><option>對</option><option>部分對</option><option>錯</option></select></p></div>"
            for k in arms)
        rows.append(
            f"<section><div class='im'><img loading='lazy' src='{e(img)}' alt=''>"
            f"<h3>{i}. {e((r.get('title') or '（無標題）')[:80])}</h3>"
            f"<p class='md'>{e(r['id'])}<br>{e(str(r.get('date_text') or r.get('year') or '年代不詳'))}<br>{e((r.get('creator') or '作者不詳')[:60])}<br>{e(r['source'])}</p>"
            f"<p><input data-note='{e(r['id'])}' placeholder='備註（可不填）' size='24'></p></div>{cols}</section>")

    stat_rows = ""
    for k in arms:
        s = (summary or {}).get("arms", {}).get(k)
        if s:
            stat_rows += (f"<tr><td>{e(arm_name(k))}</td><td>{s['ok']}／{s['ok'] + s['failed']}</td><td>{s['cost_usd_estimate']}</td>"
                          f"<td>{s['seconds_median']}</td><td>{e(json.dumps(s['style_confidence'], ensure_ascii=False))}</td>"
                          f"<td>{s['style_unsure']}</td><td>{s['style_no_distinct']}</td><td>{e(json.dumps(s['flags'], ensure_ascii=False))}</td></tr>")
    pair_head = "".join(f"<th>{e(f['zh'])}</th>" for f in facets) + "".join(f"<th>{e(v)}</th>" for v in extra.values())
    pair_rows = ""
    for k, v in (summary or {}).get("pairs", {}).items():
        a, b = k.split(" vs ")
        pair_rows += (f"<tr><td>{e(arm_name(a))} ／ {e(arm_name(b))}</td><td>{v['n']}</td><td>{v['style_same_first']:.0%}</td>"
                      + "".join(f"<td>{v[f['id']]:.2f}</td>" for f in facets)
                      + "".join(f"<td>{v[name]:.0%}</td>" for name in extra) + "</tr>")
    doc = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>試標比較 {e(meta['run'])}</title>
<style>body{{font-family:"Noto Serif TC",serif;background:#f2efe8;color:#1f2a44;margin:24px auto;max-width:1400px;padding:0 16px;line-height:1.55;font-size:14px}}
section{{display:flex;gap:14px;border-top:1px dotted #1f2a44;padding:14px 0}}.im{{flex:0 0 230px}}.col{{flex:1;min-width:0}}img{{max-width:230px;max-height:320px;border:1px solid #c7c8c5}}
h3{{margin:6px 0 2px;font-size:14px}}h4{{margin:0 0 4px;font-family:"Courier Prime",monospace}}p{{margin:3px 0}}.md{{font-family:"Courier Prime",monospace;font-size:12px;color:#555}}
.cap{{background:#c7c8c5;padding:5px 8px}}.err{{color:#a11}}table{{border-collapse:collapse;margin:8px 0}}td,th{{border:1px solid #1f2a44;padding:3px 8px;text-align:left}}
textarea{{width:100%;height:120px;font-family:monospace}}</style>
<h1>試標比較</h1>
<p class="md">{e(json.dumps(meta, ensure_ascii=False))}</p>
<h2>各組</h2>
<table><tr><th>組別</th><th>成功</th><th>估計費用 US$</th><th>每張秒數（中位數）</th><th>風格信心</th><th>風格標不確定</th><th>標沒有明顯流派</th><th>註記</th></tr>{stat_rows}</table>
<h2>各組之間的一致程度</h2>
<p>一致不等於正確：兩組可能一起錯。正確與否要靠下面逐張的人工判斷。</p>
<table><tr><th>配對</th><th>張數</th><th>第一個風格相同</th>{pair_head}</tr>{pair_rows}</table>
<p class="md">各面向的數字是兩組標籤的交集除以聯集，1 表示完全相同；單選的面向就是相同的比例。</p>
<h2>逐張檢查</h2>
<p>每一組各選「對／部分對／錯」，填完按最下面的按鈕下載 review.csv。</p>
{''.join(rows)}
<p><button onclick="exp(true)">下載 review.csv</button> <button onclick="exp(false)">只顯示在下面</button>
<span class="md">選擇會自動存在這個瀏覽器裡，重新整理不會消失；下載的檔案請放進這個資料夾。</span></p><textarea id="box" readonly></textarea>
<script>const KEY='review:{e(meta['run'])}';
const sels=()=>[...document.querySelectorAll('select[data-id]')],notes=()=>[...document.querySelectorAll('input[data-note]')];
function save(){{const d={{s:{{}},n:{{}}}};sels().forEach(s=>{{if(s.value)d.s[s.dataset.id+'|'+s.dataset.model]=s.value;}});
notes().forEach(n=>{{if(n.value)d.n[n.dataset.note]=n.value;}});try{{localStorage.setItem(KEY,JSON.stringify(d));}}catch(err){{}}}}
function load(){{let d;try{{d=JSON.parse(localStorage.getItem(KEY)||'null');}}catch(err){{}}if(!d)return;
sels().forEach(s=>{{const v=d.s[s.dataset.id+'|'+s.dataset.model];if(v)s.value=v;}});notes().forEach(n=>{{const v=d.n[n.dataset.note];if(v)n.value=v;}});}}
function exp(dl){{const q=s=>'"'+s.replace(/"/g,'""')+'"';let out='id,model,verdict,note\\n';
sels().forEach(s=>{{const n=document.querySelector('input[data-note="'+s.dataset.id+'"]');
if(s.value)out+=q(s.dataset.id)+','+q(s.dataset.model)+','+q(s.value)+','+q(n.value)+'\\n';}});document.getElementById('box').value=out;
if(dl){{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\\ufeff'+out],{{type:'text/csv'}}));a.download='review_{e(meta['label_version'])}_{e(meta['run'])}.csv';a.click();}}}}
document.addEventListener('change',save);document.addEventListener('input',save);load();</script></html>"""
    path.write_text(doc, encoding="utf-8")


def run_arm(client, model, reference, effort, system_text, schema, picked, labels, meta_common):
    """先單獨跑第一張（確認登入、格式，並讓系統提示進快取），再平行跑其餘的。"""
    first = call_model(client, model, effort, system_text, schema, picked[0])
    if first["error"] and "labels" not in first:
        return None, first["error"]
    results = [first]
    with cf.ThreadPoolExecutor(WORKERS) as ex:
        results += list(ex.map(lambda r: call_model(client, model, effort, system_text, schema, r), picked[1:]))
    by_id = {r["id"]: r for r in picked}
    for res in results:
        if res.get("labels"):
            res["labels_l1"], res["labels_l2"], res["notes"] = post_process(labels, res["labels"], by_id.get(res["id"]))
        res.update({**meta_common, "model": model, "effort": effort, "reference": reference})
    return results, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels-version", default=DEFAULT_LABEL_VERSION)
    ap.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION)
    ap.add_argument("--models", default=DEFAULT_MODEL, help="用逗號分隔，依序執行")
    ap.add_argument("--reference", default="full", choices=["full", "none", "both"],
                    help="full：清單附上取自文獻的說明；none：只給名稱；both：兩種都跑來比較")
    ap.add_argument("--effort", default=DEFAULT_EFFORT, choices=["low", "medium", "high"])
    ap.add_argument("--n", type=int, default=DEFAULT_N)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--ids-file", default=None,
                    help="固定的圖片清單（一行一個目錄 ID）。給了就不抽樣，--n 與 --seed 不使用；比較不同版本時用這個")
    ap.add_argument("--run-id", default=None, help="沿用既有的輸出資料夾，把組別加進同一次試標")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--estimate", action="store_true", help="只估輸入 token 與費用，不產生標註")
    a = ap.parse_args()
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    refs = list(REFERENCE_MODES) if a.reference == "both" else [a.reference]

    labels = load_labels(a.labels_version)
    template = (ROOT / "prompts" / f"{a.prompt_version}.md").read_text(encoding="utf-8")
    system = {r: template.replace("{LABELS}", labels_text(labels, r)) for r in refs}
    schema = build_schema(labels)
    ids_file, skipped = None, []
    if a.ids_file:
        p = Path(a.ids_file)
        p = p if p.is_absolute() else ROOT / p
        ids = load_ids(p)
        picked, skipped = pick_ids(ids)
        pool_n = None
        ids_file = str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name
        print(f"固定清單 {ids_file}：列了 {len(ids)} 張，可用 {len(picked)} 張，略過 {len(skipped)} 張")
        for s in skipped:
            print(f"  略過 {s['id']}：{s['reason']}")
        if not picked:
            sys.exit("清單裡沒有可用的圖。")
        print("系統提示字數 " + "、".join(f"{r} {len(system[r])}" for r in refs))
    else:
        picked, pool_n = sample(a.n, a.seed)
        print(f"抽樣 {len(picked)} 張（可用圖片 {pool_n} 張）；系統提示字數 " + "、".join(f"{r} {len(system[r])}" for r in refs))

    client = None
    if not a.dry_run:
        import anthropic
        from dotenv import load_dotenv
        load_dotenv(ROOT / "key.env")
        client = anthropic.Anthropic()
    if a.estimate:
        for r in refs:
            print(f"[reference={r}]")
            estimate(client, models, system[r], picked, len(picked))
        return

    base = ROOT / "output" / f"labels_{a.labels_version}_trial"
    run = a.run_id or (datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d-%H%M%S") + ("-dryrun" if a.dry_run else ""))
    out_dir = base / run
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {
        "run": run, "label_version": f"labels_{a.labels_version}", "prompt_version": a.prompt_version,
        "effort": a.effort, "n": len(picked), "seed": None if ids_file else a.seed, "pool": pool_n,
        "ids_file": ids_file, "ids_skipped": skipped, "dry_run": a.dry_run, "models": []}
    if a.run_id and (meta["seed"], meta["n"], meta["prompt_version"], meta["label_version"], meta.get("ids_file")) != (
            None if ids_file else a.seed, len(picked), a.prompt_version, f"labels_{a.labels_version}", ids_file):
        sys.exit("這個資料夾的抽樣或版本設定和這次不同，不能混在一起比較。")
    # 完整的系統提示含有 knowledge/ 的詞表（只留本機，DECISIONS 第 19 筆），所以不寫進 output/，只留雜湊值。
    with (out_dir / "system_prompt.sha256.txt").open("a", encoding="utf-8") as fh:
        for r in refs:
            fh.write(f"reference={r} sha256 {hashlib.sha256(system[r].encode('utf-8')).hexdigest()} 字數 {len(system[r])}"
                     f" 組成：prompts/{a.prompt_version}.md ＋ knowledge/labels_{a.labels_version}.json\n")
    (out_dir / "schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    meta_common = {"label_version": meta["label_version"], "prompt_version": a.prompt_version}

    if a.dry_run:
        for r in picked[:3]:
            data, size = encode_image(ROOT / r["image_path"])
            print(f"  {r['id']}  送出尺寸 {size}  base64 {len(data) // 1024} KB")
        print("dry-run：沒有呼叫 API。")
    else:
        stop = False
        for m in models:
            for ref in refs:
                key = arm_key(m, ref)
                f = out_dir / f"results_{key}.jsonl"
                if f.exists():
                    print(f"{key}：已有結果，跳過")
                else:
                    print(f"{key}：開始")
                    results, err = run_arm(client, m, ref, a.effort, system[ref], schema, picked, labels, meta_common)
                    if err:
                        print(f"{key}：第一張就失敗，這一組停止：{err}")
                        meta.setdefault("aborted", {})[key] = err
                        if "Authentication" in err:
                            print("  還沒設定登入的話：在終端機執行 ant auth login，或把 key 填進 key.env 的 ANTHROPIC_API_KEY。")
                            stop = True
                            break
                        continue
                    with f.open("w", encoding="utf-8") as fh:
                        for res in results:
                            fh.write(json.dumps(res, ensure_ascii=False) + "\n")
                    for res in results:
                        if res["error"]:
                            print("  失敗：", res["id"], res["error"])
                if f.exists() and key not in meta["models"]:
                    meta["models"].append(key)
            if stop:
                break

    arms = meta["models"]
    res_by_arm = {k: [json.loads(l) for l in (out_dir / f"results_{k}.jsonl").open(encoding="utf-8")] for k in arms}
    summary = summarize(labels, arms, picked, res_by_arm) if res_by_arm else {}
    for k, s in summary.get("arms", {}).items():
        print(f"{k}：成功 {s['ok']}，失敗 {s['failed']}；tokens {s['usage']}；估計費用 US$ {s['cost_usd_estimate']}；每張中位數 {s['seconds_median']} 秒")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(out_dir / "report.html", labels, picked, arms or [arm_key(m, r) for m in models for r in refs], res_by_arm, meta, summary)
    print("輸出在", out_dir.relative_to(ROOT))


if __name__ == "__main__":
    main()
