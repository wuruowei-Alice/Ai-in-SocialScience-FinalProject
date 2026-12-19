# 部署：Cloudflare Containers（主）＋ Quick Tunnel（備案）

2026-12-14 查證 Cloudflare 官方文件。引用的頁面列在每節最後。標「推論」的是依文件拼湊、未實測的判斷。

## 結論

- **可行。** Cloudflare 有官方範例示範把 WebSocket 轉送進容器，Streamlit 需要的連線方式有文件支持；仍要在 12/16 前實測一次。
- **主要風險有三個**：筆電是 arm64、容器要 linux/amd64；模型放進映像檔後記憶體要夠（建議 standard-2，6 GiB）；容器閒置後會關機、下次啟動要重新載入模型，demo 前要先暖機。
- **費用**：Workers Paid 月費 US$5，一週開發加 demo 的用量估計再多 US$0.4–1.5，合計約 US$5.4–6.5。
- **本機工具**：Docker 28.0.1、Node v23.10.0、Homebrew 已安裝；cloudflared 未安裝。

## 1. 連線方式（請求怎麼進到容器）

```
瀏覽器 ──HTTPS／WSS──▶ Worker（fetch 處理器：檢查密碼）
                         └─▶ Durable Object（每個容器各有一個）
                               └─▶ 容器內的 Streamlit（port 8501）
                                     └─▶ 外連 api.anthropic.com（要開 enableInternet）
```

| 項目 | 文件怎麼說 | 對我們的意思 |
|---|---|---|
| 入口 | 請求一律經過 Worker 的 `fetch()`；容器「只能透過它的 Durable Object 存取」 | 沒有直接連進容器的網址，一定要寫一小段 Worker（TypeScript，約 30 行） |
| 網址 | 部署後是 `https://<專案名>.<你的子網域>.workers.dev`；也可綁自訂網域 | demo 用 workers.dev 網址即可 |
| Port | 沒有 `defaultPort` 設定，在程式裡呼叫 `getTcpPort(8501).fetch(...)` 轉送 | Streamlit 用預設 8501 |
| WebSocket | 有官方範例「Forwarding a Websocket request to a Container」；重點是「直接回傳 port 的回應，才能保留 WebSocket 升級」 | Streamlit 的 `/_stcore/stream` 應可通過（推論：範例只改協定與主機，不改路徑） |
| 路由 | `getByName("名稱")`：一個名稱對應一個容器 | 全部使用者共用 `getByName("main")` 一個容器，demo 足夠 |
| 外連網路 | `enableInternet` **預設關閉**；設為 true 才能連任何主機 | 呼叫 Claude API 必須開啟 |
| 連 R2、KV | 透過「outbound intercept」由 Worker 代為存取，不是直接掛載 | 縮圖直接打包進映像檔，不必用 R2 |
| 套件 | 舊的 `@cloudflare/containers`（`Container` 類別、`sleepAfter`、`defaultPort`）**已 deprecated**；改用 Durable Object Container API（`this.ctx.container`） | 網路上很多教學用舊套件，不要照抄 |
| CLI | `cf` 與 `wrangler` 都可以，新專案官方建議 `cf` | 兩者擇一 |

