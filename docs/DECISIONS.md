# 設計決策紀錄

只追加，不修改舊紀錄；決定改變時另起一筆，並註明取代哪一筆。

| # | 日期 | 決定 | 理由 | 考慮過的其他選項 |
|---|---|---|---|---|
| 1 | 2026-12-14 | 專案採用 src／prompts／tests／data／output／docs／logs 結構，hook 記錄 prompt，LOG.md 記錄工作日誌 | 延續 AS07／AS08 與課綱的作法，方便繳交與日後協作 | — |
| 2 | 2026-12-14 | 服務對象定為「要做視覺、但不熟設計語彙的人」（研究生做學術海報、社團或 NGO 活動海報、小店家做 Banner）；設計系學生為次要對象 | 他們的困難是說不出想要的風格，最能說明為什麼需要 chatbot 而非搜尋頁；開放圖庫偏歷史作品對他們不是問題；他們不熟悉專業參考網站，「指路」價值高（見 docs/scoping-feasibility.md 第 6 節） | B 設計系學生、C 專業設計師 |
| 2 | 2026-12-14 | 暫不放 LICENSE；專案結束時再決定 | 期末前避免被直接拿去用；收尾提醒寫在 CLAUDE.md「收尾提醒」 | MIT、Apache-2.0、GPL-3.0、CC BY 4.0 |
| 3 | 2026-12-14 | Demo 方式：部署到 Cloudflare Containers 給網址；備案為筆電＋Cloudflare Quick Tunnel | 課綱列出「放上 CloudFlare 或 CloudRun，有網址可以 DEMO」；Containers 可直接跑 Python＋PyTorch，程式幾乎不用改；Quick Tunnel 免費、一行指令，網路或容器出問題時可切換（見 docs/deployment-cloudflare.md） | 錄影、現場筆電、Cloud Run、Cloudflare Workers＋Workers AI |
