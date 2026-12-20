# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概況

AISS115「AI 的社會科學應用」期末專案：**對話式視覺參考檢索助理**（conversational visual reference retrieval assistant）。使用者用自然語言（可附參考圖）描述想找的視覺素材，chatbot 透過多輪追問、比較、修正，逐步找到合適的圖片或參考。

- 期末報告：2026-12-21（W16）。簡報 5 張、少於 3 分鐘；demo 少於 2 分鐘。完整要求見 `docs/AISS115-期末chatbot-交接文件.md` 第 2 節。
- 已決定：服務對象（不熟設計語彙的視覺製作者）、範圍（只做海報）、服務設計（見 `docs/service-design.md`）、demo 方式（Cloudflare Containers 為主、Quick Tunnel 備案，見 `docs/deployment-cloudflare.md`）、公開網址用密碼閘門保護（Worker 入口檢查通行密碼，2026-12-19 本機測試通過、**還沒部署到線上**，見同一份文件第 11 節）。圖庫來源（9 個開放來源，`docs/DECISIONS.md` 第 14–17 筆）與嵌入模型（jina-clip-v2，第 20 筆）已決定。對話與標註各用哪個 Claude 模型還沒決定；決定後記進 `docs/DECISIONS.md`，並更新本節。
- **服務設計的主文件是 `docs/service-design.md`**（參考卡、三級設計語彙、追問順序、情境、demo 腳本、邊界）。
- 服務要素、各參考網站能否當資料、開放圖庫、技術選擇與服務對象候選見 `docs/scoping-feasibility.md`（2026-12-14 查證）。
- 相關研究與案例見 `docs/related-work.md`；課綱全文見 `docs/course/syllabus.md`（很長，用 grep 找需要的段落，不要整份讀進來；只在本機，不進 git）。

## 資料夾用途

