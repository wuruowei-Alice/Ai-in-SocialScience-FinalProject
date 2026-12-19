"""檢查 key.env 裡的各個 API key 能不能用。只回報「未設定／成功／失敗（錯誤類型）」，絕不印出 key。

用法：.venv/bin/python src/check_keys.py
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "key.env")
UA = "AISS115-course-project/0.1 (educational, non-commercial)"


def call(url, params, key_param, key):
    q = urllib.parse.urlencode({**params, key_param: key})
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def check(name, env, fn):
    key = os.getenv(env)
    if not key:
        print(f"{name:12s} 未設定（{env}）")
        return
    try:
        note = fn(key)
        print(f"{name:12s} 成功{('：' + note) if note else ''}")
    except urllib.error.HTTPError as e:      # 只報狀態碼，不印網址（網址含 key）
        print(f"{name:12s} 失敗：HTTP {e.code}")
    except RuntimeError as e:
        print(f"{name:12s} 失敗：{e}")
    except Exception as e:
        print(f"{name:12s} 失敗：{type(e).__name__}")


def smithsonian(key):
    d = call("https://api.si.edu/openaccess/api/v1.0/search", {"q": "poster", "rows": 1}, "api_key", key)
    return f"搜尋 poster 共 {d['response']['rowCount']} 筆"


def europeana(key):
    d = call("https://api.europeana.eu/record/v2/search.json", {"query": "poster", "rows": 1}, "wskey", key)
    if not d.get("success"):
        raise RuntimeError("API 回傳 success=false")
    return f"搜尋 poster 共 {d['totalResults']} 筆"


def parismusees(key):
    """Paris Musées 用 GraphQL，token 放在 auth-token 標頭（不放網址）。"""
    body = json.dumps({"query": "{ nodeQuery(limit: 1) { count } }"}).encode()
    req = urllib.request.Request("https://apicollections.parismusees.paris.fr/graphql", data=body, method="POST",
                                 headers={"User-Agent": UA, "Content-Type": "application/json", "auth-token": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    if d.get("errors"):
        raise RuntimeError("GraphQL 回傳錯誤：" + str(d["errors"][0].get("message", ""))[:80])
    return f"查詢成功，共 {d['data']['nodeQuery']['count']} 筆"


def tcmb(key):
    """國家文化記憶庫開放 API，驗證碼放在 Authorization 標頭（不放網址）；key 綁申請時的連線 IP，換網路可能回 403。"""
    q = urllib.parse.urlencode({"search": "海報", "page": 0, "size": 1})
    req = urllib.request.Request(f"https://tcmbdata.culture.tw/opendata/openapi/cultureObject?{q}",
                                 headers={"User-Agent": UA, "Authorization": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    return f"查詢成功，「海報」共 {d.get('total', '?')} 筆"


if __name__ == "__main__":
    check("Smithsonian", "SMITHSONIAN_API_KEY", smithsonian)
    check("Europeana", "EUROPEANA_API_KEY", europeana)
    check("Paris Musées", "PARISMUSEES_TOKEN", parismusees)
    check("國家文化記憶庫", "TCMB_API_KEY", tcmb)
