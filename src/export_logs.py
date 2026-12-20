"""把線上的對話紀錄與回饋從 Cloudflare 的 D1 資料庫抓回本機，並印出概況。

線上的容器磁碟是暫時的，所以每一輪對話與每一次回饋都另外寫進 D1（src/eventlog.py → Worker 的 LogSink）。
這支程式用 wrangler 讀那個資料庫；要先在終端機登入過 Cloudflare（wrangler login）。
資料庫只有這個 Cloudflare 帳號讀得到，沒有對外的匯出網址。

輸出：output/app_sessions/remote/events_<時間>.jsonl（含使用者輸入的文字，不進 git）。
每次都另存一個新檔，不覆蓋舊的；內容是資料庫裡到當下為止的全部紀錄。

用法：
    .venv/bin/python src/export_logs.py            # 抓線上的資料庫
    .venv/bin/python src/export_logs.py --local    # 抓 wrangler dev 的本機測試資料庫
"""

import argparse
import collections
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEPLOY_DIR = ROOT / "src" / "deploy"  # wrangler 要在有 wrangler.jsonc 的資料夾執行
DATABASE = "poster-ref-logs"
OUT_DIR = ROOT / "output" / "app_sessions" / "remote"
PAGE = 500  # 一次查幾筆，避免單次結果太大


def query(sql, local):
    cmd = ["npx", "wrangler", "d1", "execute", DATABASE, "--local" if local else "--remote", "--json", "--command", sql]
    message = ""
    for attempt in range(3):  # 網路不穩時偶爾會失敗，多試兩次
        out = subprocess.run(cmd, cwd=DEPLOY_DIR, capture_output=True, text=True)
        text = out.stdout
        start = text.find("[")
        if out.returncode == 0 and start >= 0:
            try:
                return json.loads(text[start:])[0].get("results", [])
            except Exception as e:
                message = f"回傳的內容不是預期的格式（{type(e).__name__}）"
        else:
            message = (out.stderr or text).strip().replace("\n", " ")[-300:]
        time.sleep(2)
    sys.exit(f"查詢失敗（試了 3 次）：{message}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--local", action="store_true", help="讀 wrangler dev 的本機測試資料庫，而不是線上的")
    args = ap.parse_args()

    tables = query("SELECT name FROM sqlite_master WHERE type='table' AND name='events'", args.local)
    if not tables:
        print("資料庫裡還沒有 events 這張表：線上還沒有任何紀錄寫進來。")
        return

    rows, last = [], 0
    while True:
        page = query(f"SELECT id, received_at, kind, session, turn, payload FROM events WHERE id > {int(last)} ORDER BY id LIMIT {PAGE}", args.local)
        if not page:
            break
        rows += page
        last = page[-1]["id"]
        if len(page) < PAGE:
            break

    for r in rows:
        try:
            r["payload"] = json.loads(r["payload"])
        except Exception:
            pass

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d-%H%M%S")
    path = OUT_DIR / f"events_{'local_' if args.local else ''}{stamp}.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    kinds = collections.Counter(r["kind"] for r in rows)
    sessions = {r["session"] for r in rows if r["kind"] == "turn"}
    ratings = collections.Counter((r["payload"] or {}).get("rating") for r in rows if r["kind"] == "feedback")
    errors = sum(1 for r in rows if r["kind"] == "turn" and (r["payload"] or {}).get("error"))
    print(f"共 {len(rows)} 筆，存到 {path.relative_to(ROOT)}")
    print(f"  對話 {len(sessions)} 場、{kinds.get('turn', 0)} 輪（其中出錯 {errors} 輪）")
    print(f"  回饋 {kinds.get('feedback', 0)} 次：{dict(ratings)}；補充文字 {kinds.get('feedback_comment', 0)} 則")
    if rows:
        print(f"  最早 {rows[0]['received_at']}，最晚 {rows[-1]['received_at']}（UTC）")


if __name__ == "__main__":
    main()
