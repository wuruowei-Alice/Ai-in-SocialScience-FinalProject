"""用模型替目錄裡所有可用的海報做標註（全量版；小批試標用 src/annotate_trial.py）。

輸入：data/processed/catalog.jsonl（已下載、不重複、沒有被排除、圖檔存在的項目）
      knowledge/labels_<版本>.json ＋ prompts/<提示版本>.md（預設是 docs/DECISIONS.md 第 28 筆定案的組合）
輸出：data/processed/annotations.jsonl（每張圖一行；id 和 catalog.jsonl 一致，可直接用 id 合併）
      data/processed/annotations_meta.json（版本、模型、張數、用量、估計費用、失敗清單）

annotations.jsonl 每行欄位：
  id, status（ok 或 error）, error, labels（模型回傳的各面向，值是清單裡的 id）,
  facets（各面向選到的中文名稱，給介面與檢索用，不必再讀 knowledge/；印製方式只有在依據是館方寫明或
  從圖片看出來時才放，依年代推測的不放）, print_process_basis（印製方式的依據，中文）,
  labels_l1 / labels_l2（檢索用的中文標籤；同樣不含依年代推測的印製方式，也不含「依據」這個面向）,
  caption（圖說，和 labels.caption 相同，另外拉出來方便使用）, notes（程式的檢查備註，例如印製方式早於可能的年代）,
  label_version, prompt_version, model, effort, usage, stop_reason, seconds, annotated_at

可以中斷再跑：已經成功的 id 會跳過，失敗的會重試。每完成一張就寫進檔案。
連續失敗太多（登入失效、額度用完、被限流）或估計費用超過 --max-cost 就停下來，不會一直重試。

呼叫模型、組提示、後處理都沿用 annotate_trial.py 的函式，兩支程式的結果格式相同。
為了讓整批結果出自同一個模型，沒有開啟拒答時自動換模型的功能；模型拒答會記成失敗。
認證同 annotate_trial.py：先讀 key.env（沒有也沒關係），再用 anthropic.Anthropic()。程式不會印出 key。

用法：
    .venv/bin/python src/annotate_catalog.py --dry-run            # 不呼叫 API，只列出要標幾張
    .venv/bin/python src/annotate_catalog.py --limit 5            # 先標 5 張看流程（會花 API 費用）
    .venv/bin/python src/annotate_catalog.py                      # 標完全部還沒標的（會花 API 費用）
    .venv/bin/python src/annotate_catalog.py --rebuild-derived    # 不呼叫 API：用已存的 labels 重算 facets、labels_l1/l2、notes
"""
import argparse
import concurrent.futures as cf
import hashlib
import re
import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import annotate_trial as T

ROOT = T.ROOT
OUT = ROOT / "data" / "processed" / "annotations.jsonl"
META = ROOT / "data" / "processed" / "annotations_meta.json"

DEFAULT_MODEL = "claude-sonnet-5-5"   # 2026-12-20 使用者決定全圖庫用 Sonnet 5.5
DEFAULT_EFFORT = T.DEFAULT_EFFORT
DEFAULT_WORKERS = 3
DEFAULT_MAX_COST = 25.0               # 美元；估計費用超過就停
MAX_CONSECUTIVE_ERRORS = 8
SDK_MAX_RETRIES = 5                   # 被限流或伺服器錯誤時，SDK 自己退避重試的次數


def now():
    return datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M:%S")


def pool():
    rows = [json.loads(l) for l in (ROOT / "data/processed/catalog.jsonl").open(encoding="utf-8")]
    return [r for r in rows if r.get("image_path") and not r.get("duplicate_of") and not r.get("excluded")
            and (ROOT / r["image_path"]).exists()]


