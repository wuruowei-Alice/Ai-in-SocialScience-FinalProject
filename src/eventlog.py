"""把介面上發生的事（每一輪對話、使用者的回饋）記下來。

兩個去處：
1. 本機檔案 output/app_sessions/<日期>/<對話編號>.jsonl（不進 git）。在自己的電腦上跑時，這就是全部的紀錄。
2. 線上：容器的磁碟是暫時的，睡著或重新部署就清空，所以另外把同一筆送到環境變數 LOG_URL 指的位址。
   那個位址不是真的網站：Worker 會攔下容器對它發出的請求，寫進 Cloudflare 的 D1 資料庫
   （src/deploy/worker/index.ts 的 LogSink）。沒有設 LOG_URL 時只寫本機檔案。

紀錄裡有使用者輸入的文字，所以介面上要告知使用者；不記 IP，也不記任何帳號資訊，
每場對話只有一個隨機編號。送出失敗不會影響對話，只在標準輸出留一行（不含內容）。

要把線上的紀錄抓回來，用 src/export_logs.py。
"""

import json
import os
import threading
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "output" / "app_sessions"
LOG_URL = os.getenv("LOG_URL", "").strip()
TIMEOUT_SECONDS = 6
MAX_BYTES = 1_500_000  # D1 單一欄位上限是 2 MB，留一點餘裕


def now_taipei():
    return datetime.now(ZoneInfo("Asia/Taipei"))


def _post(body):
    try:
        req = urllib.request.Request(LOG_URL, data=body, method="POST",
                                     headers={"content-type": "application/json; charset=utf-8"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as res:
            ok = 200 <= res.status < 300
        if not ok:
            print(f"[eventlog] 送出紀錄失敗：HTTP {res.status}", flush=True)
        return ok
    except Exception as e:  # 不印內容，只印錯誤類型
        print(f"[eventlog] 送出紀錄失敗：{type(e).__name__}", flush=True)
        return False


def send(kind, session, payload, turn=None, wait=False):
    """記一筆。kind 例如 "turn"（一輪對話）、"feedback"（有幫助／沒幫助）、"feedback_comment"（補充的文字）。

    wait=True 時等線上那一筆送完才回來（測試用）；平常在背景送，不讓使用者等。
    回傳線上那一筆有沒有送成功；沒有設 LOG_URL 或在背景送時回傳 None。
    """
    now = now_taipei()
    row = {"kind": kind, "session": session, "turn": turn, "time_taipei": now.strftime("%Y-%m-%d %H:%M:%S"), **payload}
    try:
        folder = LOG_DIR / now.strftime("%Y%m%d")
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"{session}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[eventlog] 寫本機紀錄失敗：{type(e).__name__}", flush=True)

    if not LOG_URL:
        return None
    body = json.dumps({"kind": kind, "session": session, "turn": turn, "payload": row}, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_BYTES:
        print(f"[eventlog] 這一筆太大（{len(body)} bytes），沒有送出", flush=True)
        return False
    if wait:
        return _post(body)
    threading.Thread(target=_post, args=(body,), name="eventlog", daemon=True).start()
    return None