| 路徑 | 用途 |
|---|---|
| `src/` | 所有程式（chatbot 後端、檢索、介面、測試腳本）。不要只在對話中跑一次性程式碼，要留在這裡 |
| `src/deploy_test/` | 最小部署測試：Worker（`worker/index.ts`）→ Durable Object → 容器裡的 Streamlit（`app.py`、`Dockerfile`）。`worker/gate.ts` 是密碼閘門（密碼頁、給指定對象免打密碼的專屬連結 `/__gate/enter#<通行碼>`、簽章 cookie、登入次數限制），`test_gate.py` 是它的本機測試。**跑 Docker 或 wrangler 指令前先 `source src/deploy_test/docker-env.sh`**。`.dev.vars` 放本機測試用的密碼、金鑰與專屬連結通行碼，不進 git，規則同 `key.env`（不可讀出、印出或寫進別的檔案）。`wrangler deploy`、`wrangler login`、`wrangler secret put` 要使用者同意或親自執行。做法與實測紀錄見 `docs/deployment-cloudflare.md` 第 10、11 節 |
| `prompts/` | 系統提示，每一版另存 `system_v0.md`、`system_v1.md`…（見「版本規則」） |
| `src/chatbot.py` | chatbot 後端：系統提示＋檢索工具（`search_references`，呼叫 `src/retrieval.py`）＋對話迴圈，回答用串流。`ChatSession.send()` 逐一吐出事件（文字、檢索、候選、結束），介面與測試都從這裡取用；每輪紀錄含 `prompt_version`、模型、檢索輸入、候選 id、等待時間與用量。預設系統提示 `system_v2`（作者、連結、色碼交給介面顯示，回答裡不重複；`system_v1` 會把這些寫在回答裡，適合只用終端機時）、模型 `claude-opus-5-5`（effort low；對話模型尚未決定，用 `--model` 換）。`--script tests/chat/scenarios_v0.json` 照 demo 情境跑，結果在 `output/chat_system_<版本>/<時間>/`；不加參數是終端機對話 |
| `src/app.py` | chatbot 介面（Streamlit）。上方可切換「館員」（對話）與「館藏」（自己逛圖庫：篩選、瀑布流排列、底部「再看更多」、點圖開詳細卡、「拿這張問館員」把圖與資料附給模型；不呼叫模型）。版面原則在 `docs/service-design.md` 第 7 節：左欄館藏、右欄對話、中間留白分隔；回答裡提到的作品只要圖庫有圖就在左欄放出來。樣式是 `src/ui/theme.css` 加上 `src/ui/app.css`（Streamlit 對應規則），底色設定在 `.streamlit/config.toml`。在專案根目錄執行 `.venv/bin/streamlit run src/app.py --server.address 127.0.0.1`；套件在 `requirements-app.txt`。每輪紀錄與每日用量寫在 `output/app_sessions/`（含使用者輸入，不進 git）。環境變數 `CHAT_MODEL`、`CHAT_EFFORT`、`PROMPT_VERSION`、`MAX_TURNS_PER_SESSION`（預設 12）、`MAX_TURNS_PER_DAY`（預設 400）可調。輸入欄刻意不用 `st.chat_input`（它按 Enter 就送出，中文輸入法選字時會誤送），改用表單：Enter 換行、按「送出」或 ⌘／Ctrl＋Enter 才送出 |
| `src/eventlog.py`、`src/export_logs.py` | 對話紀錄與回饋。`eventlog.py` 把每一輪對話與每一次回饋寫到本機的 `output/app_sessions/`，線上另外送進 Cloudflare 的 D1 資料庫 `poster-ref-logs`（容器的磁碟留不住；經 Worker 的 `LogSink` 寫入，做法在 `docs/deployment-cloudflare.md` 12.4）。`export_logs.py` 用 wrangler 把線上的紀錄抓回 `output/app_sessions/remote/`。這些檔案含使用者輸入的文字，**不進 git**，也不要貼到公開的文件裡；介面上有告知使用者會記錄 |
| `src/icon.py`、`src/build_favicon.py` | 標誌 ※ 的小圖示。`icon.py` 用 Pillow 畫（圖形同 `src/ui/logo.svg`），`src/app.py` 拿它當分頁圖示。`build_favicon.py` 把同一張圖寫成 `src/deploy/worker/favicon.ts`，由 Worker 在密碼閘門**前面**直接提供（`/favicon.ico`、`/favicon.png`、`/apple-touch-icon.png`）：瀏覽器抓圖示時不一定帶 cookie，被閘門擋下就只會顯示預設的字母。標誌改了要重跑 `build_favicon.py` 再部署；`favicon.ts` 不要手改 |
| `src/deploy/` | 正式部署到 Cloudflare Containers 的設定（Worker 名稱 `poster-ref`，規格 standard-3）：`Dockerfile`、`requirements.txt`（CPU 版 torch）、`worker/`（密碼閘門＋把請求轉進容器、把 API key 用 `start({ env })` 傳進去）、`wrangler.jsonc`（四個必要的 secret）、`test_gate.py`、`test_start.py`（容器還沒醒時的等待頁流程）。容器的進入點是 `src/serve.py`：先在背景載入模型再啟動 Streamlit；容器還沒好時 Worker 會先回「館員正在開館」的等待頁；閒置 2 小時後關機。部署前先跑 `src/build_deploy_bundle.py`，它把程式、提示、目錄、色票、向量、圖片與模型快取集中到 `src/deploy/bundle/`（不進 git）。做法、實測與部署步驟在 `docs/deployment-cloudflare.md` 第 12 節。`src/deploy_test/` 是先前的最小測試，保留；`docker-env.sh` 仍在那裡，兩邊共用 |
| `knowledge/` | **只留在本機，不進 git**（2026-12-19 決定：含取自書籍的詞表與改寫摘要，repo 是公開的）。 手寫的知識庫。`labels_v0.json` 是標籤清單（各面向的第 1、2 級詞、依據、字型授權、標註輸出格式），是唯一的資料來源；`vocabulary_v0.md` 是給人看的語彙表，由 `src/render_vocabulary.py` 產生，**不要手改**。改內容要另存新版本（`labels_v1.json`），規則同「版本規則」。`src/annotate_trial.py` 用模型對小樣本試標（提示在 `prompts/annotate_v0.md` 到 `annotate_v5.md`；v0–v3 的提示和同號的清單成對使用，`annotate_v4`、`annotate_v5` 只改了圖說的寫法、搭配 `labels_v3.json`：`--labels-version v3 --prompt-version annotate_v5`。目前最新的清單是 `labels_v3.json`（2026-12-19 用 annotate_v3 試標 30 張並由使用者人工檢查；annotate_v4 也試標過 30 張，還沒人工檢查）；**2026-12-20 定案：清單 `labels_v3.json` 搭配提示 `annotate_v5`（DECISIONS 第 28 筆），試標程式的預設值也是這一組。****比較不同版本時要加 `--ids-file tests/annotate/sample30_20261219.txt`**（固定的圖片清單）：不加的話程式會重新分層抽樣，目錄一有增減（例如排除非海報）就會抽到不同的圖。輸出資料夾依清單版本命名，用哪一版提示記在各次的 `meta.json`，結果在 `output/labels_<版本>_trial/<時間>/`；`--dry-run` 不呼叫 API，`--models` 比較多個模型，`--reference both` 比較清單「附文獻說明」與「只給名稱」） |
| `tests/` | 測試題（代表性問題、失敗案例） |
| `data/raw/` | 原始資料（圖庫、metadata）。**放進來後不可修改、不可覆寫**；整理結果一律輸出到 `data/processed/` |
| `data/processed/` | 整理後的資料、嵌入向量、索引。`catalog.jsonl` 是跨來源統一目錄（ID 為「來源代號:館藏號」，由 `src/build_catalog.py` 產生），`viewer.html` 是本機圖庫檢視頁（由 `src/build_viewer.py` 產生）；`embeddings/jina-clip-v2/` 是圖片向量（由 `src/build_embeddings.py` 產生，模型載入與查詢共用 `src/embedding.py`，套件在 `requirements-embed.txt`；`src/search_trial.py` 用 `tests/retrieval/` 的查詢題試找圖，結果在 `output/retrieval_<版本>/<時間>/`；`src/rewrite_trial.py` 比較「中文原句、Claude 改寫的英文檢索句、兩者合併」三種找法，改寫提示是 `prompts/rewrite_query_v0.md`，結果在 `output/rewrite_<提示版本>/<時間>/`；`src/retrieval.py` 是正式的檢索模組（中文原句與英文檢索句合併、「像這張，但……」、年代篩選；回傳的候選含色票，標籤與圖說等標註做完才有），chatbot 後端的檢索工具要呼叫它）；`annotations.jsonl` 是全圖庫的標註結果（各面向的標籤、檢索用的中文標籤 `labels_l1`／`labels_l2`、圖說 `caption`；id 和目錄一致），由 `src/annotate_catalog.py` 用定案的清單與提示產生，可中斷續跑，摘要在 `annotations_meta.json`。`facets` 是各面向的中文名稱（印製方式只留館方寫明且查得到技法字眼的，或從圖片看出來的）；改了這些規則後用 `--rebuild-derived` 重算，不用再呼叫 API。`src/retrieval.py` 會讀這個檔，把 `labels_l1`、`labels_l2`、`caption`、`annotation` 放進每筆候選；`src/app.py` 的詳細卡顯示其中一部分並標明是 AI 標註 |
| `curation/` | 人工整理的清單，**進 git**。`excluded_items.csv`（id、reason、model_guess、decided_on、found_by）是使用者判定要排除的項目（例如 not_poster）；`build_catalog.py` 讀它並在目錄加上 `excluded` 欄位，檢索、標註、檢視頁都跳過，不刪資料。候選可用 `src/find_non_posters.py` 找，但只有使用者勾選的才加進清單 |
| `output/` | 測試結果與分析輸出。每一版另存 `output/v1/`、`output/v2/`…，舊版不覆蓋；使用者決定採用的版本放 `output/final/` |
| `slides/` | 期末簡報素材（截圖、架構圖、demo 錄影） |
| `docs/` | 設計文件、交接文件、相關研究 |
| `docs/course/` | 課程資料（課綱等授課教師的教材）。**只留在本機，不進 git**，不可提交到公開 repo |
| `docs/visual-language.md` | 專案統一視覺語彙（米白平紙、冷灰色塊、襯線＋打字機體、點線裝飾）。所有畫面引用 `src/ui/theme.css`，樣張是 `src/ui/specimen.html`（已發布為 claude.ai 頁面「設計參考館員視覺語彙」）；做任何介面、簡報、圖之前先照這份 |
| `docs/diagrams/system-overview.html` | 系統架構、一次提問時序、離線前處理、參考圖改寫比較的圖（手寫 SVG）；設計改動時同步更新。已發布為 claude.ai 頁面「設計參考館員系統圖」 |
| `docs/diagrams/access-journey.html` | 進入展示頁的使用經驗地圖：流程圖（開網址、專屬連結、通行紀錄）與九個情境（進得來、被擋下或要重來、網址的主人），引用 `src/ui/theme.css`。`worker/gate.ts` 的行為改動時同步更新 |
| `docs/annotation-references.md` | **只留在本機，不進 git**（2026-12-19 決定：含取自書籍的詞表與改寫摘要，repo 是公開的）。公開版的書目清單是 `docs/REFERENCES.md`。標註用的參考文獻：風格與圖像描述理論、設計語彙教科書、海報史、受控詞彙（AAT、TGM）、海報標註資料集、AI 標註準確度研究；建標籤清單與語彙表前先看 |
| `docs/literature/` | **整個資料夾只留在本機，不進 git**（2026-12-19 起，含筆記與核對清單）。文獻原文與核對紀錄。`checklist.md` 是原文核對清單（每筆要核對什麼、拿到原文沒、結果），`booklist.md` 是借書清單，`aat-style-terms.md` 是候選風格詞的 AAT 編號與中文偏好詞（`src/lookup_aat.py`），規則見該資料夾的 `README.md`。**`fulltext/` 放原文檔案（開放取用的可用 `src/fetch_literature.py` 重抓；`src/extract_literature_text.py` 把 PDF 轉成純文字放在 `fulltext/text/`，掃描檔用 tesseract 辨識），只留在本機，不進 git**（多數有版權，repo 是公開的）。核對後回頭改 `docs/annotation-references.md` |
| `docs/REFERENCES.md` | 公開版參考文獻：只有書目，分「讀過原文／書目已確認、內容未讀／只見二手引述」三級。本機的文獻筆記有增減時同步更新這一份；不要把閱讀筆記、詞表或改寫摘要寫進來 |
| `docs/REBUILD.md` | 從頭重建圖庫、色票、向量與標註的指令，依執行順序排列（原本寫在 README 的指令搬到這裡）。抓取、前處理或部署的指令有變動時同步更新這一份；`README.md` 只留步驟總表。`docs/images/interface.jpg` 是 README 用的介面截圖，介面大改時重截 |
| `docs/DECISIONS.md` | 設計決策紀錄（只追加） |
| `docs/DATA_SOURCES.md` | 資料來源與授權清單（每取得一份資料就追加一列） |
| `archive/` | 不再使用但要保留的舊檔 |
| `logs/` | 過程紀錄，由 hook 自動寫入（見「過程紀錄」） |
| `LOG.md` | 工作日誌，由 Claude 每輪追加（見「工作日誌」） |

