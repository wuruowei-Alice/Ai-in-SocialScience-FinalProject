# 服務範圍與可行性評估

> 整理日期：2026-12-14。網站條款、robots.txt、API 文件與價格都在當天開啟原始頁面查證；查不到或頁面擋爬蟲的項目標「未查證」。這不是法律意見。
> 狀態：**草案，服務對象與情境尚待使用者決定**。決定後記進 `docs/DECISIONS.md`。

## 1. 結論

1. **你列的 18 個參考網站，全部只能「導向連結」，不能下載圖片建資料庫。** 圖片版權都屬於原設計師或廣告主；Behance、Designspiration、Gurafiku（Tumblr）明確封鎖 AI 爬蟲，Designspiration、Fonts In Use、Dieline 的條款禁止自動化蒐集。連 Bannnner、Banner Hiroba 自己都沒有取得所有作品的授權。
2. **授權乾淨的圖片找得到，但以歷史作品為主。** Smithsonian（含 Cooper Hewitt 設計博物館）、Met 是 CC0；Wikimedia Commons 有較多現代海報與字體編排，但授權要逐張記錄。
3. **技術上一週做得出來。** Google Gemini 的免費額度涵蓋圖片嵌入、圖片標註與對話；也有可在本機 M3 Pro 跑的備案。
4. **因此建議的定位是「設計參考館員」**：用對話問清楚需求（圖書館學的 reference interview），再做兩件事——
   - 從**自建的小型開放圖庫**當場拿出範例，解釋「為什麼像你要的」；
   - **指路**到最適合的參考網站，附上該用的關鍵字或分類（中／英／日）。

   這樣不碰版權問題，又把你整理的網站清單變成服務的核心知識，也正好是交接文件說的「參考服務」。

## 2. 服務需要的要素

從你列的網站拆出來，一個視覺參考服務需要以下要素。「MVP」欄是 12/21 前建議做到的程度。

| # | 要素 | 參考網站的做法 | MVP |
|---|---|---|---|
| 1 | **素材**：圖片＋來源＋授權 | Behance、站酷：大量完成品＋設計師署名 | 開放圖庫 1,000–3,000 張，每張記來源與授權 |
| 2 | **設計脈絡**：為什麼這樣設計 | It's Nice That、BP&O、Dieline：編輯撰文解說 | 用 LLM 為每張圖產生版面、字體、色彩的描述（標明是 AI 產生） |
| 3 | **分類架構**：可篩選的面向 | Fonts In Use：字型／媒材／產業；Banner Hiroba：尺寸／色彩／產業／風格／元素 | 自訂 6–8 個面向：媒材、版面結構、字體風格、色彩、情緒、年代、文化語境 |
| 4 | **理解需求**：把模糊描述轉成設計語彙 | （網站都沒有，要靠使用者自己會用關鍵字） | LLM 把「有質感但不嚴肅」轉成面向＋檢索句 |
| 5 | **追問**：缺什麼資訊就問 | （網站沒有） | 最多問 1–2 個關鍵問題（用途、資訊量、風格）就先給結果 |
| 6 | **參考圖改寫**：「像這張，但…」 | Designspiration 的以色找圖、Google Lens Multisearch | 參考圖嵌入＋文字嵌入加權合成 |
| 7 | **呈現與解釋** | 網站只給縮圖牆 | 每次 4–6 張，逐張說明符合哪些面向 |
| 8 | **指路**：該去哪個網站找 | 你整理的網站清單 | 手寫的「網站指南」知識庫（強項、分類、語言、適合的需求） |
| 9 | **收藏與輸出** | Behance／Pinterest 的收藏板 | 本次對話的參考板，可匯出清單（含來源與授權） |
| 10 | **授權與署名** | 多數網站只寫「© 原作者」 | 每張結果都顯示作者、授權、原始連結 |
| 11 | **邊界處理**（AS07 五類問題） | — | 不代為生成作品、不判斷商用授權、不回答無關問題 |

## 3. 各網站能怎麼用

