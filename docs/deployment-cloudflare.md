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
- **現況（2026-12-19）**：密碼這一道已經寫好（密碼頁或專屬連結通過後發簽章 cookie，加登入次數限制），本機測試通過，**還沒部署到線上**；做法、使用流程與實測見第 11 節。「Streamlit 內限制每個連線的提問次數」還沒做。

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
- 用 `npx wrangler secret put COOKIE_SECRET`、`npx wrangler secret put ACCESS_PASSWORD`、`npx wrangler secret put INVITE_TOKEN` 輸入密碼閘門的簽章金鑰、通行密碼與專屬連結的通行碼，再 `npx wrangler deploy`（步驟見第 11 節「正式部署時要你自己做的事」）。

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
- 加上 demo 密碼後 WebSocket 是否仍正常。（同一天稍後在本機測過：正常，見第 11 節。線上還沒測。）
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

## 11. 密碼閘門（2026-12-19，只在本機測過，還沒部署）

目的：網址外流後，沒有密碼的人碰不到容器，也就用不到 Claude API 額度。第 6 節的構想在這裡實作；第 10 節「還沒測：加上 demo 密碼後 WebSocket 是否仍正常」在本機已測過，可行。

### 使用流程（部署之後會是這樣；目前只在本機走過）

各種進入途徑與狀況的圖：`docs/diagrams/access-journey.html`（使用經驗地圖，用瀏覽器從專案資料夾開啟）。

拿到網址的人：

1. 打開網址，看到的是密碼頁，不是 chatbot。這時容器沒有被叫醒。
2. 輸入通行密碼、按「進入」。密碼錯會留在密碼頁並顯示「密碼不對，請再試一次。」；同一個網路一分鐘內試超過 10 次會顯示「嘗試次數太多，請等一分鐘再試。」
3. 密碼對就進到 chatbot。容器若是睡著的，第一個進來的人要等它啟動。
4. 之後 12 小時內，同一個瀏覽器直接開網址就能用，不必再輸入。換瀏覽器、換裝置或用無痕視窗要重新輸入。
5. 12 小時到了：已經開著的頁面在連線中斷前還能用，重新整理就回到密碼頁。
6. 在別人的電腦上用完，開 `/__gate/logout` 可以清掉那個瀏覽器的通行紀錄。目前頁面上沒有登出按鈕，要自己打網址。

拿到專屬連結的人（不用打密碼）：

1. 點連結，看到一張卡片「按一下就能進入」。
2. 按「進入」就到 chatbot。之後同上面第 4 到 6 點，只是被記住的時間是 7 天，不是 12 小時（2026-12-21 起）。專屬連結本身沒有期限：7 天到了，再點一次同一個連結就能進去。
3. 連結已經失效（你換過通行碼）時，會到密碼頁，上面寫「這個專屬連結已經失效。請向給你連結的人要新的，或改用通行密碼。」

你（網址的主人）：

1. 一次性設定：設好 `COOKIE_SECRET`、`ACCESS_PASSWORD`、`INVITE_TOKEN` 三個 secret，再部署（指令在本節最後）。
2. 把專屬連結一對一傳給指定的測試對象；要公開講的場合改給網址和密碼。
3. demo 當天：報告前 10 分鐘打開網址、輸入密碼，順便把容器暖機。
4. 想收回：換 `INVITE_TOKEN`（舊連結失效）、換 `ACCESS_PASSWORD`（舊密碼失效）、換 `COOKIE_SECRET`（已經登入的人也要重來）。demo 結束後把 Worker 停掉或刪除。

### 做法

檔案都在 `src/deploy_test/`：

| 檔案 | 內容 |
|---|---|
| `worker/gate.ts` | 閘門本體與密碼頁（樣式照 `docs/visual-language.md`，內嵌在程式裡） |
| `worker/index.ts` | Worker 入口先呼叫 `gate()`，通過才取得 Durable Object |
| `wrangler.jsonc` | 新增 `secrets.required`、`vars.SESSION_TTL_SECONDS`、`ratelimits` |
| `test_gate.py` | 本機測試腳本（只用標準函式庫；密碼從 `.dev.vars` 讀，不會印出） |
| `app.py` | 容器資訊多一列「閘門 cookie 有沒有傳進容器」 |
| `.dev.vars` | 本機測試用的密碼與金鑰（不進 git） |

流程：

1. 請求沒有有效 cookie：瀏覽器開頁面回密碼頁（HTTP 401）；其他請求（`/_stcore/…`、WebSocket 升級、POST）回一行字的 401。這一步在 `env.STREAMLIT.getByName()` 之前，Durable Object 與容器都不會被叫醒。
2. 密碼頁把密碼 POST 到 `/__gate/login`。正確就回 303 轉到 `/`，並發 cookie。
3. 之後的一般請求與 WebSocket 升級請求都帶著 cookie 通過；轉送前閘門把自己的 cookie 從標頭拿掉，容器裡的程式看不到它。
4. `/__gate/logout` 清掉這個瀏覽器的 cookie（在別人的電腦上 demo 完可以用）。

細節：