## 過程紀錄（hook）

`.claude/hooks/log_prompt.py` 是 UserPromptSubmit hook（設定在 `.claude/settings.json`）。使用者每送出一個 prompt，它會：

- 在 `logs/prompts.jsonl` 追加一行 JSON：`seq`、`time_taipei`（YYYY-MM-DD HH:MM:SS）、`prompt`、`session_id`、`transcript_path`
- 在 `logs/PROMPT_LOG.md` 追加一段人看得懂的紀錄：`## 第 N 輪｜YYYY-MM-DD HH:MM:SS`，下一行是引用的原文

它只用 Python 標準函式庫，一律 exit 0、不輸出 stdout，錯誤只寫進 `logs/hook_errors.log`，不會卡住對話。

規則：
- `logs/` 由 hook 自動寫入。**我（Claude）不可修改或刪除 `logs/` 與 `.claude/` 裡的任何檔案**，除非使用者明確要求修改 hook 本身。
- 如果 `logs/prompts.jsonl` 不存在或沒有更新到這一輪，回覆的第一句要提醒使用者：紀錄系統沒有啟動。
- 修改 hook 後要重新開啟這個資料夾才會生效。
- 手動測試（在暫存資料夾測，不要污染專案的 `logs/`）：

```bash
T=$(mktemp -d); echo '{"prompt":"測試","session_id":"test","transcript_path":"/tmp/x.jsonl"}' | CLAUDE_PROJECT_DIR="$T" python3 .claude/hooks/log_prompt.py; cat "$T/logs/prompts.jsonl" "$T/logs/PROMPT_LOG.md"
```