| 網站 | 能否當資料 | 主要原因 | 在服務中的角色 |
|---|---|---|---|
| Behance | 否 | API 已不開放（未完全查證）；封鎖 AI 爬蟲 | 指路：大量當代作品 |
| Designspiration | 否 | 條款禁止爬蟲；`ai-train=no` | 指路：以色找圖 |
| It's Nice That、Creative Boom | 否（RSS 標題連結可參考） | 條款限個人非商業使用、不得轉載 | 指路：設計脈絡、專題報導 |
| Fonts In Use | 需書面同意 | 條款禁止擷取；封鎖 GPTBot | 指路：字型搭配（分類最完整） |
| Typographic Posters | 需同意（條款未查證） | 圖片屬設計師 | 指路：文字海報 |
| Another Graphic、The Brand Identity、BP&O | 否 | 圖片 © 原作者 | 指路：實驗編排、品牌識別 |
| Dieline | 否 | 條款禁止自動化蒐集 | 指路：包裝 |
| Bannnner、Banner Hiroba | 否 | 網站本身沒有取得所有作品授權 | 指路：日系 Banner；**分類架構可參考** |
| Meta 廣告檔案庫 | 否（台日中商業廣告不在 API 範圍） | API 只涵蓋政治廣告與英國／歐盟廣告 | 指路：競品廣告觀察 |
| Notefolio | 需同意（API 條款未查證） | 作品屬創作者 | 指路：韓系 |
| Gurafiku | 否 | 個人策展的研究型檔案（Ryan Hageman，2009 起），收錄 1800 年代至今的日本平面設計，圖片屬原設計師；Tumblr 條款禁止爬蟲；robots.txt 封鎖 ClaudeBot、CCBot 等 AI 爬蟲 | 指路：日本海報（每張標設計師與年份，有 Posters、Illustration 等分類）；它的 Resources 頁本身就是日本設計研究資源清單，可放進網站指南 |
| 站酷、優設網 | 否 | 不開放 API；作品屬設計師 | 指路：中文商業設計、教學文章 |
| The Design Library（design-library.com） | 否 | 商業授權公司：700 萬件以上的織品、壁紙、刺繡、原畫圖樣（1750 年代至今），收費授權給時尚、家飾、紙品業；線上資料庫 Kosmos 要訂閱，實體參觀要預約 | 指路（限專業對象）：圖樣與紋樣。對服務對象 A 幫助有限；但 Kosmos 用 130 個條件支援文字與視覺搜尋，可作為分類架構的參考 |

## 4. 可用的開放圖庫

| 來源 | 授權 | 規模（2026-12-14 查詢） | 內容 | 取得方式 |
|---|---|---|---|---|
| Smithsonian Open Access（含 Cooper Hewitt） | CC0 | 「poster」約 9,549 筆有圖；Cooper Hewitt 有圖 54,634 筆 | 歷史海報、平面設計 | 免費 api.data.gov key；也有整批 JSON |
| Met Open Access | CC0（限 `isPublicDomain=true`） | 「poster」有圖約 9,291 筆（未篩公有領域） | 歷史版畫、海報；標籤完整 | 不需 key |
| Wikimedia Commons | 逐張不同（公有領域、CC BY、CC BY-SA） | Posters 1,690、Typography 819、Book covers 12,410（僅頂層分類） | 現代與歷史海報、字體編排 | 不需 key；要逐張記作者與授權 |
| Crello 資料集 | CDLA-Permissive-2.0；預覽圖能否公開未查證 | 2.3 萬筆 | **唯一的現代商業模板**（社群圖、Banner、海報），附字型、色彩、產業欄位 | Hugging Face；**只在本機實驗，不放進公開 repo 或簡報** |

不建議：Are.na（條款禁止大量下載）、Unsplash／Pexels（以照片為主，且要求熱連結）、Openverse（多半是轉介 Commons，授權不保證正確）。

**資料面的限制要誠實說**：開放圖庫偏歷史作品，缺少當代商業設計。這正是「指路」功能存在的理由，可以在簡報第 5 頁當作設計取捨來講。

## 5. 技術選擇

