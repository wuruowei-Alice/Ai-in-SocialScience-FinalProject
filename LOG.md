# 工作日誌

每一輪回覆結束前由 Claude 追加一筆；只追加，不修改或刪除既有紀錄。格式見 CLAUDE.md「工作日誌」。

## 2026-12-14 09:53:36（台灣時間）
- **使用者要求**：（第 1 輪）確認能否讀到資料夾內容；（本輪）依通用架構、過往的 hook 與 LOG.md 慣例，把資料夾初始化成可擴展、保留 GitHub 串接與對外協作可能性的專案架構。
- **實際執行**：列出資料夾內 3 份 .md。參考 AS07、AS08 的 CLAUDE.md、LOG.md、.claude/hooks/log_prompt.py，以及課綱（docs/course/syllabus.md）的 /init 與 hook 規格。建立 src、prompts、tests、data/raw、data/processed、output、slides、archive、logs（空資料夾放 .gitkeep）。把交接文件與 related-work.md 移到 docs/，syllabus.md 移到 docs/course/。撰寫 UserPromptSubmit hook（標準函式庫、固定 UTC+8、檔案鎖，同時寫 logs/prompts.jsonl 與 logs/PROMPT_LOG.md，含 transcript_path，錯誤只寫 logs/hook_errors.log、一律 exit 0）。在暫存資料夾用 7 種模擬輸入測試：正常中文含換行與引號、序號遞增、空輸入、壞 JSON、5 筆同時送出、logs 唯讀、找不到 python3，全部 exit 0 且沒有 stdout；同時送出的序號 3–7 不重複；壞 JSON 只寫進 hook_errors.log。git init（分支 main）並做第一次 commit。
- **修改的檔案**：新增 CLAUDE.md、README.md、LOG.md、.gitignore、key.env.example、requirements.txt、.claude/settings.json、.claude/hooks/log_prompt.py、docs/DECISIONS.md、docs/DATA_SOURCES.md、各資料夾 .gitkeep；搬移 AISS115-期末chatbot-交接文件.md → docs/、related-work.md → docs/、syllabus.md → docs/course/
- **錯誤或問題**：hook 要關掉並重新開啟這個資料夾才會生效，所以這一輪與上一輪的 prompt 都沒有被記錄到 logs/prompts.jsonl。尚未連到 GitHub（沒有建立 remote、沒有 push）。
- **待決定**：(1) logs/（prompt 原文與本機路徑）預設不進 git；若要放進私人 repo 需改 .gitignore。(2) 是否建立 GitHub repo、要公開還是私人。(3) 授權條款（LICENSE）尚未選擇。(4) 期末要用哪個 LLM API。

## 2026-12-14 09:58:06（台灣時間）
- **使用者要求**：問「關掉重開」是指哪裡、hook 是否已正常；想改資料夾名稱，並詢問如何接上已建立的 GitHub repo（貼上 GitHub 的初始指令），是否要在資料夾內另開子資料夾再搬檔。
- **實際執行**：檢查 logs/：prompts.jsonl 與 PROMPT_LOG.md 已在 09:57 自動建立，記下本輪 prompt（含 session_id、transcript_path），沒有 hook_errors.log，表示 hook 已生效、不需重開。用 gh 查 repo wuruowei-Alice/Ai-in-SocialScience-FinalProject：公開（PUBLIC）、空的。未執行 push、未加 remote、未改資料夾名稱。
- **修改的檔案**：LOG.md（追加本筆）
- **錯誤或問題**：GitHub 貼上的指令是給新專案用的，本專案已 git init 並 commit，照貼會在 README.md 重複追加標題，只需要 remote add 與 push 兩行。repo 是公開的：docs/course/syllabus.md 是授課教師的課綱全文，公開上傳可能不適當。
- **待決定**：(1) 是否現在加 remote 並 push。(2) syllabus.md 要不要從 git 移除（保留在本機）。(3) 資料夾改名由使用者在 Finder 操作。

## 2026-12-14 10:00:24（台灣時間）
- **使用者要求**：先把課綱從 git 移除，再 push 到 GitHub。（使用者已在 Finder 把資料夾改名為 Ai-in-SocialScience-FinalProject，並從改名後的資料夾開新對話。）
- **實際執行**：確認 hook 在改名後的資料夾仍正常（本輪記為 prompts.jsonl 第 2 筆）。因為只有一個 commit、尚未 push，用 git rm --cached 與 git commit --amend 把 docs/course/syllabus.md 從該 commit 移除（git rev-list --all --objects 查無 syllabus），檔案保留在本機；.gitignore 新增 docs/course/。更新 CLAUDE.md（docs/course/ 不進 git、remote 與公開 repo 規則）與 README.md（加 git clone 步驟）。掃描要上傳的檔案，沒有 email、本機路徑或 key。加 remote origin 並 push main。
- **修改的檔案**：修改 .gitignore、CLAUDE.md、README.md、LOG.md；docs/course/syllabus.md 從 git 移除（本機檔案未動）
- **錯誤或問題**：第一個 commit 的雜湊值因改寫從 f35faed 變成 34993eb（尚未 push 過，不影響別人）。prompts.jsonl 第 2 筆的 prompt 欄位開頭含 App 附加的系統提示文字，不是使用者親手輸入的內容；hook 照實記錄，未做過濾。
- **待決定**：LICENSE 尚未選擇；期末使用的 LLM API 尚未決定。