def read_existing():
    """回傳 {id: 最後一筆紀錄}。同一個 id 重試過的話，後面的蓋掉前面的。"""
    done = {}
    if OUT.exists():
        for l in OUT.open(encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                done[r["id"]] = r
    return done


RELIABLE_PROCESS_BASIS = {"metadata", "image"}   # 印製方式只有這兩種依據才放進檢索標籤與介面
# 館方文字裡常見的技法字眼（英、荷、法、德、日、中）。模型說「館方資料寫明」時用它複查：
# 題名與館方說明（模型看到的前 400 字）裡找不到任何一個，就不採用。寧可漏掉，不要把模型的猜測當成館方的話。
TECHNIQUE_WORDS = re.compile(
    r"lithogra|litho\b|steendruk|chromolith|kleurenlitho|screen ?print|silk ?screen|serigra|sérigra|zeefdruk|siebdruk|"
    r"offset|woodcut|wood[- ]engraving|houtsnede|houtgravure|holzschnitt|letterpress|boekdruk|typogra|buchdruck|"
    r"halftone|photomechanical|fotomechan|etching|engraving|\bets\b|gravure|radierung|linocut|linol|stencil|pochoir|"
    r"inkjet|digital print|石版|木版|リトグラフ|シルクスクリーン|オフセット", re.I)


def metadata_mentions_technique(record):
    r = record or {}
    return bool(TECHNIQUE_WORDS.search(f"{r.get('title') or ''} {(r.get('description') or '')[:400]}"))


def derive(labels, out, record):
    """由模型回傳的 labels（id）算出給人看的欄位。回傳 dict：facets、print_process_basis、labels_l1、labels_l2、notes。

    印製方式依年代推測或沒有判斷時，不放進 facets 與檢索標籤（docs/DECISIONS.md 第 28 筆：印製方式只當「看起來像」）。
    """
    _, _, notes = T.post_process(labels, out, record)   # 只取它的檢查備註；標籤在下面自己組
    reliable = out.get("process_basis") in RELIABLE_PROCESS_BASIS
    unverified = out.get("process_basis") == "metadata" and not metadata_mentions_technique(record)
    if unverified:
        reliable = False
        notes.append("印製方式的依據標成「館方資料寫明」，但題名與館方說明裡找不到技法字眼，不採用")
    facets, l1, l2, basis_zh = {}, [], [], None
    for f in T.model_facets(labels):
        fid, level = f["id"], f["annotate"]["level"]
        by = {x["id"]: x for x in f[level]}
        parent = {x["id"]: x["zh"] for x in f["l1"]}
        picked = [by[i] for i in T.values_of(out, fid) if i in by]
        if fid == "process_basis":
            basis_zh = picked[0]["zh"] if picked else None
            if unverified:
                basis_zh += "（查不到技法字眼，不採用）"
            continue
        if fid == "print_process" and not reliable:
            facets[fid] = []
            continue
        facets[fid] = [x["zh"] for x in picked]
        for x in picked:
            if level == "l2":
                l2.append(x["zh"])
                l1.append(parent[x["l1"]])
            else:
                l1.append(x["zh"])
    dedup = lambda xs: list(dict.fromkeys(xs))
    return {"facets": facets, "print_process_basis": basis_zh, "labels_l1": dedup(l1), "labels_l2": dedup(l2), "notes": notes}


def rebuild_derived(labels_version):
    """不呼叫 API：照目前的規則重算每一筆的 facets、labels_l1/l2、notes，模型回傳的 labels 不動。"""
    labels = T.load_labels(labels_version)
    cat = {}
    for l in (ROOT / "data/processed/catalog.jsonl").open(encoding="utf-8"):
        r = json.loads(l)
        cat[r["id"]] = r
    done = read_existing()
    wrong = {r.get("label_version") for r in done.values() if r.get("status") == "ok"} - {f"labels_{labels_version}"}
    if wrong:
        sys.exit(f"檔案裡有別的清單版本的結果 {sorted(wrong)}，不能用 labels_{labels_version} 重算。")
    tmp = OUT.with_suffix(".jsonl.tmp")
    n = 0
    with tmp.open("w", encoding="utf-8") as fh:
        for i, rec in done.items():
            if rec.get("status") == "ok":
                rec.update(derive(labels, rec["labels"], cat.get(i)))
                n += 1
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp.replace(OUT)
    print(f"重算了 {n} 筆的 facets、labels_l1/l2、notes；模型回傳的 labels 沒有改。檔案共 {len(done)} 筆（同一個 id 只留最後一筆）。")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--labels-version", default=T.DEFAULT_LABEL_VERSION)
    ap.add_argument("--prompt-version", default=T.DEFAULT_PROMPT_VERSION)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default=DEFAULT_EFFORT, choices=["low", "medium", "high"])
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--limit", type=int, default=None, help="這次最多標幾張（測試用）")
    ap.add_argument("--max-cost", type=float, default=DEFAULT_MAX_COST, help="這次執行的估計費用上限（美元）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rebuild-derived", action="store_true", help="不呼叫 API，用已存的 labels 重算 facets 與檢索標籤")
    a = ap.parse_args()
    if a.rebuild_derived:
        rebuild_derived(a.labels_version)
        return

    labels = T.load_labels(a.labels_version)
    template = (ROOT / "prompts" / f"{a.prompt_version}.md").read_text(encoding="utf-8")
    system_text = template.replace("{LABELS}", T.labels_text(labels, "full"))
    schema = T.build_schema(labels)
    label_version = f"labels_{a.labels_version}"
    sha = hashlib.sha256(system_text.encode("utf-8")).hexdigest()

    items = pool()
    done = read_existing()
    mixed = {(r.get("label_version"), r.get("prompt_version"), r.get("model")) for r in done.values() if r.get("status") == "ok"}
    this = (label_version, a.prompt_version, a.model)
    if mixed and mixed != {this}:
        sys.exit(f"annotations.jsonl 裡已有別的版本或模型的結果 {sorted(mixed)}，和這次的 {this} 不同。"
                 "不要混在同一個檔裡：先把舊檔改名留存，再重跑。")
    ok_ids = {i for i, r in done.items() if r.get("status") == "ok"}
    todo = [r for r in items if r["id"] not in ok_ids]
    if a.limit is not None:
        todo = todo[:a.limit]
    print(f"目錄可用 {len(items)} 張；已標好 {len(ok_ids & {r['id'] for r in items})} 張；這次要標 {len(todo)} 張")
    print(f"清單 {label_version}、提示 {a.prompt_version}、模型 {a.model}、effort {a.effort}；系統提示 {len(system_text)} 字")
    if a.dry_run or not todo:
        print("dry-run：沒有呼叫 API。" if a.dry_run else "沒有要標的。")
        if not a.dry_run:
            write_meta(a, label_version, sha, items, {}, 0.0, "nothing_to_do")
        return

    import anthropic
    from dotenv import load_dotenv
    load_dotenv(ROOT / "key.env")
    client = anthropic.Anthropic(max_retries=SDK_MAX_RETRIES)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    state = {"cost": 0.0, "ok": 0, "err": 0, "streak": 0, "stop": None, "usage": {}}
    fh = OUT.open("a", encoding="utf-8")

    def handle(r):
        if state["stop"]:
            return
        res = T.call_model(client, a.model, a.effort, system_text, schema, r)
        rec = {"id": r["id"], "status": "error" if res.get("error") else "ok", "error": res.get("error")}
        if res.get("labels"):
            rec.update({"labels": res["labels"], "caption": res["labels"].get("caption")})
            rec.update(derive(labels, res["labels"], r))
        rec.update({"label_version": label_version, "prompt_version": a.prompt_version, "model": a.model,
                    "effort": a.effort, "usage": res.get("usage"), "stop_reason": res.get("stop_reason"),
                    "seconds": res.get("seconds"), "annotated_at": now()})
        with lock:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            for k, v in (res.get("usage") or {}).items():
                state["usage"][k] = state["usage"].get(k, 0) + v
            state["cost"] += T.cost_usd(a.model, res.get("usage") or {}) or 0.0
            if rec["status"] == "ok":
                state["ok"] += 1
                state["streak"] = 0
            else:
                state["err"] += 1
                state["streak"] += 1
                print(f"  失敗 {r['id']}：{rec['error']}", flush=True)
                if "Authentication" in (rec["error"] or "") or "PermissionDenied" in (rec["error"] or ""):
                    state["stop"] = "登入或權限失敗"
                elif state["streak"] >= MAX_CONSECUTIVE_ERRORS:
                    state["stop"] = f"連續 {MAX_CONSECUTIVE_ERRORS} 張失敗"
            if state["cost"] > a.max_cost and not state["stop"]:
                state["stop"] = f"估計費用超過上限 US$ {a.max_cost}"
            n = state["ok"] + state["err"]
            if n % 50 == 0 or n == len(todo):
                print(f"  {now()}  {n}/{len(todo)}  成功 {state['ok']}  失敗 {state['err']}  估計費用 US$ {state['cost']:.2f}", flush=True)

    try:
        handle(todo[0])   # 先單獨跑一張：確認登入與格式，並讓系統提示進快取
        if not state["stop"]:
            with cf.ThreadPoolExecutor(a.workers) as ex:
                list(ex.map(handle, todo[1:]))
    finally:
        fh.close()

    reason = state["stop"] or "completed"
    if state["stop"]:
        print("提早停止：", state["stop"])
    write_meta(a, label_version, sha, items, state["usage"], state["cost"], reason)
    print(f"這次：成功 {state['ok']}，失敗 {state['err']}，估計費用 US$ {state['cost']:.2f}")
    print("結果在", OUT.relative_to(ROOT), "；摘要在", META.relative_to(ROOT))


def write_meta(a, label_version, sha, items, usage, cost, reason):
    done = read_existing()
    ids = {r["id"] for r in items}
    ok = [i for i, r in done.items() if r.get("status") == "ok" and i in ids]
    failed = {i: r.get("error") for i, r in done.items() if r.get("status") != "ok" and i in ids}
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {"runs": []}
    meta.update({
        "label_version": label_version, "prompt_version": a.prompt_version, "model": a.model, "effort": a.effort,
        "system_prompt_sha256": sha,   # 完整提示含本機的詞表，不寫進檔案，只留雜湊
        "catalog_usable": len(items), "annotated_ok": len(ok), "failed": failed,
        "missing": sorted(ids - set(done)), "updated_at": now(),
    })
    meta["runs"].append({"finished_at": now(), "reason": reason, "usage": usage, "cost_usd_estimate": round(cost, 4)})
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
