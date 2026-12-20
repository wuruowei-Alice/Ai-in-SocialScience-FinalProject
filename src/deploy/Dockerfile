# 正式部署的容器：Streamlit 介面＋檢索＋jina-clip-v2（只用 CPU）。Cloudflare Containers 只接受 linux/amd64。
# 建之前先在專案根目錄執行 .venv/bin/python src/build_deploy_bundle.py，產生 src/deploy/bundle/。
# 本機建置：docker build --platform linux/amd64 -t poster-ref src/deploy
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/app/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    EMBED_TEXT_ONLY=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 程式、提示、目錄、色票、向量、圖片與模型快取（全部來自 bundle，不在執行時下載）
COPY bundle/ /app/

EXPOSE 8501
# enableCORS／enableXsrfProtection 關閉：請求經過 Worker 轉送後，Host 與瀏覽器的 Origin 不同，
# Streamlit 預設會拒絕 WebSocket 連線。擋外人的是 Worker 上的密碼閘門。
# src/serve.py 會先在背景載入模型，再啟動 Streamlit（參數原樣交給 streamlit run）。
CMD ["python", "src/serve.py", \
     "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", \
     "--server.enableCORS=false", "--server.enableXsrfProtection=false", \
     "--server.fileWatcherType=none", "--browser.gatherUsageStats=false"]