## 工作日誌

每一輪回覆結束前，在專案根目錄的 `LOG.md` **末尾追加**一筆紀錄。

- 時間一律用系統指令取得台灣時間，不可自行推算：`TZ=Asia/Taipei date "+%Y-%m-%d %H:%M:%S"`
- **只追加，不修改或刪除**既有紀錄；用 `cat >> LOG.md <<'EOF'` 寫在檔案最後，不要用會重寫整個檔案的方式。
- 照實記錄，不美化結果；失敗、被擋、只拿到部分資料都要寫。不寫心得或結論。
- 每筆格式：

```markdown
## YYYY-MM-DD HH:MM:SS（台灣時間）
- **使用者要求**：…
- **實際執行**：…（寫了哪個程式、跑了什麼、讀了哪個網站）
- **修改的檔案**：…（沒有就寫「無」）
- **錯誤或問題**：…（沒有就寫「無」）
- **待決定**：需要使用者判斷或決定的事（沒有就寫「無」）
```

## API key 規則

- **本機開發可以不用 key**：使用者用 `ant auth login`（瀏覽器登入 Claude Console）後，SDK 會自動讀取登入資訊；`key.env` 不存在時程式照常執行。雲端部署（Cloudflare Containers）不支援這種登入，需要 API key，存成 Worker secret（見 `docs/deployment-cloudflare.md`）。登入要由使用者自己在終端機執行，我不代為登入，也不讀取 `~/.config/anthropic/` 裡的憑證檔。
- API key 放在 `key.env`（範本是 `key.env.example`，只有變數名稱、沒有值）。`key.env` 已列入 `.gitignore`，`.claude/settings.json` 也禁止讀取它。
- **不可以**讀取、印出或顯示 `key.env` 的內容（`cat`、`head`、`grep`、`echo $..._API_KEY`、印出環境變數等任何方式都不行）。
- **不可以**把 key 寫進程式碼、測試、紀錄檔、輸出檔或 commit。
- 程式一律用 python-dotenv 讀取：