- **cookie**：名稱 `__Host-gate`，內容是「`v1`.到期時間（秒）.HMAC-SHA256 簽章」，屬性 `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=…`。伺服器端不存任何東西，驗證時用 `crypto.subtle.verify` 檢查簽章（固定時間），再看有沒有過期。打密碼進來的有效時間預設 12 小時，由 `SESSION_TTL_SECONDS` 決定；從專屬連結進來的預設 7 天，由 `INVITE_TTL_SECONDS` 決定（兩者都是 60 秒到 7 天；2026-12-21 起分開設定）。到期時間簽在 cookie 裡，改設定只影響之後發出的 cookie，已經發出去的不會跟著變長。
- **密碼比對**：送來的值與正確密碼各做一次 SHA-256，再用 `crypto.subtle.timingSafeEqual` 比較（Workers 的非標準擴充；兩邊長度一定相同，也不洩漏密碼長度）。
- **密碼與金鑰**：只從環境變數 `ACCESS_PASSWORD`、`COOKIE_SECRET` 讀。密碼少於 8 個字元、金鑰少於 32 個字元或沒設定時，所有請求一律回 503，不會變成「沒有密碼」。`wrangler.jsonc` 的 `secrets.required` 列了這兩個名稱：依官方文件，線上沒設定時 `wrangler deploy` 會失敗。
- **WebSocket 來源檢查**：Streamlit 自己的來源檢查在 Dockerfile 裡關掉了，所以閘門補一道：WebSocket 升級請求的 `Origin` 若不是本站就回 403。加上 `SameSite=Lax`，別的網站不能借已登入者的 cookie 連進來。
- **密碼頁的回應標頭**：`Cache-Control: no-store`、CSP（只允許頁內帶 nonce 的樣式與 Google Fonts）、`X-Frame-Options: DENY`、`X-Robots-Tag: noindex`。頁面沒有 JavaScript。

### 錯誤次數限制

用 Workers 的 Rate Limiting binding（`ratelimits`，名稱 `LOGIN_LIMITER`）：同一來源每 60 秒最多 10 次登入嘗試，超過回 429 與密碼頁上的提示，這段時間連正確的密碼也不受理。已經拿到 cookie 的人不受影響。

精確度與擋不住的事（前四點出自官方文件，沒有在線上實測）：

- **是近似值，不是精確計數。** 文件說計數「最終一致」，短時間內的請求可能超過上限。
- **每個 Cloudflare 機房各算各的**，不會合併成全球一個上限。
- **時間窗只能是 10 或 60 秒**，沒有「鎖 15 分鐘」這種長時間封鎖。一個來源一天最多仍可試約 14,400 次。
- **文件不建議用 IP 當計數的鍵**，因為很多人會共用同一個 IP。這裡仍用 IP（沒有別的東西可以辨識未登入的人），代價是：同一個教室 Wi‑Fi 的人共用這 10 次。
- **對錯都算**，不是只算猜錯的。這個 binding 一呼叫就計數，沒辦法「只查不加」；若只在猜錯時計數，超過上限後正確的密碼還是會通過，限制就沒有意義。
- **擋不住換 IP 的人**（多台機器、代理）。IPv6 以前 64 位元為一個來源，同一個 /64 裡換位址沒有用，但換一個 /64 就重新計數。
- **擋不住大量的一般請求**：沒有 cookie 的請求只會拿到密碼頁，不碰容器、不花 Claude 額度，但每個請求仍算一次 Worker 呼叫。
- **計數服務本身出錯時，這一次放行不計數**（密碼仍要正確）。這是刻意的選擇：避免 demo 當天被自己的限制鎖在外面。

所以真正的防線是密碼夠長。次數限制只是讓線上亂猜變得不划算。

### 專屬連結（同一天稍後加上）

給指定的測試對象用：點連結、按一下「進入」就拿到同一種 cookie，不用打密碼。密碼頁照常保留。

- 連結的樣子：`https://poster-ref-deploy-test.<帳號子網域>.workers.dev/__gate/enter#<通行碼>`。通行碼是第三個 secret `INVITE_TOKEN`（至少 24 個英數字、`-` 或 `_`）。
- **通行碼放在 `#` 後面**：瀏覽器不會把這一段送到伺服器，所以不會進 Cloudflare 的請求紀錄，也不會出現在 Referer。落地頁上有一小段程式把它放進表單的隱藏欄位，並把網址列上的通行碼清掉；這是閘門裡唯一有 JavaScript 的頁面（CSP 只允許帶 nonce 的那一段）。
- **要按一下才送出**：通訊軟體的連結預覽機器人打開連結只會看到落地頁，不會真的進去，也不會叫醒容器。
- 按「進入」後通行碼 POST 到 `/__gate/login`，和密碼走同一條路：先過次數限制，再用固定時間比較。
- **連結本身就等於密碼**：被轉傳出去的人也進得來，分不出是誰。收回的方法是換 `INVITE_TOKEN`。
- `INVITE_TOKEN` 格式不對時只有專屬連結停用，密碼照常可用。沒開 JavaScript 的瀏覽器用不了專屬連結，落地頁會請對方改用密碼。

