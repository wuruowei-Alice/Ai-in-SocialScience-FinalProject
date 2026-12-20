# 設計參考館員

幫不熟設計語彙的人找海報參考的對話式助理。AISS115「AI 的社會科學應用」期末專案（國立臺灣大學，2026 秋）。

你用自己的話說想做什麼樣的海報，館員會先問清楚需求，再從兩千多張開放授權的博物館海報裡找出範例，整理成一張參考卡：這種做法叫什麼名字、白話怎麼說、有哪些設計特徵、可以試哪些字型與版面、用什麼詞去搜尋、還可以去哪些網站找。

![設計參考館員的介面：左欄是找到的館藏海報，右欄是對話](docs/images/interface.jpg)

<sub>畫面中的兩張海報來自 Rijksmuseum，授權為 Public Domain Mark 1.0（`rijks:RP-P-OB-20.407`、`rijks:RP-P-RMA4900`）。</sub>

## 它能做什麼

| 情境 | 使用者說 | 館員做什麼 |
|---|---|---|
| 模糊的需求 | 「我要做一張系上講座海報，想要有質感但不要太嚴肅」 | 先問會印出來還是放螢幕、字多不多；資訊夠了就找圖，給一張有 4–6 個範例的參考卡 |
| 像這張，但…… | 在某張範例下按「像這張，但……」，輸入「暖一點」 | 以那張圖為基準，往指定的方向再找一批，並說明每張差在哪裡 |
| 去哪裡找 | 「我想看更多現代的中文海報，去哪裡找？」 | 圖庫裡沒有的東西不硬找，改推薦適合的網站與搜尋詞 |
| 自己逛館藏 | 切到「館藏」分頁，依來源、年代、風格、色調篩選 | 不經過館員，直接看圖；看到喜歡的可以按「拿這張問館員」，帶著那張圖回到對話 |

左欄的每張圖都可以點開詳細卡，裡面有作者、年代、典藏館、授權、色票、原站連結，以及館員選這張的理由。

館員不做的事：不代為生成海報，不判斷某張圖能不能商用（只顯示授權，請使用者看原站的條款）。完整的服務設計在 [`docs/service-design.md`](docs/service-design.md)。

## 怎麼運作

**事先準備（做一次）**

1. 從 9 個開放來源抓海報的資料，只下載授權允許的圖片，整理成一份統一目錄。
2. 人工排除不是海報的東西，標出跨來源重複的作品。
3. 為每張圖算出 5 個主色（色票）。
4. 用圖文嵌入模型把每張圖變成一個向量，之後才能「用一句話找圖」。
5. 讓 Claude 看每張圖，從固定的清單裡選風格、主視覺、描繪手法等標籤，並寫幾句圖說。

**每次提問**

1. 使用者的話送給 Claude。資訊不夠時它會追問，夠了就呼叫檢索工具，同時給一句使用者的原話和一句自己寫的英文檢索句。
2. 兩句話各自變成向量、合在一起，和圖庫的向量比對，取出最接近的 10 張。
3. 這 10 張的資料與縮圖回給 Claude，它挑出 4–6 張，寫成參考卡。
4. 介面左欄的作者、授權、連結與色票直接取自目錄，不經過模型，所以不會被寫錯。

| 用途 | 模型 | 說明 |
|---|---|---|
| 對話 | Claude Opus 5.5 | 目前的預設值，可以用參數切換；三個模型的小規模比較見 `output/chat_system_v1/` |
| 看圖標註 | Claude Sonnet 5.5 | 決策第 28 筆 |
| 圖文嵌入 | jina-clip-v2 | 開源模型，跑在自己的機器或容器裡；決策第 20 筆 |

為什麼檢索要另外寫一句英文：嵌入模型對中文的設計術語（例如「包浩斯」）反應不好，實測加上英文檢索句之後比較穩（決策第 22 筆，紀錄在 `output/rewrite_v0/`）。

## 資料與授權

圖庫來自 9 個開放來源。每個來源都只下載授權允許的圖片；其餘的作品只在目錄裡留連結，不下載、不顯示。

