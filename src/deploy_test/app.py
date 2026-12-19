"""最小部署測試頁：只用來確認 Streamlit 在 Cloudflare Containers／Quick Tunnel 上能不能正常互動。

不呼叫任何 API、不讀任何資料。要確認的事：
1. 頁面能載入（HTTP 轉送正常）
2. 按鈕與輸入框有反應（WebSocket 正常；Streamlit 的互動全部走 /_stcore/stream）
3. 串流文字會一個字一個字出現（之後 chatbot 回答要用串流）
"""

import os
import platform
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

STARTED = st.session_state.setdefault("started", time.time())

st.set_page_config(page_title="部署測試", page_icon="🧪")
st.title("部署測試頁")
st.caption("設計參考館員 · 最小容器 · 這一頁只測連線，不含任何資料")

st.subheader("1. 容器資訊")
st.write(
    {
        "容器內時間（台灣）": datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M:%S"),
        "主機名稱": platform.node(),
        "CPU 架構": platform.machine(),
        "Python": platform.python_version(),
        "Streamlit": st.__version__,
        "Cloudflare 機房（若有）": os.getenv("CLOUDFLARE_LOCATION", "未提供"),
        "這個連線已開啟（秒）": round(time.time() - STARTED, 1),
        # Worker 的密碼閘門轉送前會把自己的 cookie 拿掉；這裡應該是「否」。
        "閘門 cookie 有沒有傳進容器": "有" if "__Host-gate" in st.context.cookies else "否",
    }
)

st.subheader("2. 互動（WebSocket）")
st.session_state.setdefault("clicks", 0)
if st.button("按我"):
    st.session_state.clicks += 1
st.write(f"按了 {st.session_state.clicks} 次。數字會變，代表 WebSocket 是通的。")

st.subheader("3. 串流")
text = st.chat_input("輸入一句話，會一個字一個字回給你")
if text:
    with st.chat_message("user"):
        st.write(text)

    def gen():
        for ch in f"收到：{text}（共 {len(text)} 個字）":
            yield ch
            time.sleep(0.08)

    with st.chat_message("assistant"):
        st.write_stream(gen())
