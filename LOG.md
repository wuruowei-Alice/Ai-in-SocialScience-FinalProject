# 工作日誌

每一輪回覆結束前由 Claude 追加一筆；只追加，不修改或刪除既有紀錄。格式見 CLAUDE.md「工作日誌」。

## 2026-12-14 09:53:36（台灣時間）
- **使用者要求**：（第 1 輪）確認能否讀到資料夾內容；（本輪）依通用架構、過往的 hook 與 LOG.md 慣例，把資料夾初始化成可擴展、保留 GitHub 串接與對外協作可能性的專案架構。
- **實際執行**：列出資料夾內 3 份 .md。參考 AS07、AS08 的 CLAUDE.md、LOG.md、.claude/hooks/log_prompt.py，以及課綱（docs/course/syllabus.md）的 /init 與 hook 規格。建立 src、prompts、tests、data/raw、data/processed、output、slides、archive、logs（空資料夾放 .gitkeep）。把交接文件與 related-work.md 移到 docs/，syllabus.md 移到 docs/course/。撰寫 UserPromptSubmit hook（標準函式庫、固定 UTC+8、檔案鎖，同時寫 logs/prompts.jsonl 與 logs/PROMPT_LOG.md，含 transcript_path，錯誤只寫 logs/hook_errors.log、一律 exit 0）。在暫存資料夾用 7 種模擬輸入測試：正常中文含換行與引號、序號遞增、空輸入、壞 JSON、5 筆同時送出、logs 唯讀、找不到 python3，全部 exit 0 且沒有 stdout；同時送出的序號 3–7 不重複；壞 JSON 只寫進 hook_errors.log。git init（分支 main）並做第一次 commit。
- **修改的檔案**：新增 CLAUDE.md、README.md、LOG.md、.gitignore、key.env.example、requirements.txt、.claude/settings.json、.claude/hooks/log_prompt.py、docs/DECISIONS.md、docs/DATA_SOURCES.md、各資料夾 .gitkeep；搬移 AISS115-期末chatbot-交接文件.md → docs/、related-work.md → docs/、syllabus.md → docs/course/
- **錯誤或問題**：hook 要關掉並重新開啟這個資料夾才會生效，所以這一輪與上一輪的 prompt 都沒有被記錄到 logs/prompts.jsonl。尚未連到 GitHub（沒有建立 remote、沒有 push）。
- **待決定**：(1) logs/（prompt 原文與本機路徑）預設不進 git；若要放進私人 repo 需改 .gitignore。(2) 是否建立 GitHub repo、要公開還是私人。(3) 授權條款（LICENSE）尚未選擇。(4) 期末要用哪個 LLM API。