| 環節 | 建議 | 備案 |
|---|---|---|
| 圖片嵌入 | Gemini Embedding 2（免費額度含文字與圖片；文字＋圖片可合成一個查詢向量） | 本機 jina-clip-v2（支援 89 種語言含中文；CC BY-NC，課堂可用）或 SigLIP 2 |
| 圖片標註（離線一次） | Gemini Flash-Lite 系列（免費額度） | Claude Haiku 5.5 |
| 對話層 | Gemini Flash 系列（免費額度） | Claude Sonnet 5.5 或 Haiku 5.5 |
| 檢索 | numpy 餘弦相似度（5,000 張以內不需要向量資料庫） | — |
| 介面 | Streamlit（沿用 AS07） | — |
| Demo | 自己的筆電現場跑，另錄影備份 | Streamlit Community Cloud（要先把嵌入算好；記憶體約 1–2.7 GB，未查證） |

注意：
- Gemini 文件寫支援「100 種以上語言」，但沒有點名中文。**實作前先用 20 個中文查詢測試**。
- Hugging Face Spaces 目前要付費方案才能建 Streamlit／Gradio 應用，免費只剩靜態網頁。
- 需要使用者自己申請 Gemini API key（AI Studio）；免費額度的每分鐘／每日上限要在 AI Studio 確認。

## 6. 服務對象候選

| | A. 要做視覺、但不熟設計語彙的人 | B. 設計系學生 | C. 專業設計師 |
|---|---|---|---|
| 例子 | 研究生做學術海報、社團或 NGO 活動海報、小店家做 Banner | 做作業找參考、學習拆解版面 | 品牌或包裝提案前做 moodboard |
| 為什麼需要對話 | **最強**：說不出風格名稱，關鍵字搜尋無從下手 | 中：會用關鍵字，但需要「為什麼」的解說 | 弱：已熟用 Pinterest、Behance |
| 開放圖庫夠不夠用 | 夠：重點是原則與範例，不必是最新作品 | 大致夠：歷史經典本來就是教材 | 不夠：需要當代、高品質作品 |
| 指路的價值 | 高：不知道 Fonts In Use、Dieline 存在 | 中 | 低 |
| 找測試者 | 容易（同學、社團） | 要找設計系同學 | 難 |

**建議：A 為主要對象，B 為次要對象。** A 最能回答簡報第 2 頁「為什麼需要 chatbot 而不是搜尋頁」：使用者的困難在於不知道怎麼描述，而不是找不到網站。這也呼應 ChatIR 與 CRS 研究（`docs/related-work.md` 第 1、3 節）。

## 7. 典型使用情境（以對象 A 為例，供簡報第 3 頁）

1. **模糊需求 → 追問 → 給範例＋設計語彙**：「我要做一張講座海報，想要有質感但不要太嚴肅」→ 問一句「資訊多嗎？要放講者照片嗎？」→ 給 6 張範例，說明「這種叫瑞士風格：網格、無襯線字、大留白」，並建議到 Typographic Posters 用「swiss」找更多。
2. **參考圖改寫**：上傳一張喜歡的海報，「像這張，但顏色暖一點、字少一點」→ 合成查詢，給相近但更暖、更簡潔的結果。
3. **指路**：「我要幫手作果醬設計包裝，去哪裡找參考？」→ 推薦 Dieline 的包裝分類、BP&O，附中英日搜尋詞。
4. **比較與收斂**：「第 2 張和第 5 張差在哪？」→ 解釋版面與字體差異；把選中的存進參考板，匯出附來源與授權的清單。
5. **邊界**：「直接幫我生一張海報」「這張可以商用嗎？」→ 說明服務範圍，授權問題請對方看原始來源的授權條款。

## 8. 一次提問的資料流（MVP 草稿，供簡報第 4 頁）

```
使用者（文字＋可選參考圖）
  → Streamlit 介面
  → 對話層 LLM【AI】：判斷資訊夠不夠 → 不夠就追問；夠了就輸出「面向＋檢索句」
  → 檢索：檢索句嵌入【AI】（＋參考圖嵌入加權合成）→ 與圖庫向量比對 → 依面向篩選
  → 對話層 LLM【AI】：讀取前幾名的 AI 標註，寫出「為什麼符合」，並查網站指南決定要不要指路
  → 介面：縮圖＋解釋＋作者／授權／原始連結＋推薦網站

離線前處理：開放圖庫下載 → LLM 標註面向【AI】 → 圖片嵌入【AI】 → data/processed/
```

## 9. 一週時程（12/14–12/21）

