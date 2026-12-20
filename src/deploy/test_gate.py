"""密碼閘門的本機測試：對 `npx wrangler dev` 起的 Worker 送請求，檢查該擋的有沒有擋、該過的有沒有過。

用法（先在另一個終端機啟動 wrangler dev）：
    python3 src/deploy_test/test_gate.py --base http://127.0.0.1:8787
    python3 src/deploy_test/test_gate.py --base http://127.0.0.1:8787 --rate-limit   # 另測次數限制，會等 60 多秒

密碼、簽章金鑰與專屬連結的通行碼從同資料夾的 .dev.vars 讀取，只用來送請求與計算簽章，不會印出來。
只用 Python 標準函式庫。瀏覽器裡的互動（按鈕、聊天輸入、逐字串流）這支程式測不到，要另外用瀏覽器看。
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASSWORD_TTL = 12 * 60 * 60  # 和 wrangler.jsonc 的 SESSION_TTL_SECONDS 一致
INVITE_TTL = 7 * 24 * 60 * 60  # 和 wrangler.jsonc 的 INVITE_TTL_SECONDS 一致
COOKIE_NAME = "__Host-gate"
WS_HEADERS = {
    "Connection": "Upgrade",
    "Upgrade": "websocket",
    "Sec-WebSocket-Version": "13",
    "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
}

results: list[bool] = []


def read_dev_vars() -> dict[str, str]:
    values = {}
    for line in (HERE / ".dev.vars").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, value = line.split("=", 1)
            values[name.strip()] = value.strip().strip('"')
    return values


def send(base: str, method: str, path: str, headers: dict[str, str] | None = None, body: str | None = None):
    """送一個請求，不跟隨轉址。回傳（狀態碼, 回應標頭, 內文）。"""
    url = urllib.parse.urlsplit(base)
    conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=90)
    try:
        conn.request(method, path, body=body.encode() if body is not None else None, headers=headers or {})
        res = conn.getresponse()
        text = "" if res.status == 101 else res.read().decode("utf-8", "replace")
        return res.status, res.headers, text
    finally:
        conn.close()


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(f"{'通過' if ok else '沒過'}｜{name}" + (f"｜{detail}" if detail else ""))


def sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def token(secret: str, expires: int, version: str = "v1") -> str:
    payload = f"{version}.{expires}"
    return f"{payload}.{sign(secret, payload)}"


def login(base: str, value: str, field: str = "password"):
    return send(
        base,
        "POST",
        "/__gate/login",
        {"Content-Type": "application/x-www-form-urlencoded"},
        urllib.parse.urlencode({field: value}),
    )


def cookie(value: str) -> dict[str, str]:
    return {"Cookie": f"{COOKIE_NAME}={value}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8787", help="wrangler dev 的網址")
    parser.add_argument("--rate-limit", action="store_true", help="另外測登入次數限制（會等 60 多秒）")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    host = urllib.parse.urlsplit(base).hostname or ""
    if host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("這支程式只對本機的 wrangler dev 測試")

    env = read_dev_vars()
    password, secret = env["ACCESS_PASSWORD"], env["COOKIE_SECRET"]
    now = int(time.time())

    print("— 沒有 cookie —")
    status, _, body = send(base, "GET", "/", {"Accept": "text/html"})
    check("開首頁回密碼頁", status == 401 and "請輸入通行密碼" in body, f"HTTP {status}")
    status, _, _ = send(base, "GET", "/_stcore/health")
    check("/_stcore/health 被擋", status == 401, f"HTTP {status}")
    status, _, _ = send(base, "GET", "/_stcore/stream", WS_HEADERS)
    check("WebSocket 升級被擋", status == 401, f"HTTP {status}")
    status, _, _ = send(base, "POST", "/_stcore/upload_file/x/y", {"Content-Type": "text/plain"}, "x")
    check("其他 POST 被擋", status == 401, f"HTTP {status}")

    print("— 登入 —")
    status, _, body = login(base, password + "x")
    check("密碼錯回密碼頁與錯誤訊息", status == 401 and "密碼不對" in body, f"HTTP {status}")
    status, headers, _ = login(base, password)
    set_cookie = headers.get("Set-Cookie", "")
    issued = set_cookie.split(";", 1)[0].partition("=")[2]
    attrs = {part.strip().lower() for part in set_cookie.split(";")[1:]}
    check("密碼對回 303 並發 cookie", status == 303 and set_cookie.startswith(COOKIE_NAME + "=") and bool(issued), f"HTTP {status}")
    check(
        "cookie 屬性 HttpOnly、Secure、SameSite=Lax、Path=/、Max-Age",
        {"httponly", "secure", "samesite=lax", "path=/"} <= attrs and any(a.startswith("max-age=") for a in attrs),
        "；".join(sorted(attrs)),
    )
    check("打密碼拿到的 cookie 記 12 小時", f"max-age={PASSWORD_TTL}" in attrs, "；".join(a for a in attrs if a.startswith("max-age")))
    if not issued:
        print("沒有拿到 cookie，後面的測試無法進行")
        return 1

    print("— 專屬連結 —")
    invite = env.get("INVITE_TOKEN", "")
    status, headers, body = send(base, "GET", "/__gate/enter", {"Accept": "text/html"})
    check(
        "沒有 cookie 開 /__gate/enter 回落地頁，頁面裡沒有通行碼",
        status == 200 and "按一下就能進入" in body and "7 天內不必再點連結" in body and invite not in body and "script-src 'nonce-" in headers.get("Content-Security-Policy", ""),
        f"HTTP {status}",
    )
    status, _, body = login(base, invite[:-1] + ("0" if invite[-1] != "0" else "1"), "invite")
    check("通行碼錯回密碼頁與「連結已經失效」", status == 401 and "專屬連結已經失效" in body, f"HTTP {status}")
    status, headers, _ = login(base, invite, "invite")
    invite_cookie = headers.get("Set-Cookie", "").split(";", 1)[0].partition("=")[2]
    check("通行碼對回 303 並發 cookie", status == 303 and bool(invite_cookie), f"HTTP {status}")
    invite_attrs = {part.strip().lower() for part in headers.get("Set-Cookie", "").split(";")[1:]}
    invite_expires = int(invite_cookie.split(".")[1]) if invite_cookie.count(".") == 2 else 0
    check(
        "專屬連結拿到的 cookie 記 7 天（Max-Age 與簽在 cookie 裡的到期時間）",
        f"max-age={INVITE_TTL}" in invite_attrs and abs(invite_expires - (int(time.time()) + INVITE_TTL)) <= 120,
        "；".join(a for a in invite_attrs if a.startswith("max-age")),
    )
    status, _, _ = send(base, "GET", "/_stcore/health", cookie(invite_cookie))
    check("專屬連結拿到的 cookie 可以通過", status == 200, f"HTTP {status}")
    status, headers, _ = send(base, "GET", "/__gate/enter", {"Accept": "text/html", **cookie(invite_cookie)})
    check("已經通過的人開 /__gate/enter 直接轉到首頁", status == 303 and headers.get("Location") == "/", f"HTTP {status}")
    status, _, body = login(base, invite, "password")
    check("通行碼不能當密碼用", status == 401 and "密碼不對" in body, f"HTTP {status}")

    print("— 有 cookie —")
    status, _, body = send(base, "GET", "/_stcore/health", cookie(issued))
    check("/_stcore/health 通過", status == 200 and body.strip() == "ok", f"HTTP {status}")
    status, _, _ = send(base, "GET", "/_stcore/stream", {**WS_HEADERS, "Origin": base, **cookie(issued)})
    check("WebSocket 升級（同來源）通過", status == 101, f"HTTP {status}")
    status, _, _ = send(base, "GET", "/_stcore/stream", {**WS_HEADERS, **cookie(issued)})
    check("WebSocket 升級（沒有 Origin）通過", status == 101, f"HTTP {status}")
    status, _, _ = send(base, "GET", "/_stcore/stream", {**WS_HEADERS, "Origin": "https://evil.example", **cookie(issued)})
    check("WebSocket 升級（別的網站的 Origin）被擋", status == 403, f"HTTP {status}")

    print("— 竄改與過期 —")
    version, expires, mac = issued.split(".")
    cases = {
        "把到期時間改晚（簽章不變）": f"{version}.{int(expires) + 86400}.{mac}",
        "改掉簽章最後一個字": f"{version}.{expires}.{mac[:-1]}{'0' if mac[-1] != '0' else '1'}",
        "簽章截短": f"{version}.{expires}.{mac[:32]}",
        "用別的金鑰簽": token("x" * 64, now + 3600),
        "金鑰正確但已過期（1 秒前）": token(secret, now - 1),
        "金鑰正確但版本不是 v1": token(secret, now + 3600, "v2"),
        "空的 cookie": "",
    }
    for name, value in cases.items():
        status, _, body = send(base, "GET", "/", {"Accept": "text/html", **cookie(value)})
        check(f"{name} → 密碼頁", status == 401 and "請輸入通行密碼" in body, f"HTTP {status}")
    # 對照組：同一個簽法、還沒到期的 cookie 要能通過，上面「已過期」那一項才有意義。
    status, _, _ = send(base, "GET", "/_stcore/health", cookie(token(secret, now + 3600)))
    check("對照：金鑰正確、未過期 → 通過", status == 200, f"HTTP {status}")

    print("— 登出 —")
    status, headers, _ = send(base, "GET", "/__gate/logout", {"Accept": "text/html", **cookie(issued)})
    check("登出頁清掉 cookie", status == 200 and "max-age=0" in headers.get("Set-Cookie", "").lower(), f"HTTP {status}")

    if args.rate_limit:
        print("— 次數限制（連續送錯的密碼）—")
        statuses = []
        for _ in range(25):
            status, headers, _ = login(base, "wrong-" + str(time.time()))
            statuses.append(status)
            if status == 429:
                break
        wrong = statuses.count(401)
        check("猜錯幾次後回 429", statuses[-1] == 429, f"前面 {wrong} 次回 401，第 {len(statuses)} 次回 429，Retry-After={headers.get('Retry-After')}")
        status, _, _ = login(base, password)
        check("被限制時正確的密碼也不受理", status == 429, f"HTTP {status}")
        status, _, _ = send(base, "GET", "/_stcore/health", cookie(issued))
        check("被限制時，已經有 cookie 的請求不受影響", status == 200, f"HTTP {status}")
        print("等 62 秒讓計數歸零…")
        time.sleep(62)
        status, _, _ = login(base, password)
        check("一分鐘後正確的密碼可以登入", status == 303, f"HTTP {status}")

    passed = sum(results)
    print(f"\n{passed}／{len(results)} 項通過")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
