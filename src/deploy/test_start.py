"""本機測試「容器還沒醒」時的流程：登入後第一次開頁面應該先看到等待頁，容器好了自動換成介面。

用法（先在另一個終端機啟動 wrangler dev，而且容器還沒被叫醒過）：
    python3 src/deploy/test_start.py --base http://127.0.0.1:8788

cookie 用同資料夾 .dev.vars 裡的簽章金鑰自己簽（做法和 test_gate.py 相同），不會印出任何密碼或金鑰。
只用 Python 標準函式庫。
"""

from __future__ import annotations

import argparse
import http.client
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_gate as tg  # noqa: E402

WAITING_MARK = "館員正在開館"


def get(base, path, cookie_value, extra=None):
    u = urllib.parse.urlparse(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=30)
    headers = {"Accept": "text/html", "Cookie": f"{tg.COOKIE_NAME}={cookie_value}", "Origin": base, **(extra or {})}
    conn.request("GET", path, headers=headers)
    res = conn.getresponse()
    body = res.read().decode("utf-8", "replace")
    conn.close()
    return res.status, body


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://127.0.0.1:8788")
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()

    env = tg.read_dev_vars()
    value = tg.token(env["COOKIE_SECRET"], int(time.time()) + 3600)
    ok = True

    t0 = time.time()
    status, body = get(args.base, "/", value)
    first_is_waiting = status == 200 and WAITING_MARK in body
    print(f"第一次開首頁：HTTP {status}，{'是等待頁' if first_is_waiting else '不是等待頁'}，{time.time() - t0:.1f} 秒回應")
    if first_is_waiting and 'http-equiv="refresh"' not in body:
        print("  ✗ 等待頁沒有自動重新整理的設定")
        ok = False

    seen_waiting = 1 if first_is_waiting else 0
    while time.time() - t0 < args.timeout:
        status, body = get(args.base, "/", value)
        if status == 200 and WAITING_MARK not in body:
            print(f"介面出現：第一次請求後 {time.time() - t0:.1f} 秒（中間看到等待頁 {seen_waiting} 次）；頁面長度 {len(body)}")
            break
        seen_waiting += 1
        time.sleep(3)
    else:
        print(f"✗ {args.timeout} 秒內介面沒有出現")
        ok = False

    status, _ = get(args.base, "/_stcore/health", value)
    print(f"健康檢查：HTTP {status}")
    ok = ok and status == 200
    status, _ = get(args.base, "/_stcore/stream", value, tg.WS_HEADERS)
    print(f"WebSocket 升級：HTTP {status}")
    ok = ok and status == 101

    status, body = get(args.base, "/", value)
    again_waiting = WAITING_MARK in body
    print(f"容器醒著時再開一次：HTTP {status}，{'又出現等待頁 ✗' if again_waiting else '直接是介面'}")
    ok = ok and not again_waiting
    print("結果：", "通過" if ok else "有項目沒通過")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