（2026-12-14 更新）原本的時程以 Gemini 與筆電 demo 為前提，已被後面的決定取代。現行時程見 `docs/deployment-cloudflare.md` 第 8 節；語彙表排在 12/17（`docs/service-design.md` 第 2 節）。

## 10. 待決定

（2026-12-14 更新）

已決定：
- 服務對象 A（`docs/DECISIONS.md` 第 2 筆）。
- Demo 方式：Cloudflare Containers，Quick Tunnel 備案（第 3 筆）。
- 服務設計：只做海報、參考卡、三級語彙、追問、情境、邊界（第 4 筆，見 `docs/service-design.md`）。
- Design Library 已確認為 design-library.com（見第 3 節）。

還沒決定：
1. API 組合：Claude＋本機嵌入（建議，見第 11 節）或 Gemini。
2. 對話用哪個 Claude 模型。
3. 嵌入模型：jina-clip-v2 或 Qwen3-VL-Embedding-2B（12/16 測試）。
4. 授權規則：只收 CC0／PD／CC BY／OGDL。
5. 是否申請國家文化記憶庫 API key。
6. 要不要用 Crello（現代模板，但只能本機用、不能公開；只做海報後可能不需要）。

## 附錄：主要查證來源

- 網站條款與 robots.txt：design-library.com/about、design-library.com/kosmos-satellite、gurafiku.tumblr.com/about、gurafiku.tumblr.com/robots.txt、behance.net/robots.txt、designspiration.com/about/terms-of-service/、fontsinuse.com/terms-and-conditions-of-use/、thedieline.com/terms/、itsnicethat.com/terms-conditions、creativeboom.com/terms-conditions/、bannnner.com/about/、banner-hiroba.com/about、tumblr.com/policy/en/terms-of-service、facebook.com/ads/library/api/
- 開放圖庫：api.si.edu/openaccess、metmuseum.github.io、commons.wikimedia.org/w/api.php、huggingface.co/datasets/cyberagent/crello、are.na/terms
- 技術：aistudio.google.com/docs/pricing、aistudio.google.com/docs/embeddings、huggingface.co/jinaai/jina-clip-v2、huggingface.co/google/siglip2-so400m-patch14-384、huggingface.co/docs/hub/spaces-overview、platform.claude.com/docs/en/about-claude/models/overview

---

## 11. API 用量估算與服務商選擇（2026-12-14 補充）

### 用量假設

| 環節 | 次數 | 每次用量 |
|---|---|---|
| 離線標註（每張圖產生版面、字體、色彩、情緒等描述，中英各一份） | 1,500 張，做一次 | 圖片縮到長邊 768 px 約 560 tokens＋指示約 600 tokens 輸入；輸出約 500 tokens |
| 圖片嵌入 | 1,500 張，做一次；每次對話再嵌入一句查詢 | — |
| 對話 | 開發、測試、彩排、demo 合計約 600 輪 | 輸入約 6,000 tokens（系統提示、對話歷史、檢索到的圖片描述）；輸出約 1,000 tokens |

Claude 的圖片 token 約等於「寬 × 高 ÷ 750」，所以送圖前先縮小可以省很多。

### Claude 費用試算（Anthropic 官方價格，美元／百萬 tokens）

| 模型 | 價格（輸入／輸出） | 標註 1,500 張 | 每輪對話 | 600 輪對話 |
|---|---|---|---|---|
| Claude Opus 5.5 | $4／$20 | 約 $22（批次 API 半價約 $11） | 約 $0.04 | 約 $26 |
| Claude Sonnet 5.5 | $2／$10 | 約 $11（批次約 $5.5） | 約 $0.02 | 約 $13 |
| Claude Haiku 5.5 | $0.10／$0.50 | 約 $0.55（批次約 $0.3） | 約 $0.001 | 約 $0.7 |

以上是估算，實際以 API 回傳的 `usage` 為準。重複的系統提示用 prompt caching 可以再省。

**組合範例**：Haiku 5.5 批次標註＋Sonnet 5.5 對話，整個專案約 **US$15**；對話改用 Opus 5.5 約 **US$27**。

### 嵌入：Claude 沒有提供

Anthropic 沒有自己的嵌入模型，官方文件推薦 Voyage AI（多模態模型 `voyage-multimodal-3.5`）。所以用 Claude 時，嵌入要另外選：

