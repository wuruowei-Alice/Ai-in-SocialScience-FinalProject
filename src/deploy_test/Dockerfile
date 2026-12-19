# 最小部署測試容器。Cloudflare Containers 只接受 linux/amd64。
# 本機建置：docker build --platform linux/amd64 -t poster-ref-deploy-test src/deploy_test
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .

EXPOSE 8501
# enableCORS／enableXsrfProtection 關閉：請求經過 Worker 轉送後，Host 與瀏覽器的 Origin 不同，
# Streamlit 預設會拒絕 WebSocket 連線。
CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", \
     "--server.enableCORS=false", "--server.enableXsrfProtection=false", \
     "--browser.gatherUsageStats=false"]