### 實測結果（本機 `npx wrangler dev`，wrangler 4.176.0，網址 `http://127.0.0.1:<port>`）

瀏覽器（Claude 桌面版內建的 Chromium 瀏覽器）：

| 項目 | 結果 |
|---|---|
| 沒有 cookie 開首頁 | 密碼頁（401） |
| 在密碼頁輸入錯的密碼 | 回到密碼頁，顯示「密碼不對，請再試一次。」 |
| 送出正確的密碼 | 轉到 Streamlit 頁。`docker ps` 顯示容器在這之後才出現；之前只有密碼頁時沒有 |
| 按鈕計數 | 正常，按 2 次計 2 次 |
| 聊天輸入、逐字串流 | 正常；每 0.2 秒取樣一次，文字逐步變長 |
| cookie 對頁面的 JavaScript 是否可見 | 不可見（`document.cookie` 讀不到） |
| 閘門 cookie 有沒有傳進容器 | 測試頁顯示「否」（沒有做對照組，見下） |
| `/__gate/logout` | 顯示「已清除」，再開首頁回到密碼頁 |
| 專屬連結：完整的連結 | 落地頁出現「進入」按鈕，網址列上的通行碼被清掉；按下後進到 Streamlit，按鈕計數正常 |
| 專屬連結：少了 `#` 後半段 | 顯示「這個連結不完整」；在同一頁改貼完整連結後出現「進入」按鈕 |
| 專屬連結：通行碼是錯的 | 到密碼頁，顯示「這個專屬連結已經失效…」 |
| 已經通過的人再開專屬連結 | 直接到 Streamlit |
| cookie 到期（測試時把有效時間設成 90 秒） | 到期後 `/_stcore/health` 回 401；重新整理回到密碼頁；**已經開著的 WebSocket 不會斷，按鈕仍有反應** |

專屬連結那一次也一樣：用本機暫時頁面把瀏覽器轉到帶著通行碼的連結，再由我在落地頁按「進入」。

「送出正確的密碼」這一步不是在表單裡手打的：為了不讓測試密碼出現在對話紀錄裡，用一個本機的暫時頁面把 `.dev.vars` 裡的密碼自動 POST 到同一個 `/__gate/login`（欄位名稱與表單相同）。手打的是錯的密碼那一次。

`test_gate.py`（加上專屬連結後共 26 項，另加次數限制 4 項；最後一次完整重跑是不含次數限制的 26 項，全部通過。次數限制那 4 項是在加專屬連結之前跑的）：

| 類別 | 項目 |
|---|---|
| 沒有 cookie | 首頁、`/_stcore/health`、WebSocket 升級、其他 POST 都是 401 |
| 登入 | 密碼錯 401；密碼對 303 並發 cookie；cookie 屬性齊全 |
| 專屬連結 | 落地頁 200 且頁面裡沒有通行碼；通行碼錯 401；通行碼對 303 並發 cookie，這個 cookie 可以通過；已通過的人開落地頁轉回首頁；通行碼不能當密碼用 |
| 有 cookie | `/_stcore/health` 200；WebSocket 升級 101（同來源、沒有 Origin）；別的網站的 Origin 403 |
| 竄改與過期 | 改到期時間、改簽章、截短簽章、用別的金鑰簽、金鑰正確但已過期、版本不對、空 cookie：全部回密碼頁。對照組（金鑰正確、未過期）通過 |
| 次數限制 | 60 秒內第 11 次嘗試回 429（`Retry-After: 60`）；這時正確的密碼也回 429；已有 cookie 的請求照常；62 秒後正確的密碼可以登入 |

重跑：

```bash
python3 src/deploy_test/test_gate.py --base http://127.0.0.1:8787 --rate-limit
```

### 沒測到的部分

- **線上環境完全沒測**（沒有執行 `wrangler deploy`）。包括：真正 HTTPS 下的 cookie、Rate Limiting binding 在線上的行為與費用（文件那一頁沒有寫費用）、`CF-Connecting-IP` 標頭、`secrets.required` 是否真的讓部署失敗。本機的次數限制剛好在第 11 次擋下，那是單機模擬，不代表線上的精確度。
- **只用一種瀏覽器測**。Safari、Firefox、手機都沒測。
- **cookie 到期後 WebSocket 斷線重連**沒測。推論：重連會拿到 401，Streamlit 會顯示連線錯誤，要重新整理、再輸入密碼。demo 前重新登入一次可以避開。
- **檔案上傳**（`st.file_uploader`，POST `/_stcore/upload_file`）沒測；測試頁沒有上傳元件。正式版要讓使用者附參考圖，接上後要再測一次。
- **閘門 cookie 沒傳進容器**只看到「否」，沒有做「不拿掉時會顯示有」的對照。
- **固定時間比較**是照文件的 API 寫的，沒有實際量測時間差。
- 多人同時登入、同時使用沒測。
- **專屬連結在通訊軟體裡的實際表現沒測**：LINE、Messenger 等內建瀏覽器能不能正常開、連結預覽機器人實際會做什麼，都只是依設計推論。

### 正式部署時要你自己做的事