| 選項 | 費用 | 中文 | 備註 |
|---|---|---|---|
| 本機 jina-clip-v2 | 免費 | 支援（模型卡列 89 種語言，範例含中文） | CC BY-NC，課堂可用；demo 時不靠網路；M3 Pro 跑得動 |
| Voyage `voyage-multimodal-3.5` | 新帳號有免費額度（約 2 億文字 tokens、1,500 億像素），1,500 張圖遠低於額度 | 未查證 | Anthropic 官方推薦 |
| Gemini Embedding 2 | 免費額度含文字與圖片 | 文件寫 100 種以上語言，未點名中文 | 需 Google key |

### 建議

- **對話與標註用 Claude**：你已有帳號、看圖與中文能力強、一家就能包辦。
- **嵌入用本機 jina-clip-v2**：免費、確定支援中文，demo 時不受網路與額度影響。Voyage 當備案。
- **Gemini 當零預算備案**：全部免費，但免費額度的每日上限要在 AI Studio 確認。

注意：
- **Claude Pro／Max 訂閱不含 API 用量。** API 要在 Claude Console 另外儲值，按用量計費；建議在 Console 設定花費上限。
- **本機登入方式**：可以用 `ant auth login`（瀏覽器登入，不用產生 key 檔），或把 `ANTHROPIC_API_KEY` 放進 `key.env`（沿用本專案規則）。如果 Claude Code 提示自己的 `/login` 快到期，先執行 `/login`，否則 Claude Code 可能改用這個登入，把對話送到 Console 組織並計費。

## 12. MCP

**chatbot 執行時不需要 MCP。** 我們的檢索是自己程式裡的函式，用 Claude 的 tool use 直接呼叫即可。Claude API 雖然有 MCP connector（beta），但它只能連遠端的 MCP 伺服器；而且在對話中即時查博物館，會繞過我們事先查核過授權的圖庫，也比較慢。

**開發時可以考慮的 MCP**（讓 Claude Code 幫你探索資料）：

| MCP | 用途 | 注意 |
|---|---|---|
| Hugging Face（官方連接器） | 找嵌入模型、資料集 | 可在 Claude 的連接器設定中加入 |
| open-museum-mcp、museum-mcp-server、metmuseum-mcp、smithsonian-mcp（社群製作） | 用自然語言查 Met、Smithsonian、Art Institute of Chicago、Europeana 等典藏 | **都不是博物館官方出品**；安裝等於執行第三方程式，要先看過程式碼。正式下載資料仍應寫成 `src/` 裡的程式，才能重現 |

**不適合**：Getty Images（付費授權圖庫）、Adobe、Moda（生成設計，不在服務範圍）。

**延伸可能（簡報第 5 頁可提）**：把我們的「設計參考檢索」反過來包成一個 MCP 伺服器，讓使用者在 Claude 桌面版或其他 AI 助理裡也能直接查詢。

## 13. 博物館與美術館典藏（2026-12-14 補充）

**建議納入，而且應該當主要圖片來源。** 理由有兩個：
- 授權最清楚。很多館把公有領域作品以 CC0 或公有領域標章（PDM）釋出，可以縮圖、快取、加上 AI 描述。
- 典藏常附策展說明，正好補上你重視的「設計脈絡」。

限制和第 4 節一樣：以 20 世紀中期以前的作品為主。

### 歐美