來源：[Containers 總覽](https://developers.cloudflare.com/containers/)、[Get started](https://developers.cloudflare.com/containers/get-started/)、[Lifecycle／Architecture](https://developers.cloudflare.com/containers/platform-details/architecture/)、[WebSocket 範例](https://developers.cloudflare.com/containers/examples/websocket/)、[Outbound traffic](https://developers.cloudflare.com/containers/configuration/outbound-traffic/)、[Workers connections](https://developers.cloudflare.com/containers/configuration/workers-connections/)、[從 Container 類別遷移](https://developers.cloudflare.com/containers/guides/migrate-to-durable-object-container-api/)

## 2. API key 怎麼放

文件做法（[Env vars and secrets 範例](https://developers.cloudflare.com/containers/examples/env-vars-and-secrets/)）：

1. 用 `wrangler secret put ANTHROPIC_API_KEY`（或 `cf workers secrets update`）把 key 存成 Worker secret。**由你自己在終端機輸入，key 不經過我。**
2. Durable Object 啟動容器時用 `start({ env: { ANTHROPIC_API_KEY: this.env.ANTHROPIC_API_KEY } })` 傳進去。
3. 容器內的 Python 照常用 `os.getenv("ANTHROPIC_API_KEY")` 讀取；本機開發仍用 `key.env`。

規則：
- 文件明說「不要把 secret 放進 build arguments 或映像檔」，與本專案 API key 規則一致。
- 改了 secret 後，要等容器下次啟動才會讀到新值。
- 更安全的做法：用 outbound intercept 讓 Worker 在送往 api.anthropic.com 的請求上加 key，容器完全看不到 key；但要在容器裡安裝 Cloudflare 的 CA 憑證，較複雜，期末不採用。

## 3. 規格、限制與費用

**實例規格**（價格頁與限制頁一致）：

| 規格 | vCPU | 記憶體 | 磁碟 |
|---|---|---|---|
| lite | 1/16 | 256 MiB | 2 GB |
| basic | 1/4 | 1 GiB | 4 GB |
| standard-1 | 1/2 | 4 GiB | 8 GB |
| **standard-2（建議）** | 1 | 6 GiB | 12 GB |
| standard-3 | 2 | 8 GiB | 16 GB |
| standard-4 | 4 | 12 GiB | 20 GB |

**其他限制**：
- 映像檔大小上限＝所選規格的磁碟大小；帳號映像檔總儲存 50 GB。
- 環境變數每個 16,000 bytes、總共 640,000 bytes。
- 容器外送請求的 body 上限 100 MiB。
- 沒有 swap，記憶體用完就被終止，要靠 Durable Object 重啟。
- 沒有內建自動擴展（官方說未來會加）。
- 日誌保留 7 天。

**記憶體估算（推論）**：模型權重約為「參數量 × 每個參數的位元組」。jina-clip-v2 約 0.9B 參數，fp32 約 3.6 GB、fp16 約 1.8 GB；Qwen3-VL-Embedding-2B 的 fp16 約 4 GB。加上 Python、PyTorch 與 Streamlit 本身，standard-1（4 GiB）不夠保險：jina-clip-v2 用 standard-2；若改用 Qwen3-VL-Embedding-2B，需要 standard-3（8 GiB）。部署前在本機用 Docker 限制記憶體實測。

**費用**（[價格頁](https://developers.cloudflare.com/containers/pricing/)、[Workers 價格頁](https://developers.cloudflare.com/workers/platform/pricing/)）：
- 月費 US$5（Workers Paid），內含記憶體 25 GiB-小時、CPU 375 vCPU-分鐘、磁碟 200 GB-小時。
- 超過部分：記憶體每 GiB-秒 US$0.0000025、CPU 每 vCPU-秒 US$0.00002、磁碟每 GB-秒 US$0.00000007。
- 計費方式：每 10 ms 計一次；記憶體與磁碟按「所選規格」計，CPU 按實際使用量計；**容器睡著後不收費**。
- 流量：台灣屬「Oceania, Korea, Taiwan」級距，每月含 500 GB，超過每 GB US$0.05。
- Worker 與 Durable Object 的請求次數，demo 規模遠低於內含額度。

**估算**（假設每天開 2 小時、共 7 天，加 demo 當天 3 小時，總計 17 小時）：
- standard-1：約 US$5.4–5.6
- standard-2：最多約 US$6.5

## 4. 生命週期：冷啟動與暖機

- 官方說冷啟動「常在 1–3 秒」，但取決於映像檔大小與程式啟動時間。我們要載入 PyTorch 和模型，**實際可能要幾十秒**（推論，需實測）。
- 第一次部署後，官方說要「等幾分鐘」容器請求才會成功。
- **磁碟是暫時的**：容器睡著後，下次啟動會用映像檔的全新磁碟。所以模型、向量檔、縮圖都要打包進映像檔，不能執行時才下載。
- 閒置關機：預設 Durable Object 不活動後不久就停；可用 `setInactivityTimeout()` 延長，最長 6 小時。開著的 WebSocket 會讓它保持活動。
- **Demo 當天做法**：報告前 10 分鐘先打開網址暖機，並把閒置逾時設長一點。
- 機房位置：由 Cloudflare 自動選，不能指定亞洲；容器與它的 Durable Object 不保證在同一地點。台灣連線的延遲未知，要實測。

來源：[FAQ](https://developers.cloudflare.com/containers/faq/)、[Placement](https://developers.cloudflare.com/containers/concepts/placement/)、[Limits](https://developers.cloudflare.com/containers/platform-details/limits/)

## 5. 映像檔規則

- 容器必須是 **linux/amd64**。你的 M3 Pro 是 arm64，要用 `docker buildx build --platform linux/amd64` 建置（在 Mac 上是模擬執行，建置會比較慢；Cloudflare 文件沒有 Apple Silicon 的說明，這是 Docker 的標準做法）。
- `cf deploy`／`wrangler deploy` 時本機要開著 Docker。
- 用預設的 `durable_object` 排程時，映像檔只能從 Dockerfile 建置，或使用 Cloudflare 自己的 registry；不會從 Docker Hub 拉。
- PyTorch 要裝 CPU 版（容器沒有 GPU），映像檔會小很多。

來源：[Image management](https://developers.cloudflare.com/containers/platform-details/image-management/)、[Get started](https://developers.cloudflare.com/containers/get-started/)

## 6. 公開網址的防護

- 網址公開後，任何人都能用掉你的 Claude 額度。
- 做法：Worker 在轉送前檢查 demo 密碼（例如 HTTP Basic Auth，或登入頁通過後設 cookie），沒通過就不轉送、也不啟動容器；Streamlit 內再限制每個連線的提問次數。
- demo 結束後把 Worker 停掉或刪除。

## 7. 備案：Cloudflare Quick Tunnel

筆電照常跑 Streamlit，一行指令產生公開網址。

```bash
brew install cloudflared
```

```bash
cloudflared tunnel --url http://localhost:8501
```

| 項目 | 文件怎麼說 |
|---|---|
| 帳號 | 不需要 Cloudflare 帳號或網域 |
| 用途 | 「只供測試與開發」；正式用途要建立具名 Tunnel |
| 可用性 | 沒有可用性保證 |
| 同時請求 | 每個 tunnel 最多 200 個進行中的請求，超過回 429 |
| SSE | 不支援 |
| WebSocket | **文件沒有提到**，Streamlit 能否正常運作要實測 |
| 網址 | 每次啟動都是新的隨機 `trycloudflare.com` 網址；停掉程式網址就失效 |
| 登入保護 | `--allowed-mail 信箱` 可要求訪客用 email 一次性密碼登入；需 cloudflared 2026.9.3 以上（文件頁寫 2026.9.2，部落格寫 2026.9.3，以較新者為準）；教室 demo 用不方便，建議改用 Streamlit 內的密碼 |

來源：[Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)、[cloudflared 下載](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)、[Protected Quick Tunnels](https://blog.cloudflare.com/protected-quick-tunnels/)

## 8. 建議時程

| 日期 | 工作 |
|---|---|
| 12/15 | 先部署一個「只有 Streamlit 範例頁」的最小容器，確認 WebSocket、冷啟動時間、台灣連線延遲；同時測 Quick Tunnel |
| 12/16–18 | 本機開發 chatbot；Dockerfile 用本機 `docker run --memory=6g --platform linux/amd64` 測試 |
| 12/19 | 正式部署到 Cloudflare Containers，加上 demo 密碼 |
| 12/20 | 彩排：暖機時間、備案切換、錄一支備用影片 |
| 12/21 | demo 前 10 分鐘暖機 |

## 9. 需要你自己做的事

- 註冊或登入 Cloudflare，開通 **Workers Paid（US$5／月）**：這是付款動作，要你自己操作。
- 在終端機執行 `wrangler login`（或 `cf` 的登入）。
- 用 `wrangler secret put ANTHROPIC_API_KEY` 輸入 API key。

## 尚未查證

- Streamlit 在 Containers 與 Quick Tunnel 上的 WebSocket 是否正常（兩者都要實測）。
- PyTorch＋模型的實際冷啟動時間與記憶體用量。
- 容器實際跑在哪個機房、台灣連線延遲。
- 最大實例數量（限制頁沒有列出）。

## 10. 實測紀錄

### 2026-12-19：最小容器，本機測試（還沒部署到 Cloudflare）

測試用的檔案在 `src/deploy_test/`：只測連線的 Streamlit 頁（`app.py`）、`Dockerfile`、轉送請求的 Worker（`worker/index.ts`）、`wrangler.jsonc`。

| 項目 | 結果 |
|---|---|
| 建置 linux/amd64 映像檔（M 系列 Mac 上模擬） | 成功；壓縮後約 189 MB、解開後 825 MB（`docker images` 顯示的大小）；第一次建置 317 秒，其中約 2 分鐘在等 macOS 權限對話框 |
| 直接跑容器（`--memory=1g --cpus=0.25`，相當於 basic 規格） | 啟動到健康檢查通過 6.4 秒；閒置記憶體約 63 MiB |
| 直接連容器的互動 | 按鈕、聊天輸入、逐字串流都正常 |
| `wrangler dev`（Worker → Durable Object → 容器，本機） | 設定檔與 Worker 程式被接受；經 Worker 的健康檢查 200；按鈕、聊天輸入、逐字串流都正常，代表 WebSocket 轉送在本機可行 |
| wrangler 版本 | 4.176.0（文件要求 4.136.0 以上）；啟動時提示新專案建議改用 `cf` CLI |

確認的寫法（與第 1 節一致）：
- 設定檔用 `exports` 區塊宣告 Durable Object（`"type": "durable-object", "storage": "sqlite"`），不用舊的 `migrations`；`containers` 用 `scheduling_policy: "durable_object"` 與 `images.base.dockerfile`。
- 規格、是否可外連都在程式的 `container.start({ instance, enableInternet })` 指定，不在設定檔。
- 就緒檢查用 Streamlit 內建的 `/_stcore/health`。
- Streamlit 要加 `--server.enableCORS=false --server.enableXsrfProtection=false`：經 Worker 轉送後 Host 與瀏覽器的 Origin 不同。（沒有測過不加會怎樣，這是依 Streamlit 的來源檢查機制做的預防。）

Docker 權限：預設的 Docker CLI 設定會在拉映像檔時執行 `docker-credential-desktop`，macOS 會要求「取用其他 App 的資料」。改用 `source src/deploy_test/docker-env.sh`（專案內的 `.docker-nocreds/` 設定＋直接指定 daemon socket）後，TCC 紀錄顯示沒有這類存取請求。

還沒測：
- Quick Tunnel（cloudflared 尚未安裝）。
- 加上 demo 密碼後 WebSocket 是否仍正常。
- PyTorch＋嵌入模型的映像檔大小、記憶體與啟動時間。

### 2026-12-19：最小容器，部署到 Cloudflare Containers

使用者開通 Workers Paid 並執行 `wrangler login` 後，在 `src/deploy_test/` 執行 `npx wrangler deploy`。網址是 `https://poster-ref-deploy-test.<帳號子網域>.workers.dev`（免費，不需要另外買網域）。這個測試頁沒有密碼、不含資料與 API key。

| 項目 | 結果 |
|---|---|
| `wrangler deploy`（建置、推送映像檔、上傳 Worker） | 成功，97 秒；映像檔推到 `registry.cloudflare.com` |
| 部署後第一次請求 | 63.2 秒後回 200（只量到這一次；包含首次部署的準備與容器啟動，兩者分不開） |
| 容器醒著時的請求（`/_stcore/health`，連續 5 次） | 每次約 0.48–0.50 秒；其中 TCP 連線約 0.14 秒、TLS 完成約 0.30 秒 |
| 請求進入 Cloudflare 的地點 | `cf-ray` 結尾是 SJC（美國聖荷西），不是台灣 |
| 容器所在機房 | 容器內的 `CLOUDFLARE_LOCATION` 是 `lax05`（美國洛杉磯） |
| WebSocket（按鈕） | 正常，按 2 次計 2 次 |
| 聊天輸入與逐字串流 | 正常 |

觀察：
- 第 1 節標「推論」的 WebSocket 轉送，實測可行。
- 從這台筆電當時的網路，請求先到美國西岸再進容器，所以每次互動多約 0.5 秒。chatbot 的等待時間主要在 Claude 回答（數秒），這個延遲可以接受；但參考卡的圖片也會跨太平洋傳輸，正式版要再測。換一個網路（例如學校網路）進入點可能不同，沒有測。
- 測試用的是 basic 規格（1/4 vCPU、1 GiB）。

還沒測：
- 容器閒置關機後的冷啟動時間（程式設定閒置 10 分鐘關機）。
- 從教室網路或手機連線的延遲。