密碼、金鑰與通行碼由你輸入，不經過 Claude。先設 secret 再部署（順序反過來的話，部署會因為 `secrets.required` 失敗）。

產生簽章金鑰（複製輸出的 64 個字元）：

```bash
openssl rand -hex 32
```

在 `src/deploy_test/` 裡執行，出現提示後貼上剛才的金鑰：

```bash
npx wrangler secret put COOKIE_SECRET
```

同樣方式設定通行密碼（自己想一組，至少 8 個字元；建議 16 個字元以上的隨機字串，或四個以上不相關的詞。不要用你其他帳號的密碼，因為這組密碼會給別人）：

```bash
npx wrangler secret put ACCESS_PASSWORD
```

產生專屬連結的通行碼（複製輸出的 48 個字元，等一下組連結還要用）：

```bash
openssl rand -hex 24
```

```bash
npx wrangler secret put INVITE_TOKEN
```

專屬連結就是：`https://poster-ref-deploy-test.<帳號子網域>.workers.dev/__gate/enter#` 後面接上那 48 個字元。把它存在只有你看得到的地方。

部署（在專案根目錄先執行 `source src/deploy_test/docker-env.sh`，再回到 `src/deploy_test/`）：

```bash
npx wrangler deploy
```

注意：

- 官方文件：`wrangler secret put` 會立刻建立並部署一個新版本的 Worker。對現在線上的測試頁執行，它會先多幾個還沒被用到的 secret，等 `wrangler deploy` 之後才有閘門。
- 目前線上的 `https://poster-ref-deploy-test.<帳號子網域>.workers.dev` 還是沒有密碼的舊版。因為 `wrangler.jsonc` 已經加了 `secrets.required`，下次在這個資料夾部署前一定要先設好三個 secret。
- 正式版若用新的 Worker 名稱：文件沒有寫「Worker 還不存在時能不能先 `secret put`」，沒有驗證。
- 換密碼：再執行一次 `npx wrangler secret put ACCESS_PASSWORD`。**已經發出去的 cookie 不會因此失效**；要讓所有人重新輸入密碼，要連 `COOKIE_SECRET` 一起換。已經開著的 WebSocket 連線在斷線前仍然有效。
- 整個教室的人要在同一分鐘內用同一個 Wi‑Fi 登入時，把 `wrangler.jsonc` 裡 `ratelimits` 的 `limit` 從 10 調高（例如 60）再部署。
- demo 當天：暖機時順便登入；打密碼拿到的 cookie 12 小時有效，從專屬連結進來的 7 天有效。
- demo 結束後把 Worker 停掉或刪除（第 6 節）。

