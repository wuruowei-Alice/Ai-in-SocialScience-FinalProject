"""容器的進入點：先在背景載入檢索模型，再啟動 Streamlit。

直接用 `streamlit run src/app.py` 的話，模型要等第一位使用者開頁面才開始載入，那個人要多等一段。
這裡在同一個程序裡先開一條執行緒去載入（retrieval.get_shared），Streamlit 同時啟動；
第一位使用者進來時模型多半已經好了。還沒好的話，頁面會等到它載完，不會載兩次。

只給容器用（src/deploy/Dockerfile 的 CMD）。本機開發照舊用 `streamlit run src/app.py`。
"""

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def preload():
    started = time.time()
    try:
        import retrieval

        retrieval.get_shared()
        print(f"[serve] 模型已載入，花了 {time.time() - started:.1f} 秒", flush=True)
    except Exception as e:  # 載入失敗不讓整個服務起不來；第一位使用者進來時會再試一次並看到錯誤
        print(f"[serve] 預先載入模型失敗：{type(e).__name__}: {e}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=preload, name="preload-model", daemon=True).start()
    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", str(Path(__file__).resolve().parent / "app.py"), *sys.argv[1:]]
    sys.exit(stcli.main())