| 來源 | 目錄筆數 | 已下載的圖 | 已下載圖片的授權 |
|---|---:|---:|---|
| Rijksmuseum | 1,200 | 600 | Public Domain Mark |
| The Metropolitan Museum of Art | 1,495 | 61 | CC0 |
| Smithsonian | 135 | 133 | CC0 |
| Europeana | 5,825 | 200 | CC0、Public Domain Mark、CC BY |
| Japan Search | 4,771 | 55 | CC BY、CC0、Public Domain Mark |
| Wikimedia Commons | 1,934 | 300 | 公有領域、CC0、CC BY |
| Library of Congress | 168 | 148 | Free to Use（無已知的出版限制） |
| Wellcome Collection | 335 | 327 | Public Domain Mark、CC BY 4.0 |
| Paris Musées | 7,008 | 300 | CC0 |
| 合計 | 22,871 | 2,124 | |

- 扣掉重複與人工排除的項目後，實際會被檢索到的是 **2,101 張**。
- 各來源的網址、取得方式與日期記在 [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)。
- 圖片與目錄不放在這個 repo 裡，要用程式重新抓。
- 嵌入模型 jina-clip-v2 的授權是 CC BY-NC 4.0（非商業），這個專案是課堂用途。

## 自己跑起來

需要 Python 3.12 與一把 Claude API key。部署另外需要 Docker、Node 和 Cloudflare 帳號。

```bash
git clone https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject.git
cd Ai-in-SocialScience-FinalProject
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-app.txt
cp key.env.example key.env   # 再填入自己的 key；key.env 不會進 git
```

這個 repo 只有程式，沒有圖庫。要讓館員真的能找圖，得照順序把資料做出來：

| 步驟 | 程式 | 產生什麼 |
|---|---|---|
| 1. 抓圖 | `src/fetch_*.py`（9 支） | 各來源的資料與圖片 |
| 2. 統一目錄 | `src/build_catalog.py` | `data/processed/catalog.jsonl` |
| 3. 色票 | `src/extract_palette.py` | `data/processed/palette.jsonl` |
| 4. 圖片向量 | `src/build_embeddings.py` | `data/processed/embeddings/` |
| 5. 看圖標註 | `src/annotate_catalog.py` | `data/processed/annotations.jsonl` |
| 6. 開介面 | `streamlit run src/app.py` | 本機的 chatbot |

每一步的完整指令、要哪些 key、要等多久，寫在 [`docs/REBUILD.md`](docs/REBUILD.md)。第 5 步在公開的 repo 裡無法直接執行，原因見下面的「限制」。

## 部署

線上版跑在 Cloudflare Containers：請求先到一支 Worker，通過密碼閘門之後，才轉進容器裡的 Streamlit。

- **密碼閘門**：沒有通行密碼或專屬連結的人只會看到密碼頁，容器不會被叫醒。
- **用量上限**：每場對話 12 輪、全站每天 400 輪。
- **API key**：只存成 Cloudflare 的 secret，容器啟動時才傳進去，不寫進映像檔，也不在這個 repo 裡。
- **紀錄**：每一輪對話與使用者的回饋會存進 Cloudflare 的資料庫，用來改進服務；介面上有告知，不記 IP 或帳號。資料庫只有專案的 Cloudflare 帳號讀得到。
- **容器**：2 vCPU、8 GiB。程式、圖庫、向量與模型都打包在映像檔裡，執行時不再下載任何東西。閒置 2 小時後自動關機。

線上的網址沒有公開。設定檔在 [`src/deploy/`](src/deploy/)，做法、實測數字與部署步驟在 [`docs/deployment-cloudflare.md`](docs/deployment-cloudflare.md) 第 12 節。

## 限制

