# 從頭重建：圖庫、色票、向量與標註

圖片、目錄、向量和標註都不進 git（檔案大，而且各有授權）。這份文件列出把它們重新產生出來的指令，依執行順序排列。

- 所有指令都在專案根目錄執行，並且已經照 [README](../README.md) 裝好套件。
- 每支程式開頭的說明文字有更完整的參數與注意事項。
- `data/raw/` 是原始資料，程式只會新增，不會修改已經抓下來的檔案；整理後的結果寫到 `data/processed/`。
- 各來源的網址、授權與取得日期記在 [`DATA_SOURCES.md`](DATA_SOURCES.md)。

## 0. API key

把 `key.env.example` 複製成 `key.env`，填入用得到的那幾行。用下面的指令確認 key 能用（只回報成功或失敗，不會印出 key）：

```bash
.venv/bin/python src/check_keys.py
```

| 來源 | 需要 key 嗎 |
|---|---|
| Rijksmuseum、The Met、Japan Search、Wikimedia Commons、Library of Congress、Wellcome Collection | 不用 |
| Smithsonian | 要（`SMITHSONIAN_API_KEY`，api.data.gov 免費申請） |
| Europeana | 要（`EUROPEANA_API_KEY`，免費申請） |
| Paris Musées | 要（`PARISMUSEES_TOKEN`，免費註冊） |
| Claude API（標註與對話） | 要（`ANTHROPIC_API_KEY`），或在終端機執行 `ant auth login` |

## 1. 抓各來源的海報

每個來源都分成幾步：先抓清單或詮釋資料，再整理成統一格式，最後只下載授權允許的圖片（縮到長邊 1024 像素）。授權不在允許範圍的作品只留連結，不下載圖片。

**Rijksmuseum**

```bash
python3 -u src/fetch_rijksmuseum.py ids
python3 -u src/fetch_rijksmuseum.py objects --limit 1200
python3 src/fetch_rijksmuseum.py parse
python3 -u src/fetch_rijksmuseum.py images --max 600
```

**The Met**：先手動下載官方的 CSV（約 341 MB，走 GitHub LFS，可能要一兩個小時；`-C -` 可以斷點續傳）。

```bash
curl -L -C - -o data/raw/met/MetObjects_$(date +%Y%m%d).csv https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv
python3 src/fetch_met.py csv
python3 -u src/fetch_met.py objects
python3 src/fetch_met.py parse
python3 -u src/fetch_met.py images --max 300
```

**Smithsonian**

```bash
.venv/bin/python src/fetch_smithsonian.py search
.venv/bin/python src/fetch_smithsonian.py parse
.venv/bin/python src/fetch_smithsonian.py images --max 300
```

**Europeana**

```bash
.venv/bin/python src/fetch_europeana.py search
.venv/bin/python src/fetch_europeana.py parse
.venv/bin/python src/fetch_europeana.py images --max 200
```

**Japan Search**

```bash
.venv/bin/python src/fetch_japansearch.py search
.venv/bin/python src/fetch_japansearch.py search-type
.venv/bin/python src/fetch_japansearch.py parse
.venv/bin/python src/fetch_japansearch.py images
```

**Wikimedia Commons**

```bash
python3 src/fetch_commons.py pages
python3 src/fetch_commons.py parse
python3 src/fetch_commons.py images --max 300
```

**Library of Congress**

```bash
python3 src/fetch_loc.py meta
python3 src/fetch_loc.py parse
python3 src/fetch_loc.py images
```

**Wellcome Collection**

```bash
python3 src/fetch_wellcome.py works
python3 src/fetch_wellcome.py parse
python3 src/fetch_wellcome.py images
```

**Paris Musées**：原圖每張二十幾 MB，300 張要抓好幾個小時。

```bash
python3 src/fetch_parismusees.py nodes
python3 src/fetch_parismusees.py parse
python3 src/fetch_parismusees.py images --max 300
```

## 2. 統一目錄與檢視頁

```bash
python3 src/build_catalog.py
python3 src/build_viewer.py
```

- `data/processed/catalog.jsonl` 是跨來源的統一目錄，ID 是「來源代號:館藏號」。同一件作品出現在兩個來源時會標成重複，不刪資料。
- `data/processed/viewer.html` 是本機的圖庫檢視頁，用瀏覽器打開就能瀏覽和篩選。
- `build_catalog.py` 會讀 [`curation/excluded_items.csv`](../curation/excluded_items.csv)：列在裡面的項目（例如不是海報的實物照片）仍留在目錄，但標上 `excluded`，之後的檢索、標註與檢視頁都會跳過。

要找出可能不是海報的圖，可以在第 4 步之後執行下面的指令。它用圖片向量猜，產生一頁讓人勾選；勾完把 ID 加進排除清單，再重建目錄。分數只能排出先看哪些，不能直接拿來自動排除。

```bash
.venv/bin/python src/find_non_posters.py
```

## 3. 色票

為每張已下載的圖算出 5 個主色、底色的位置，以及暖色與冷色調的判斷。純本機計算，整個圖庫只要幾秒。

```bash
.venv/bin/python src/extract_palette.py
```

輸出 `data/processed/palette.jsonl` 與兩頁檢查頁。

## 4. 圖片向量

先裝嵌入用的套件（含 PyTorch），再把每張圖算成一個向量。第一次執行會從 Hugging Face 下載 jina-clip-v2 的權重（約 1.7 GB）。在 M3 Pro 上 2,124 張約 14 分鐘。

```bash
pip install -r requirements-embed.txt
.venv/bin/python src/build_embeddings.py
```

輸出在 `data/processed/embeddings/jina-clip-v2/`。想看找圖的效果：

```bash
.venv/bin/python src/search_trial.py
```

## 5. 看圖標註

讓 Claude 看每張圖，從固定的標籤清單裡選風格、主視覺、描繪手法等，並寫兩到三句圖說。

```bash
.venv/bin/python src/annotate_catalog.py
```

- **這一步在公開的 repo 裡無法直接執行。** 它需要 `knowledge/labels_v3.json`（標籤清單），而這份清單含有取自書籍的詞表與改寫摘要，只留在作者本機（見 [`DECISIONS.md`](DECISIONS.md) 第 19 筆）。提示在 `prompts/annotate_v5.md`，公開版的書目在 [`REFERENCES.md`](REFERENCES.md)。
- 會花 API 費用。2026-12-20 用 Claude Sonnet 5.5 標 2,104 張，程式估計約 16 美元。
- 可以中斷後重跑，已經標好的會跳過；估計費用超過上限或連續失敗時會自己停。
- 沒有標註也能跑檢索與介面，只是詳細卡不會有「AI 看圖標註」那一段。

## 6. 開啟介面

```bash
pip install -r requirements-app.txt
streamlit run src/app.py --server.address 127.0.0.1
```

不開介面、只在終端機對話，或照 demo 情境跑一輪並存下紀錄：

```bash
.venv/bin/python src/chatbot.py
.venv/bin/python src/chatbot.py --script tests/chat/scenarios_v0.json
```

## 7. 部署

見 [`deployment-cloudflare.md`](deployment-cloudflare.md) 第 12 節。