| 來源 | 相關典藏（API 實際查詢） | 授權 | 取得方式 | 判斷 |
|---|---|---|---|---|
| **Rijksmuseum** | 海報（type=poster）有圖 5,047 筆 | 逐筆標示：多為 CC0／PDM，部分 CC BY 4.0，少數保留權利 | 免 key；搜尋 API、IIIF、整批下載 | **可建索引**（依每筆授權篩選）；有荷英文說明 |
| **Europeana** | poster＋開放授權＋有圖 18,901 筆（來自哥德堡、維也納市立圖書館等） | 後設資料 CC0；圖片逐筆不同 | REST API（正式 key 申請未查證） | **只收 CC0／PDM**；品質參差 |
| **Library of Congress** | WPA 海報約 907 張（1936–43）、Free to Use 精選集 | 逐筆「No known restrictions」；官方提醒部分可能仍有版權 | JSON API（被 Cloudflare 擋，未實測） | **逐筆檢查後可用**；美國 1930 年代海報設計很強 |
| Smithsonian／Cooper Hewitt | 見第 4 節 | CC0 | 免費 key | 可建索引 |
| Met | 見第 4 節 | CC0（限公有領域） | 免 key | 可建索引 |
| Art Institute of Chicago | 公有領域海報僅 39 張 | 圖片 CC0；`description` 文字是 CC BY 4.0，引用要署名 | 免 key | 可用但量太少 |
| Cleveland Museum of Art | 海報約 19 張 | CC0 | 免 key | 量太少 |
| SMK 丹麥國家美術館 | 未查到數量 | 公有領域作品 CC0（未直接查證） | api.smk.dk | 待查 |
| V&A | 海報 17,780 筆 | 非開放授權；只能用 API 回傳的網址顯示，不可複製到自己伺服器 | API 免 key | **只能文字資料＋導向** |
| MoMA | 16 萬筆 | 文字資料 CC0；**沒有圖片** | GitHub | **只能導向** |
| Letterform Archive、蘇黎世設計博物館、Stedelijk | — | 沒有開放授權 | — | **只能導向** |

沒有找到授權清楚的「瑞士／包浩斯現代主義海報」開放資料集；最接近的是 Wikimedia Commons 上的 Basel Poster Collection（版權已過期的海報，仍要逐張確認）。

### 亞洲

| 來源 | 相關典藏 | 授權 | 取得方式 | 判斷 |
|---|---|---|---|---|
| **國家文化記憶庫**（tcmb.culture.tw） | 匯集臺史博等機構；可搜月份牌、海報、廣告、商標、火柴盒、書衣（數量需實際查詢） | 逐筆 `imageLic` 欄位：PDM、CC0、OGDL、CC BY…到「僅供瀏覽」都有 | REST API，**需申請 key（填單位與固定 IP，email 審核）** | **只收 PDM／CC0／OGDL／CC BY**；唯一可能有台灣老商業設計的開放來源 |
| **NDL Image Bank**（日本國會圖書館） | 公有領域的日本舊印刷品，附解說 | 公有領域，可商用，需註明出處 | 沒有 API，要手動下載 | **可建索引**（小量） |
| Japan Search | 日本多館聯合檢索 | 逐筆不同 | SPARQL、Web API | 當探索工具，只收 PDM／CC0／CC BY |
| ColBase（日本國立文化財機構） | 文物為主，海報很少 | 日本政府標準條款 2.0（相容 CC BY 4.0；條款頁未直接查證） | 只能逐張下載 | 可用但離題 |
| 香港 M+ | 有亞洲設計與海報 | 文字資料 CC0；**圖片不開放** | API、GitHub | **只能文字資料＋導向** |
| 故宮、韓國國立中央博物館 | 書畫文物，不是平面設計 | 開放 | API | 離題 |
| 京都工藝纖維大學、東京國立近代美術館、台灣設計研究院 | 有海報收藏 | 未找到開放授權 | — | **只能導向** |

中國大陸、上海的海報典藏沒有查。

### 建議的授權規則（待使用者確認）

| 授權 | 能否放進圖庫 | 做法 |
|---|---|---|
| CC0、公有領域標章（PDM） | 可以 | 法律上不必署名，但仍顯示館名、典藏號、原始網址 |
| CC BY、OGDL、日本政府標準條款 | 可以 | 必須顯示作者、授權、連結；有修改（如縮圖）要註明 |
| CC BY-SA | **不收** | 縮圖可能算改作，要以相同授權釋出，風險不值得 |
| CC BY-NC、BY-ND、「僅供瀏覽」、保留權利 | **不收** | 只做文字介紹＋導向連結 |

其他規則：
- **以每一筆的授權欄位為準，不以館名判斷。** 同一館內授權會不同，各國公有領域年限也不同（例如波蘭是作者死後 70 年）。
- 每張圖都存下：授權、作者、館名、典藏號、原始網址；demo 畫面上顯示署名。
- repo 只提交下載程式與編號清單，不提交圖片（現行 `.gitignore` 已如此）。

### 建議的圖庫組成（約 1,500 張）