- **圖庫多是歷史作品。** 來源是博物館與圖書館的典藏，以十九到二十世紀的歐美海報為主，其中約三成來自 Rijksmuseum。範例是用來看懂一種設計做法長什麼樣子，不代表當代的樣貌，也不是讓人照抄。
- **標註是模型看圖標的，可能有錯。** 介面上有標明。同一張圖重跑，「版面」這一類的標籤不穩定，所以沒有拿來當篩選條件。
- **要等。** 給一張參考卡，在本機實測約 22–27 秒；找到的圖大約 3 秒就會先顯示。
- **評估的規模很小。** 檢索與模型的比較各只用了十來個題目，好壞是一個人看圖判斷的，沒有標準答案。
- **無法完全重現。** 標籤清單與語彙表（`knowledge/`）以及文獻筆記含有取自書籍的詞表與改寫摘要，只留在作者本機，沒有公開；公開的只有書目清單 [`docs/REFERENCES.md`](docs/REFERENCES.md)。所以別人拿這個 repo 可以重建圖庫、色票與向量，但做不出同一份標註。
- **系統提示裡的語彙表與網站指南是測試用的節錄**，不是完整版。
- **還沒做的**：上傳自己的參考圖、用標籤篩選檢索結果。

## 文件

| 文件 | 內容 |
|---|---|
| [`docs/service-design.md`](docs/service-design.md) | 服務設計：參考卡、設計語彙的三級具體度、追問順序、情境、介面版面原則 |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | 設計決策紀錄，只追加不修改 |
| [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) | 資料來源與授權 |
| [`docs/REBUILD.md`](docs/REBUILD.md) | 從頭重建圖庫、色票、向量與標註的指令 |
| [`docs/deployment-cloudflare.md`](docs/deployment-cloudflare.md) | 部署方式、費用、實測紀錄 |
| [`docs/visual-language.md`](docs/visual-language.md) | 介面的視覺語彙（實作在 `src/ui/theme.css`） |
| [`docs/REFERENCES.md`](docs/REFERENCES.md) | 參考文獻，依「讀過原文／書目已確認／只見二手引述」分級 |
| [`docs/related-work.md`](docs/related-work.md)、[`docs/scoping-feasibility.md`](docs/scoping-feasibility.md) | 相關研究、前期的可行性評估 |
| [`docs/diagrams/`](docs/diagrams/) | 系統圖（2026-12-14 的設計稿，部分細節之後有改）、進入展示頁的使用經驗地圖 |
| [`LOG.md`](LOG.md) | 工作日誌：每一輪做了什麼、哪裡失敗 |

## 專案結構

```
.
├── src/                 程式
│   ├── fetch_*.py         抓各來源的海報
│   ├── build_catalog.py   統一目錄；build_viewer.py 產生本機的圖庫檢視頁
│   ├── extract_palette.py、build_embeddings.py、annotate_catalog.py   色票、向量、標註
│   ├── retrieval.py       檢索
│   ├── chatbot.py         對話後端（系統提示＋檢索工具＋對話迴圈）
│   ├── app.py、ui/        Streamlit 介面與樣式
│   ├── deploy/            正式部署的設定；deploy_test/ 是先前的最小測試
│   └── *_trial.py、model_compare.py   各種小規模試驗
├── prompts/             系統提示與標註提示，每一版另存，不覆蓋
├── tests/               測試題與情境腳本
├── curation/            人工整理的清單（要排除的項目）
├── output/              試驗與測試的結果，依版本與時間分資料夾
├── docs/                設計文件
├── data/                圖庫、目錄、向量、標註（不進 git）
├── knowledge/           標籤清單與語彙表（只在本機，不進 git）
├── LOG.md               工作日誌
└── CLAUDE.md            給 AI 助理的工作規則
```

## 關於這個專案

- 程式與文件是作者與 Claude Code 協作完成的。每一輪做了什麼記在 [`LOG.md`](LOG.md)，設計上的決定記在 [`docs/DECISIONS.md`](docs/DECISIONS.md)。
- 這個 repo 目前沒有附 LICENSE 檔。圖庫裡各件作品的授權以原典藏機構的頁面為準。

**協作規則**

- API key 只放在 `key.env`；線上的密碼與金鑰只用 `wrangler secret put` 設定。都不寫進程式，也不 commit。
- `data/raw/` 的原始資料不修改；整理後的結果輸出到 `data/processed/`。
- 系統提示與輸出結果都另存新版本，不覆蓋舊版。
- 取得新資料時，在 `docs/DATA_SOURCES.md` 記下來源與授權。
- 重要的設計決定記在 `docs/DECISIONS.md`。