```python
from dotenv import load_dotenv
load_dotenv("key.env")
# 之後用 os.getenv("OPENAI_API_KEY") 等方式取得
```

- 測試 API 連線時，**只回報成功或失敗**（以及不含 key 的錯誤類型）。
- 注意：AS07 的課程共用 key 作業結束後會撤銷，期末用哪個 API 要先和使用者確認。

## 版本規則

- 每次修改系統提示或回答規則，都要**另存新版本**：`prompts/system_v0.md` → `system_v1.md` → …；舊版本不可覆蓋、修改或刪除。
- 程式必須記下每次回答用的是哪一版系統提示：輸出紀錄要有版本欄位（例如 `"prompt_version": "system_v1"`）。
- 程式應可指定要用哪一版（例如 `--prompt-version v1`），預設值要在程式中明確寫出。
- `output/` 的結果每一版另存，不覆蓋。

## 資料與授權規則

- 圖片與資料只能來自使用者指定的來源，或授權清楚的開放圖庫；每取得一份就在 `docs/DATA_SOURCES.md` 追加一列（來源、網址、授權、取得日期、存放路徑）。
- 授權不明的圖片不放進 `data/`，也不放進簡報。
- 找不到資料時直接告訴使用者，**不可自行產生、估計或捏造**資料、引用或數字。
- 圖片檔通常很大：`data/raw/`、`data/processed/` 的內容預設不進 git（見 `.gitignore`），只提交取得與處理資料的程式，讓別人可以重新產生。

## Git 與協作

- 預設分支 `main`，remote `origin` = https://github.com/wuruowei-Alice/Ai-in-SocialScience-FinalProject （**公開 repo**）。
- **push、改 remote、改變 repo 公開狀態都要先問使用者。** 因為 repo 公開，commit 前確認沒有授課教材、個人資料或本機路徑。
- 只在使用者要求時 commit。commit 前確認沒有 `key.env`、`.env` 或任何 key 被加入。
- `logs/` 的 prompt 紀錄含使用者原文與本機路徑，不進 git（課程繳交時直接從本機上傳 NTU COOL）。
- `README.md` 是給協作者看的專案說明；`CLAUDE.md` 是給 AI 助理看的工作規則。結構或指令有變動時兩者都要更新。

## 收尾提醒

使用者表示專案做完（例如期末報告結束、說要收尾或封存）時，**主動提醒**以下事項：

- **LICENSE**：目前刻意不放 LICENSE（2026-12-14 決定）。收尾時提醒使用者決定要不要加，選項與考量見 `LOG.md` 2026-12-14 的紀錄（建議 MIT 授權程式碼；文件可另標 CC BY 4.0）。