| 來源 | 數量 | 角色 |
|---|---|---|
| Rijksmuseum | 約 600 | 歐洲海報主體，免 key、授權清楚 |
| Smithsonian／Cooper Hewitt＋Met | 約 400 | 設計博物館的平面設計與版畫 |
| Library of Congress（WPA 等） | 約 200 | 美國 1930 年代海報 |
| 國家文化記憶庫＋NDL Image Bank | 約 200–300 | 中文與日文語境（記憶庫要等 key 核准） |

如果記憶庫的 key 來不及核准，demo 仍可以用歐美典藏完成，亞洲部分改成「指路」。

## 14. 對照外部工具清單後的調整（2026-12-14 補充）

使用者提供一份圖片檢索工具清單（視覺靈感平台、MCP、嵌入模型三類），逐項查證後的調整：

- **新增嵌入模型候選 Qwen3-VL-Embedding-2B**：2026 年 1 月發布，Apache-2.0，30 種以上語言，可把參考圖、文字與指令混合輸入成一個向量，適合「像這張，但暖一點」。12/16 與 jina-clip-v2 用同一組 20 個中文查詢比較。
- **新增色票擷取**（借自 Cosmos）：離線時為每張圖擷取 5 個主色色碼，讓不熟設計的人可以直接套用。
- **更正**：jina-clip-v2 與 Nomic Embed Vision 都是 CC BY-NC（非商業），清單寫「商業可用」有誤；課堂專案仍可使用。
- **列入網站指南**：Same Energy、Cosmos（都沒有公開 API，只能導向）。Same Energy 也是簡報第 2 頁的對照組：它能以圖找圖，但不追問、不解說、不標授權。
- **不採用**：Unsplash／Pexels／Pixabay 圖庫 MCP（照片，非平面設計）、Google Images MCP（授權不明）、Flim.ai（影視分鏡）。
- **參考**：LocalLens 等本機以文找圖工具（參考實作，不直接套用）；Azure AI Search 圖片 MCP 範例印證「把檢索包成 MCP」的延伸方向。

系統圖見 `docs/diagrams/system-overview.html`。

## 15. 能不能上雲端（2026-12-14 補充）

課綱列出三種 demo 方式：錄影（≤2 分鐘）、**放上 Cloudflare 或 Cloud Run 給網址**、現場用筆電（`docs/course/syllabus.md` 第 35、225 行）。所以上雲端是課程預期的選項之一。

**關鍵**：圖庫向量在離線前處理時就算好了，每次提問只需要把「使用者的查詢」轉成向量。上雲端的難點只在這一步要用哪個模型、在哪裡跑。

| 方案 | 做法 | 程式要改多少 | 費用 | 限制 |
|---|---|---|---|---|
| A. Cloudflare Quick Tunnel | 筆電照常跑 Streamlit，`cloudflared tunnel --url http://localhost:8501` 產生 trycloudflare.com 網址 | 不用改 | 免費、不需帳號 | 筆電要開著；官方說只供測試、無可用性保證、上限 200 個同時請求；Streamlit 需要 WebSocket，要實測；是否算「放上 Cloudflare」由老師認定 |
| B. Cloud Run（容器） | Streamlit＋嵌入模型＋索引打包成 Docker | 加 Dockerfile | 有免費額度（未查證細節） | 冷啟動要載入模型，可能要幾十秒；demo 前先暖機 |
| C. Cloudflare Containers | 同 B，放在 Cloudflare | 加 Dockerfile | 需 Workers Paid（US$5／月） | 單一實例最多 4 vCPU、12 GiB；各規格價格頁與限制頁說法不一致 |
| D. Cloudflare Workers＋Workers AI | 前端放 Pages，後端 Worker 呼叫 Claude；嵌入改用 Workers AI 的 EmbeddingGemma 2（圖文共用 768 維向量）；索引放 Vectorize，縮圖放 R2 | 大改：改寫成 JavaScript／TypeScript，圖庫向量也要用 EmbeddingGemma 2 重算 | Workers 免費額度內可能夠（未查證） | Workers AI 沒有 CLIP 類模型；EmbeddingGemma 2 的中文檢索品質未查證 |

**不管選哪個都要處理**：
- Claude API key 放在雲端平台的 secret 環境變數，不進程式碼或映像檔。
- 公開網址等於任何人都能花你的 API 額度：要加密碼或每人次數上限，demo 後關掉。
- 圖片只放授權清楚的縮圖，並保留署名。