來源（2026-12-19 查閱）：[Secrets](https://developers.cloudflare.com/workers/configuration/secrets/)、[本機開發的環境變數](https://developers.cloudflare.com/workers/development-testing/environment-variables/)、[Web Crypto](https://developers.cloudflare.com/workers/runtime-apis/web-crypto/)、[防止時間差攻擊範例](https://developers.cloudflare.com/workers/examples/protect-against-timing-attacks/)、[簽章請求範例](https://developers.cloudflare.com/workers/examples/signing-requests/)、[Rate Limiting binding](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)

## 12. 正式部署的容器（2026-12-20，只在本機測過，還沒部署）

**檔案**：`src/deploy/`（`Dockerfile`、`requirements.txt`、`worker/index.ts`、`worker/gate.ts`、`wrangler.jsonc`、`test_gate.py`）與 `src/build_deploy_bundle.py`。Worker 名稱是 `poster-ref`，和測試用的 `poster-ref-deploy-test` 分開。

**做法**：
- 容器的磁碟是暫時的，執行時也不連 Hugging Face，所以程式、提示、目錄、色票、圖片向量、圖片與模型快取都先由 `src/build_deploy_bundle.py` 集中到 `src/deploy/bundle/`（不進 git），`Dockerfile` 只複製這個資料夾。bundle 裡不放 `key.env`、`logs/`、`knowledge/` 與文獻。
- bundle 也帶離線標註 `data/processed/annotations.jsonl` 的精簡版（2026-12-20 加入）：只留會被檢索到的圖，欄位只有圖說、物件類型、風格與信心、主視覺、描繪手法、印製方式與依據、字體、用途、有無圖像與版本資訊。氛圍、版面類的面向、模型回傳的完整標籤與用量都不帶。本機沒有標註檔時不帶，詳細卡的「AI 看圖標註」一段就不會出現。
- 規格 standard-3（2 vCPU、8 GiB，決策第 34 筆）；`enableInternet: true`（要連 Claude API）；閒置 30 分鐘後關機。
- API key 是 Worker secret，只在啟動容器時用 `start({ env })` 傳進去，不寫進映像檔。密碼閘門的三個 secret 不會傳進容器。
- 容器裡只載入模型的文字端（`EMBED_TEXT_ONLY=1`）：線上只需要把查詢句轉成向量，館藏圖片的向量是事先算好的。算出的查詢向量和完整模型完全相同（實測最大差異 0）。代價是容器裡不能算新圖片的向量，要做「上傳參考圖」時得拿掉這個設定。
- 套件：torch 用 CPU 版；transformers 固定 4.57.6（5.x 載不動 jina-clip-v2）。

**本機實測**（Apple M3 Pro，Docker 以模擬方式跑 linux/amd64，所以時間只能當參考）：

| 項目 | 結果 |
|---|---|
| bundle 大小 | 2.0 GB（資料 412 MB、模型 1,765 MB）；2,101 張圖 |
| 建映像檔 | 約 3.5–4 分鐘（其中安裝套件約 2 分 50 秒）；`docker images` 顯示 2.22 GB |
| 容器內磁碟占用 | `/app` 2.1 GB＋Python 套件 1.7 GB |
| Streamlit 可回應 | 啟動後 1.2 秒 |
| 第一位使用者開頁面到可用 | 約 24 秒（這時才載入模型） |
| 記憶體 | 啟動後 70 MiB；載入模型後穩定在 3.86 GiB；cgroup 記錄的高峰 6.71 GiB（含讀模型檔的檔案快取） |
| 沒有 API key 時送出訊息 | 頁面顯示「呼叫模型失敗」，沒有當掉 |
| 經 Worker 與密碼閘門（`wrangler dev`） | `test_gate.py` 26／26 通過，含登入後的 WebSocket 升級（HTTP 101） |
| 傳進容器的變數 | `ANTHROPIC_API_KEY`、`MAX_TURNS_PER_SESSION`、`MAX_TURNS_PER_DAY` 有傳到；閘門的三個 secret 沒有傳進去 |

**還沒測的**：
- 真的部署到 Cloudflare：帳號能不能用 standard-3、映像檔推送要多久、冷啟動時間、x86 上模型載入與查詢的實際速度。
- 容器裡用真的 API key 走完一輪對話（本機測試用的是假值，所以對話那一步是失敗的）。
- 從教室或手機網路連線的延遲。
- 每日用量上限的計數存在容器的暫時磁碟上，容器重啟後會歸零。

**部署步驟**（secret 的值都由使用者自己輸入）：

```bash
# 1. 在專案根目錄：重新打包（程式、提示或目錄有變動時都要做）
.venv/bin/python src/build_deploy_bundle.py

# 2. 到部署資料夾，設四個 secret（每個指令都會請你貼上值）
cd src/deploy
npx wrangler secret put ANTHROPIC_API_KEY
npx wrangler secret put ACCESS_PASSWORD      # 至少 8 個字元，不然閘門不放行
openssl rand -hex 32 | npx wrangler secret put COOKIE_SECRET   # 至少 32 個字元；用管線直接交給 wrangler，不經過複製貼上
npx wrangler secret put INVITE_TOKEN

# 3. 部署
source ../deploy_test/docker-env.sh
npx wrangler deploy
```

第一次執行 `wrangler secret put` 時 Worker 還不存在，wrangler 會問要不要先建立，回答要。

### 12.1 第一次部署（2026-12-20）

- 部署前檢查：`wrangler secret list` 列出四個必要的 secret 名稱；重新打包（含精簡版標註 2,101 筆）；本機開詳細卡確認畫面。
- `npx wrangler deploy` 成功，共 304 秒（其中上傳約 230 秒）。網址是 `https://poster-ref.<帳號子網域>.workers.dev`。
- 部署後沒有登入的請求（首頁、`/_stcore/health`、`/__gate/enter`、WebSocket 升級）全部回 HTTP 503 與「這個頁面還沒有設定通行密碼，暫時不開放」。這是閘門的保護：`ACCESS_PASSWORD` 少於 8 個字元，或 `COOKIE_SECRET` 少於 32 個字元時，一律不放行。哪一個太短從外面看不出來，要使用者重設。
- 重設 secret 會立即生效，不用重新部署。
- wrangler 提醒：設定檔沒有寫 `workers_dev` 與 `preview_urls`，兩者預設開啟。預覽網址走的是同一支 Worker，一樣會被閘門擋。
- 容器還沒有被叫醒過（要通過閘門的請求才會啟動它），所以 standard-3 能不能用、冷啟動多久，仍然未知。

### 12.2 縮短第一次開啟的等待（2026-12-20）

使用者第一次登入後體感等了 30–60 秒（那是部署後的第一次，還包含 Cloudflare 把映像檔搬到機器上的時間）。做了三項改動：

1. **容器一啟動就載入模型**。容器的進入點改成 `src/serve.py`：先開一條背景執行緒載入模型（`retrieval.get_shared()`），同時啟動 Streamlit。原本是第一位使用者開頁面才開始載入。本機（模擬 x86）量到容器啟動後 10.2 秒模型載入完成。
2. **等待頁**。容器還沒好的時候，開頁面的請求不再空等，Worker 先回一頁「館員正在開館」，每 3 秒自己重新整理，容器好了就直接進到介面。其他請求（例如 WebSocket）照舊等到容器好。
3. **閒置關機從 30 分鐘改成 2 小時**。醒著每小時約 0.08 美元（記憶體加磁碟；CPU 另依用量）。

本機測試（`src/deploy/test_start.py`，經 `wrangler dev`）：登入後第一次開首頁立刻得到等待頁；15.1 秒後換成介面；之後健康檢查 200、WebSocket 升級 101；容器醒著時再開是直接進介面。`test_gate.py` 仍是 26／26。

**還是會慢的情況**：重新部署後的第一次（要搬映像檔）、容器睡著後的第一次（要啟動容器並載入模型）。線上實際要幾秒還沒量到。

**demo 當天**：報告前 10 分鐘先登入，並把那個分頁開著；有分頁連著容器就不會睡。

### 12.3 線上確認（2026-12-20）

使用者登入線上的 `poster-ref` 後點起始句，回報館員可以正常回話。這表示整條路徑是通的：密碼閘門 → Worker → 容器（standard-3）→ 檢索 → Claude API（專用的 key）→ 逐字回到瀏覽器。

這是使用者的口頭回報，沒有留下線上的計時數字；冷啟動實際幾秒、給參考卡那一輪在線上要等多久，仍然沒有量。

### 12.4 對話紀錄與回饋（2026-12-20，本機測過，還沒部署）

- **存哪裡**：D1 資料庫 `poster-ref-logs`（2026-12-20 建立，區域 APAC），一張表 `events`：`id`、`received_at`（UTC）、`kind`（`turn`／`feedback`／`feedback_comment`）、`session`（隨機的對話編號）、`turn`、`payload`（JSON）。表在第一次寫入時自動建立。
- **怎麼寫進去**：容器裡的 `src/eventlog.py` 把每一筆 POST 到 `http://poster-ref-logs.internal/event`。這個主機名稱不存在於網路上；Durable Object 用 `container.interceptOutboundHttp()` 把容器對它的請求攔下來，交給同一支 Worker 裡的 `LogSink`（`WorkerEntrypoint`），由它寫進 D1。在背景送，失敗不影響對話，只在容器的標準輸出留一行（不含內容）。
- **怎麼讀出來**：`.venv/bin/python src/export_logs.py`（要先在終端機登入過 Cloudflare）。輸出到 `output/app_sessions/remote/events_<時間>.jsonl`，不進 git。沒有對外的匯出網址。
- **記什麼**：使用者輸入、館員回答、檢索輸入、候選 id、等待時間、用量、模型與提示版本；回饋的「有幫助／沒幫助」與補充文字。不記 IP、cookie 或帳號。
- **告知**：介面輸入欄下方固定顯示「這是課程專案的測試版，對話內容會被記錄下來用於改進，請不要輸入個人資料。」
- **本機實測**（`wrangler dev`）：從容器裡送出對話、回饋、補充文字各一筆，三筆都回應成功；`src/export_logs.py --local` 讀回 3 筆，內容相符。介面上的回饋按鈕在本機介面按過一輪，本機紀錄檔有對應的三筆。
- **踩到的兩個問題**：`this.ctx.exports.LogSink()` 要帶參數（`{ props: {} }`），不帶會丟錯；攔截只註冊在「啟動容器」那條路徑時，Worker 物件被重建後就沒有攔截了，所以改成物件每次重建都註冊一次。
- **還沒驗證**：線上的攔截與寫入（只在本機的模擬環境測過）。部署後要先送一輪對話，再用匯出程式確認資料庫裡有東西，才能把網址發出去。

### 12.5 只推程式層的部署（2026-12-20）

- **為什麼需要**：一般的 `Dockerfile` 把整個 bundle（約 2 GB）放在同一層，任何檔案有變就要整層重傳。2026-12-20 傍晚網路的上傳速度只有約 0.17 MB/s（下午是約 9 MB/s），照那個速度傳一次要三個多小時；有兩次部署因此卡在上傳，都中途停掉了。
- **做法**：`src/deploy/Dockerfile.code-only` 以「上一次已經成功推上去的映像檔」為底，只蓋掉 `src/`、`prompts/`、`.streamlit/` 與 `manifest.json`。`src/deploy/deploy_code_only.sh <底圖的 tag>` 會把底圖在本機標成 `poster-ref-base:code-only`、暫時把 `wrangler.jsonc` 的 dockerfile 換成薄層的版本、部署，結束時一定換回來。
- **實測**：以 14:42 建的那個映像檔為底，8 層顯示已存在、只推了 3 小層，整個部署 120 秒。
- **限制**：圖庫、目錄、色票、向量、標註、模型與 Python 套件都沿用底圖裡的；那些有變動時要用一般的 `Dockerfile` 完整部署，而且要在上傳夠快的網路做。每用一次薄層，映像檔就多幾層，偶爾做一次完整部署比較乾淨。
- **之後可以改的**：把一般的 `Dockerfile` 拆成「套件 → 模型 → 資料 → 程式」幾層，這樣只改程式時本來就只會傳最後一層。這要先完整重傳一次，等網路快的時候再做。

**這次部署（16:25）的內容**：館藏頁（瀑布流、篩選、拿這張問館員）、新的三句起始句、對話紀錄與回饋寫進 D1、告知文字、頁首的標誌。部署後從外面檢查：未登入時首頁與 `/_stcore/health` 回 401；直接對公開網址 POST `/event` 也回 401（紀錄的入口只在容器內部）；線上資料庫還沒有 `events` 表（還沒有人送過對話）。

### 12.6 部署後容器還是舊版（2026-12-20，已修）

- **現象**：16:25 部署成功（映像檔推上去了、Worker 也換了版本），但使用者 17:15 登入看到的還是舊介面（舊的三句起始句、沒有告知文字）。
- **原因**：部署只會換掉 Worker 的程式，不會動正在跑的容器。容器要閒置 2 小時才關機（12.3 為了省掉冷啟動而拉長的），在那之前 Worker 看到「容器在跑」就直接把請求轉過去，所以大家連到的都是用舊映像檔啟動的那一個。先前幾次部署沒遇到，是因為那時容器剛好是睡著的。
- **修法**（`worker/index.ts` 的 `replaceOutdatedContainer`）：啟動容器時，把用的映像檔記在 Durable Object 的儲存空間。部署後這個物件會被重建；重建後第一個請求進來時比對一次，和目前的映像檔不同（或沒有紀錄）就關掉舊容器，接著走原本「容器還沒醒」的流程：使用者先看到等待頁，十幾秒後換成新版。只改 Worker、沒換映像檔的部署不會重啟容器。
- **本機實測**（`wrangler dev`）：先用舊程式把容器叫醒，再換成新程式（Worker 自動重新載入、容器還在跑）→ 下一次開頁面先出現等待頁、容器的建立時間是新的；之後再開、以及閒置 45 秒後再開，都直接是介面，容器沒有再被重啟。`test_start.py` 通過，`test_gate.py` 26／26。
- **線上**：17:21 重新部署（映像檔已經在上面，只換 Worker，15 秒）。舊容器會在下一個登入的人開頁面時被換掉；這一步要有人登入才會發生，我沒辦法從外面觸發或確認。
- **代價**：換映像檔的部署會中斷當下正在進行的對話（頁面會重新連線，對話內容不見）。發給別人用之後，部署要挑沒人在用的時候。

### 12.7 分頁圖示（2026-12-20，本機測過，還沒部署）

- **現象**：線上的瀏覽器分頁只顯示一個字母，不是標誌 ※。
- **查到的事**：介面的圖示是 `st.set_page_config(page_icon=…)` 設的，Streamlit 的做法是頁面載入後用程式把圖示換掉；頁面原始碼裡寫的仍是 `./favicon.png`（Streamlit 自己的圖示）。線上未登入時 `/favicon.ico`、`/favicon.png`、`/apple-touch-icon.png` 都回 401（被密碼閘門擋下）。
- **判斷**（沒辦法在使用者的瀏覽器裡直接證實）：Safari 不認載入後才換上的圖示，自己另外去抓圖示檔時又沒有帶 cookie，拿到 401，所以退回顯示字母。
- **修法**：`src/build_favicon.py` 把標誌畫成 PNG 寫進 `worker/favicon.ts`；Worker 在閘門前面對上述幾個路徑直接回這張圖（只接受 GET／HEAD，快取 1 小時）。密碼頁與等待頁的 `<head>` 加上圖示連結，密碼頁的內容安全設定加 `img-src 'self'`。畫圖的程式搬到 `src/icon.py`，介面與 Worker 用同一份。
- **本機實測**（`wrangler dev`）：四個圖示路徑未登入回 200、`image/png`、內容和產生的檔案相同；`/`、`/favicon.svg`、`/_stcore/health`、`/favicon.png/x` 未登入仍回 401，對 `/favicon.png` 用 POST 也回 401；`test_gate.py` 26／26，`test_start.py` 通過。本機介面改用 `src/icon.py` 後正常開啟。
- **部署時注意**：`src/app.py` 有改、多了 `src/icon.py`，要先重新打包；映像檔會換，容器會重啟一次（12.6）。瀏覽器對圖示的快取很久，部署後可能要關掉分頁重開、或過一陣子才會換。

**12.4 與 12.6 的線上驗證（2026-12-20 17:41）**：使用者登入線上版，看到的是新版（表示舊容器在登入時被換掉了）。送了 3 輪對話、按了一次回饋並補了一句話之後，`src/export_logs.py` 從線上資料庫抓回 5 筆：`turn` 3 筆、`feedback` 1 筆、`feedback_comment` 1 筆，同一個對話編號；`turn` 的內容有使用者輸入、回答、檢索輸入、候選 id、等待時間、用量、模型與提示版本。回饋是在最後一輪對話的 8 分半之後才送的，照樣寫得進去，表示頁面開著但沒有新請求的這段時間，攔截沒有斷。本機另外測了「沒有任何連線、閒置 15／45／100 秒後從容器送紀錄」，三次都成功。

**12.7 已部署（2026-12-20 17:46）**：重新打包後用 `deploy_code_only.sh` 部署，9 層已存在、2 層新推，43 秒。部署後從外面（未登入）檢查：`/favicon.ico`、`/favicon.png`、`/apple-touch-icon.png` 回 200、`image/png`、內容和產生的檔案相同；`/`、`/_stcore/health`、`/favicon.svg`、`/event` 仍回 401，對 `/favicon.png` 用 POST 也回 401；密碼頁的原始碼有圖示連結；專屬連結頁回 200。分頁上實際有沒有換成標誌，要由使用者在瀏覽器裡看。

**2026-12-20 19:20 部署（版面調整）**：對話欄改成自動填滿輸入區以外的空間、館藏欄高度改為「視窗減 268 像素」、操作提示與告知文字收進送出鈕左邊同一格（`src/ui/app.css`、`src/app.py`）。部署前查資料庫，最後一筆紀錄是 81 分鐘前。`deploy_code_only.sh` 推了 2 層，29 秒。部署後從外面檢查：首頁與健康檢查回 401、圖示回 200、專屬連結頁回 200。登入後的畫面由使用者確認。

**2026-12-21 01:17 部署（專屬連結記 7 天）**：閘門把兩條路的期限分開，打密碼進來的維持 12 小時，從專屬連結進來的 7 天（`INVITE_TTL_SECONDS`）。本機 `test_gate.py` 28／28。部署前查資料庫，最後一筆紀錄是 100 分鐘前。沒有重新打包，用 `deploy_code_only.sh` 部署：各層都是快取、映像檔已在遠端（沒有推任何一層），只上傳 Worker，約 6 秒。部署後從外面（未登入）檢查：首頁與健康檢查回 401、圖示回 200、專屬連結頁回 200 且寫著「7 天內不必再點連結」、密碼頁仍寫 12 小時。線上實際發出的 cookie 期限沒有驗（我沒有通行碼）；映像檔沒變，照設計容器不會被換掉，但沒有登入確認。

### 12.8 同時使用實測（2026-12-20 23:32）

使用者登入線上版後開多個分頁，幾乎同時各點一句起始句；之後用 `src/export_logs.py` 抓回紀錄來算。基準是當天稍早的 13 輪（最多只有 2 輪同時進行）。

| 項目 | 基準（13 輪） | 同時送出（9 輪） |
|---|---|---|
| 送出的節奏 | 零散 | 17 秒內 9 輪；同一時刻最多 8 輪在進行 |
| 出錯 | 0 | 0（沒有「呼叫模型失敗」，也沒有被 Claude API 限速的跡象） |
| 有檢索的第一輪，整輪等待 | 平均 26.3 秒（5 輪） | 平均 27.3 秒（8 輪），最長 31.3 秒 |
| 第一個字出現 | 中位 18.1 秒 | 中位約 20 秒 |
| 每次檢索 | 中位 2.7 秒 | 中位 4.1 秒，最長 5.5 秒 |
| 這 17 秒送出的量 | — | 輸入合計約 10.3 萬 token、輸出約 1.5 萬 token、約 17 次 API 請求 |

- 9 輪裡有 1 輪模型沒有檢索、直接回問（2.8 秒），所以有檢索的是 8 輪。使用者說開了 10 個分頁，資料庫裡這一波是 9 場。
- 檢索變慢約 1.5 倍，是容器的 2 vCPU 被多人同時用到；但檢索只占整輪的一成多，整輪只多約 1 秒。
- 同一場對話聊到第 7 輪時，一輪的輸入合計 8.3 萬 token（第 1 輪約 1.25 萬，每多一輪約多 1.3 萬到 1.4 萬）；等待時間沒有跟著變長（第 7 輪 25.8 秒）。7 輪累計約 32 萬輸入 token。
- **沒有量到的**：超過 9 人同時送出；同樣的節奏持續好幾分鐘；容器的 CPU 與記憶體用量（要看 Cloudflare 後台 Containers 的圖表）；多人同時登入（這次是同一個瀏覽器的分頁，共用同一份通行紀錄，沒有經過登入次數限制）。

**容器的用量圖（使用者 2026-12-20 23:40 左右貼的後台截圖，Containers 頁、最近 24 小時；數字是從圖上讀的，只能當大約值）**：

| 項目 | 讀到的數字 | 上限 |
|---|---|---|
| 記憶體 | 平時約 5.3–5.9 GiB；有兩次尖峰約 7.2–7.3 GiB，時間對得上當天換容器的部署（重新載入模型）；同時送出那一波把它從約 5.4 推到約 6.4 GiB | 8 GiB |
| CPU | 中位 0.22%，P99 17.9%；同時送出那一波的尖峰約 88% | 2 vCPU |
| 網路 | 尖峰約 140 Kbps | — |
| 磁碟 | 2.71 GB | 16 GB |

- CPU 尖峰接近滿載，和 12.8 量到的「檢索慢 1.5 倍」一致：同時送出的人再多，檢索會排隊，等待變長，但不會出錯。
- 記憶體是唯一「超過就整個容器被終止」的項目。圖上的數字比本機量到的程序用量（模型載入後穩定 3.86 GiB）高出 1.5–2 GiB，推測是把檔案快取也算進去了（快取在需要時會被系統收回）；這一點沒有在 Cloudflare 上驗證。同時送出時多出的約 1 GiB 裡，有多少是收得回的快取、有多少是每個連線真的占住的，從這張圖分不出來。
