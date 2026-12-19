# 對話式視覺參考檢索助理（Conversational Visual Reference Retrieval Assistant）

AISS115「AI 的社會科學應用」期末專案（國立臺灣大學，2026 秋）。

使用者用自然語言（可附參考圖）描述想找的視覺素材，chatbot 透過多輪追問、比較、修正，逐步找到合適的圖片或參考。

> 狀態：構想階段。服務對象、圖庫來源、系統架構尚未定案，決策紀錄見 [`docs/DECISIONS.md`](docs/DECISIONS.md)。

## 專案結構

```
.
├── src/              程式（chatbot 後端、檢索、介面）
│   └── deploy_test/  最小部署測試：Cloudflare Worker＋容器裡的 Streamlit，Worker 入口有密碼閘門
├── prompts/          系統提示，每一版另存 system_v0.md、system_v1.md…
├── knowledge/        （只在本機，不進 git）手寫知識庫：標籤清單 labels_v0.json、語彙表 vocabulary_v0.md（由 src/render_vocabulary.py 產生）
├── tests/            測試題
├── data/
│   ├── raw/          原始資料（不進 git，放進來後不修改）
│   └── processed/    整理後資料、嵌入向量、索引（不進 git）
├── output/           測試與分析結果，每版另存 v1/、v2/…；採用版放 final/
├── slides/           期末簡報素材
├── docs/             設計文件、相關研究（docs/course/ 課程資料、docs/literature/ 文獻原文與筆記、docs/annotation-references.md 只在本機，不進 git；公開的書目清單是 docs/REFERENCES.md）
│   ├── diagrams/         系統架構與流程圖（system-overview.html；access-journey.html 是進入展示頁的使用經驗地圖；用瀏覽器開啟）
│   ├── service-design.md 服務設計（參考卡、設計語彙分級、追問、情境）
│   ├── deployment-cloudflare.md  部署方式（Cloudflare Containers＋Quick Tunnel 備案）
│   ├── visual-language.md  視覺語彙（米白平紙、冷灰色塊、襯線＋打字機體、點線裝飾；實作在 src/ui/theme.css）
│   ├── DECISIONS.md      設計決策紀錄
│   └── DATA_SOURCES.md   資料來源與授權
├── archive/          不再使用但保留的舊檔
├── logs/             prompt 紀錄（hook 自動寫入，不進 git）
├── LOG.md            工作日誌
├── CLAUDE.md         AI 助理的工作規則
└── key.env.example   API key 範本
```

## 開始使用

```bash
git clone https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject.git
cd Ai-in-SocialScience-FinalProject
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# 要算圖片向量或試找圖時再裝（含 PyTorch，較大）
pip install -r requirements-embed.txt
cp key.env.example key.env   # 再填入自己的 API key；key.env 不會進 git
```

## 重建圖庫

圖片與資料不進 git，用下面的指令重新產生（Rijksmuseum 免 key，全部跑完約數小時）：

```bash
python3 -u src/fetch_rijksmuseum.py ids
```

```bash
python3 -u src/fetch_rijksmuseum.py objects --limit 1200
```

```bash
python3 src/fetch_rijksmuseum.py parse
```

```bash
python3 -u src/fetch_rijksmuseum.py images --max 600
```

The Met 先手動下載官方 CSV（約 341 MB，GitHub LFS 很慢，可能要 1–2 小時；`-C -` 可斷點續傳）：

```bash
curl -L -C - -o data/raw/met/MetObjects_$(date +%Y%m%d).csv https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv
```

```bash
python3 src/fetch_met.py csv
```

```bash
python3 -u src/fetch_met.py objects
```

```bash
python3 src/fetch_met.py parse
```

```bash
python3 -u src/fetch_met.py images
```

```bash
python3 src/build_catalog.py
```

```bash
python3 src/build_viewer.py
```

最後一步產生 `data/processed/viewer.html`，用瀏覽器直接打開就能瀏覽、篩選整個圖庫。

## 部署測試與密碼閘門

`src/deploy_test/` 是最小部署測試：請求先到 Cloudflare Worker，再由 Durable Object 轉進容器裡的 Streamlit。Worker 入口有一道密碼閘門（`worker/gate.ts`）：沒有輸入通行密碼、也沒有專屬連結的人只會看到密碼頁，容器不會被叫醒。各種進入途徑會看到什麼，畫在 [`docs/diagrams/access-journey.html`](docs/diagrams/access-journey.html)。目前只在本機測過，還沒部署到線上。做法、使用流程與實測紀錄見 [`docs/deployment-cloudflare.md`](docs/deployment-cloudflare.md) 第 10、11 節。

本機執行需要 Docker 與 Node。在 `src/deploy_test/` 建立 `.dev.vars`（不會進 git），放三行：`ACCESS_PASSWORD="自己設的通行密碼（至少 8 個字元）"`、`COOKIE_SECRET="至少 32 個字元的隨機字串"`、`INVITE_TOKEN="至少 24 個英數字的隨機字串"`，然後：

```bash
cd src/deploy_test
npm install
npx wrangler dev
```

另開一個終端機，在專案根目錄測試閘門：

```bash
python3 src/deploy_test/test_gate.py --base http://127.0.0.1:8787
```

## 協作規則

- API key 只放在 `key.env`，不寫進程式、不 commit。密碼閘門的通行密碼與簽章金鑰同理：本機放 `src/deploy_test/.dev.vars`，線上用 `wrangler secret put`。
- `data/raw/` 的原始資料不修改；處理結果輸出到 `data/processed/`。
- 系統提示與輸出結果都另存新版本，不覆蓋舊版。
- 取得新資料時，在 `docs/DATA_SOURCES.md` 記下來源與授權。
- 重要的設計決定記在 `docs/DECISIONS.md`。