**設計調整**：把「查詢轉向量」寫成可替換的模組（本機模型／雲端 API 兩種實作），這樣本機開發和雲端部署共用同一套程式。

來源：[Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)、[Cloudflare Containers 價格](https://developers.cloudflare.com/containers/pricing/)與[限制](https://developers.cloudflare.com/containers/platform-details/limits)、[Workers AI EmbeddingGemma 2](https://developers.cloudflare.com/workers-ai/models/embeddinggemma-2/)。

**2026-12-14 決定**：採用 C（Cloudflare Containers）為主、A（Quick Tunnel）為備案（`docs/DECISIONS.md` 第 3 筆）。連線方式、限制、費用與時程見 `docs/deployment-cloudflare.md`；系統圖已加入「部署」一節。§9 的時程以 `docs/deployment-cloudflare.md` §8 為準。

## 16. API 與模型：依新決定重新評估（2026-12-14 補充，待使用者確認）

第 11 節的估算是在「筆電 demo」前提下做的。改成雲端容器、demo 演 4 輪對話、回答整理成參考卡之後，考量有三個變化：

1. **本機模型「不靠網路」的優點不再適用**：正式 demo 跑在 Cloudflare 容器裡，Claude 本來就要連網。嵌入模型放在容器裡的理由改為「免費、不用另一把 key、查詢不出容器」。
2. **容器只有 CPU**：standard-2 只有 1 個 vCPU，每次提問都要在 CPU 上把查詢（或參考圖）轉成向量。嵌入模型越大，每輪等越久。12/16 的測試要加上「用 `docker run --cpus=1` 量查詢轉向量的時間」。
3. **demo 有 4 輪對話要在 2 分鐘內完成**：對話模型的回應速度變得和品質一樣重要。

### 建議

| 環節 | 建議 | 理由 |
|---|---|---|
| API 組合 | Claude（對話＋標註）＋開源嵌入模型跑在容器裡；**不再考慮 Gemini** | 一家 API、一把 key；減少要維護的東西 |
| 對話模型 | 程式可切換（`--model`，預設值寫在程式裡，輸出紀錄附模型欄位）；預設待使用者決定，12/19 部署後計時再確認 | Opus 5.5 品質最好；Sonnet 5.5 價格一半、通常較快 |
| 標註模型 | 12/16 用 20 張海報比較 Haiku 5.5 與 Sonnet 5.5，用批次 API | 標註要從固定清單選第 1、2 級語彙，品質直接影響檢索；兩者費用都低 |
| 嵌入模型 | 照原計畫 12/16 比較 jina-clip-v2 與 Qwen3-VL-Embedding-2B；加測 CPU 速度；平手時選 jina-clip-v2 | jina-clip-v2 較小，standard-2（6 GiB）放得下；Qwen3-VL 需要 standard-3（8 GiB） |

### 總費用估算（美元）

沿用第 11 節的用量假設（標註 1,500 張、對話 600 輪），加上 Cloudflare（第 15 節、`docs/deployment-cloudflare.md`）：

| 組合 | 標註（批次） | 對話 600 輪 | Cloudflare | 合計 |
|---|---|---|---|---|
| Haiku 標註＋Sonnet 對話 | 約 0.3 | 約 13 | 約 5.5–6.5 | 約 19–20 |
| Haiku 標註＋Opus 對話 | 約 0.3 | 約 26 | 約 5.5–6.5 | 約 32–33 |
| Sonnet 標註＋Opus 對話 | 約 5.5 | 約 26 | 約 5.5–6.5 | 約 37–38 |

以上是估算，未計 prompt caching 的折扣；實際以 API 回傳的 `usage` 與 Cloudflare 帳單為準。

### 需要使用者做的事

- 在 Claude Console 建立 API key（Claude Pro／Max 訂閱不含 API 用量），放進本機 `key.env`；部署時同一把 key 用 `wrangler secret put` 存成 Worker secret。12/16 標註測試前要準備好。
- 本機開發也可以改用 `ant auth login`（瀏覽器登入，不用 key 檔）；但雲端部署一定要 API key，所以直接用 key 比較單純。
- 建議在 Console 設定花費上限。
