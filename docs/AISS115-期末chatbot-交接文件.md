# 交接文件：AISS115 期末 Chatbot「對話式視覺參考檢索助理」

> 整理日期：2026-12-14。用途：把在 Claude Duet 討論的內容帶到 Claude 繼續做系統設計。
> 課程：AI的社會科學應用（AISS115），授課：謝吉隆（新聞所），週一上午，新聞所 R103。

## 1. 我要做的東西（目前只有構想）

我想做一個**視覺素材／參考的輔助搜尋 Chatbot**。

- 暫定定位：**對話式視覺參考檢索助理**（conversational visual reference retrieval assistant）。
- 核心理由：視覺需求很難用關鍵字講清楚，需要多輪修正、拿參考圖比對，這正是對話式比關鍵字搜尋強的地方。
- 還沒決定的事（下一步要一起設計）：
  - 服務對象是誰（例如設計系學生、做簡報的研究者、自媒體創作者？）
  - 圖庫／資料來源從哪來（自建小圖庫、開放圖庫 API、或其他）
  - 功能範圍與 3 到 5 個典型使用情境
  - 系統架構與技術選擇（多模態嵌入如 CLIP + 檢索，也就是 multimodal RAG？）
  - Demo 方式（錄影、雲端網址、現場筆電三選一）

## 2. 期末報告要求（12/21，W16）

- **形式：** 簡報說明 < 3 分鐘；Chatbot DEMO < 2 分鐘。
- **簡報：** 5 張投影片（含封面），用線上簡報（Canva 或 Google Slides），連結先填到 AISS115-Projects 試算表。
- **Demo 方式（三選一，也填在同一張試算表）：**
  - 錄影呈現（最長兩分鐘）
  - 已放上 Cloudflare 或 Cloud Run，有網址可以 demo
  - 現場用自己的筆電 demo（Mac 要自備 HDMI 轉接頭）
- **順序：** W15 自願先報，其他人 W16 由 AI 抽籤，七人一組接續上台，前一位報告時下一位就在台前準備。

### 五張投影片的內容（課綱原文）
1. Page 1：系統名稱，報告者姓名、科系。
2. Page 2：問題與使用者：系統服務誰、解決什麼問題，為什麼需要 chatbot，而不是一份 FAQ 或搜尋頁面。
3. Page 3：功能範圍。3 至 5 個典型使用情境。
4. Page 4：系統架構：使用者介面、後端伺服器、LLM API、資料庫或知識庫、外部工具之間的關係，或畫出一次提問的資料流。尤其強調哪些環節用了 AI。
5. Page 5：設計要點：哪邊你覺得設計得最棒。

### 配分
- 期末專案占 35%：專家評分 25%（邀請學者與業界）、同學互評 10%（看完整性、創意、實用性）。
- 課綱註明：退選後修課人數若超過 30 人，專案比重會從 35% 降到 10%。

## 3. 課堂上學過的 chatbot 設計重點（AS07，W11）

AS07 的主題是「LLM-based Chatbot Design」，期末很可能延續這套做法：

- **Chatbot 架構：** 設計使用者介面、後端伺服器、LLM API 之間的互動。
- **Prompt 與 context 管理：** 用系統提示定義 chatbot 行為，管理多輪對話歷史與 context。
- **評估與迭代：** 用代表性問題測試回應，找出失敗案例，依觀察修正設計。
- AS07 的作法：用 Claude Code 或 Codex 開專案資料夾、先 /init；資料夾分 src/、prompts/（系統提示每版另存 system_v0.md、v1…）、tests/、output/、logs/；用 hook 記錄 prompt 到 logs/prompts.jsonl；每輪在 LOG.md 追加工作日誌；API key 放 key.env，用 python-dotenv 讀，不能寫進程式或印出。
- AS07 課堂提出的五類設計問題：AI 會不會用自己的知識回答（而非知識庫）、使用者問無關問題、使用者要系統做專業判斷時回答到什麼程度、辨認需要真人處理的訊號、有人故意攻擊系統。
- 注意：AS07 的課程共用 API key 寫明作業結束後會撤銷，期末要用什麼 API 需另外確認。

## 4. Slide 2 的主要論點

- ChatIR（NeurIPS 2023）：對話五輪後找到目標圖約 78%，只搜一次約 64%。可用來回答「為什麼用 chatbot 而不是搜尋頁」。
- 現有相近產品：Pinterest Assistant（2025/11，偏購物）、Depositphotos／Freepik 的 AI assistant（圖庫內聊天找素材）、Inspo AI（自然語言找 UI 設計參考）。
- Amazon Rufus 在 2026 年 5 月已改名 Alexa for Shopping，引用時用新名稱。

## 5. 想請 Claude 接著做的事

- 幫我收斂服務對象與使用情境（Page 2、3）
- 設計系統架構與一次提問的資料流，標出 AI 用在哪些環節（Page 4）
- 決定 demo 方式，並規劃能在 12/21 前做出來的最小可行版本

---

# 附錄：相關概念與經典案例（related-work.md 全文）

# 對話式視覺參考檢索助理：相關概念與經典案例

> AISS115 期末 chatbot 報告用｜整理日期：2026-12-13｜每筆出處都已開啟原始頁面核對

## 這個概念是什麼

**對話式視覺參考檢索助理**：使用者用自然語言（加上可選的參考圖）描述想找的視覺素材，系統在多輪對話中追問、比較、修正，逐步收斂到符合需求的圖片或參考。它橫跨五個研究脈絡：「怎麼在對話中找圖」（1、2）、「怎麼透過提問了解偏好」（3）、「為什麼創作者需要這種工具」（4）、「背後靠什麼技術」（5）。

---

## 1. Conversational / Interactive Image Retrieval（對話式／互動式影像檢索）

**定義**：使用者在多輪互動中給回饋，系統每輪更新結果，逐步找到目標圖片。

| 案例 | 年份 | 作者／公司 | 發表處 |
|---|---|---|---|
| **Dialog-based Interactive Image Retrieval** | 2018 | Xiaoxiao Guo, Hui Wu, Yu Cheng, Steven Rennie, Gerald Tesauro, Rogerio Feris | NeurIPS 2018 |
| **ChatIR**（Chatting Makes Perfect: Chat-based Image Retrieval） | 2023 | Matan Levy, Rami Ben-Ari, Nir Darshan, Dani Lischinski | NeurIPS 2023 |
| **Google Search AI Mode 視覺探索**（產品） | 2025 | Google | 官方部落格公告 |

- **Dialog-based Interactive Image Retrieval**
  - 說明：讓使用者用自然語言描述「想要怎樣不同」，而不是只能按「相關／不相關」或勾固定屬性；以強化學習訓練，並用模擬使用者取代昂貴的人工對話資料，在鞋款檢索上驗證。
  - 關聯：這篇是「用對話找圖」的奠基研究，直接證明自然語言回饋比傳統篩選回饋更有效。
  - 出處：https://papers.nips.cc/paper/7348-dialog-based-interactive-image-retrieval ；https://arxiv.org/abs/1805.00145
- **ChatIR**
  - 說明：用大型語言模型在使用者第一次描述後主動追問，釐清他想找的圖。在 5 萬張圖的資料庫中，對話 5 輪後成功率約 78%，單次文字搜尋約 64%。
  - 關聯：和你的 chatbot 設計最像（LLM 主動提問），而且有數字可直接放進投影片。
  - 出處：https://arxiv.org/abs/2305.20062
- **Google Search AI Mode 視覺探索**（2025-09-30 公告，美國英文版先上線）
  - 說明：使用者用文字或上傳圖片提問，得到一組圖片，再用對話持續修正（例如「多給我這種風格的」）；每張圖都連回原始來源。
  - 關聯：大型搜尋引擎已把「對話式找圖」做成產品，說明這個方向有實際需求。
  - 出處：https://blog.google/products/search/search-ai-updates-september-2025/

---

## 2. Composed Image Retrieval（組合式影像檢索，CIR）

**定義**：查詢 = 一張參考圖 + 一段文字修改，例如「像這張，但改成夜景／換成綠色」。

| 案例 | 年份 | 作者／公司 | 發表處 |
|---|---|---|---|
| **Composing Text and Image for Image Retrieval – An Empirical Odyssey** | 2019 | Nam Vo, Lu Jiang, Chen Sun, Kevin Murphy, Li-Jia Li, Li Fei-Fei, James Hays | CVPR 2019 |
| **CIRR 資料集 + CIRPLANT** | 2021 | Zheyuan Liu, Cristian Rodriguez-Opazo, Damien Teney, Stephen Gould | ICCV 2021 |
| **Google Lens Multisearch**（產品） | 2022 | Google | 官方部落格公告 |

- **Composing Text and Image for Image Retrieval**
  - 說明：正式定義「圖片 + 文字修改」的檢索任務，學習把兩者組合成一個向量，讓它接近目標圖；在 Fashion-200k、MIT-States 和一個以 CLEVR 合成的資料集上測試。官方程式碼庫名為 tirg，後續文獻常以 TIRG 稱呼這個方法。
  - 關聯：使用者常說「像這張但……」，這篇是處理這種需求的起點。
  - 出處：https://research.google/pubs/composing-text-and-image-for-image-retrieval-an-empirical-odyssey/ ；https://arxiv.org/abs/1812.07119
- **CIRR + CIRPLANT**
  - 說明：之前的 CIR 研究多侷限在時尚等窄領域，這篇建立 3.6 萬多組真實生活照片的「圖片 + 修改文字」資料集 CIRR，並提出運用預訓練視覺語言模型的 CIRPLANT。
  - 關聯：你的素材不只時尚，CIRR 是開放領域 CIR 的代表基準。
  - 出處：https://openaccess.thecvf.com/content/ICCV2021/html/Liu_Image_Retrieval_on_Real-Life_Images_With_Pre-Trained_Vision-and-Language_Models_ICCV_2021_paper.html
- **Google Lens Multisearch**（2022-04-07 公告）
  - 說明：在 Google Lens 拍照或截圖後再加一段文字，同時用圖和字搜尋。官方例子：截一張橘色洋裝，加上「green」找同款綠色。
  - 關聯：CIR 已經是一般人在用的功能，你的 chatbot 可以把它延伸成多輪對話。
  - 出處：https://blog.google/products/search/multisearch/

---

## 3. Conversational Recommender Systems（對話式推薦系統，CRS）

**定義**：系統透過提問了解使用者偏好，再推薦項目；套用到圖片，就是「先問清楚風格、用途，再給素材」。

| 案例 | 年份 | 作者／公司 | 發表處 |
|---|---|---|---|
| **Towards Conversational Recommender Systems** | 2016 | Konstantina Christakopoulou, Filip Radlinski, Katja Hofmann | KDD 2016 |
| **MMD 資料集**（Towards Building Large Scale Multimodal Domain-Aware Conversation Systems） | 2018 | Amrita Saha, Mitesh M. Khapra, Karthik Sankaranarayanan | AAAI 2018 |
| **Amazon Rufus**（產品，現名 Alexa for Shopping） | 2024 | Amazon | 官方新聞稿 |

- **Towards Conversational Recommender Systems**
  - 說明：提出「該問新使用者哪些問題」的偏好探詢框架，用 bandit 式的探索與利用策略挑問題；只問兩個問題，推薦表現就比靜態模型高約 25%。
  - 關聯：支持你的 chatbot 先問少數關鍵問題（用途、風格、授權），而不是丟出一大堆結果。
  - 出處：https://www.microsoft.com/en-us/research/publication/towards-conversational-recommender-systems/
- **MMD**
  - 說明：與時尚零售專家合作，建立超過 15 萬段「顧客 vs. 店員」的多模態對話，店員回應可以是文字，也可以是挑出最適合的圖片。
  - 關聯：少數同時處理「對話」和「用圖片回應」的經典資料集，跟你的情境最接近。
  - 出處：https://research.ibm.com/publications/towards-building-large-scale-multimodal-domain-aware-conversation-systems ；https://arxiv.org/abs/1704.00200
- **Amazon Rufus**（2024-02-01 公告；官方頁面註明 2026-05-13 改名為 Alexa for Shopping）
  - 說明：以 Amazon 商品目錄、評論與問答訓練的生成式 AI 購物助理，回答「買耳機要注意什麼」這類問題、比較商品並推薦。
  - 關聯：「用對話取代篩選器」的商業代表案例；不過它推薦的是商品，不是圖片。
  - 出處：https://www.aboutamazon.com/news/retail/amazon-rufus

---

## 4. Creativity Support Tools（創意支援工具，CST）

**定義**：HCI 領域對「幫人發想、探索、累積靈感」工具的統稱，包含 mood board 與視覺參考收集。

| 案例 | 年份 | 作者／公司 | 發表處 |
|---|---|---|---|
| **Creativity Support Tools: Accelerating Discovery and Innovation** | 2007 | Ben Shneiderman | Communications of the ACM, 50(12) |
| **May AI?** Design Ideation with Cooperative Contextual Bandits | 2019 | Janin Koch, Andrés Lucero, Lena Hegemann, Antti Oulasvirta | CHI 2019 |
| **Pinterest**（產品） | — | Pinterest | 官方公司頁 |

- **Shneiderman (2007)**
  - 說明：提出 CST 的設計原則，第一條就是「支援探索式搜尋（exploratory search）」，因為看到大量相似的既有作品能幫人進入創意狀態；其他原則包括協作、保留嘗試紀錄，以及「低門檻、高天花板、寬牆面」。
  - 關聯：直接回答「為什麼找靈感不能只靠關鍵字搜尋」，是 slide 2 最好的理論依據。
  - 出處：https://cacm.acm.org/magazines/2007/12/5511-creativity-support-tools-accelerating-discovery-and-innovation/fulltext ；https://www.cs.umd.edu/~ben/papers/Shneiderman2007Creativity.pdf
- **May AI?**
  - 說明：數位 mood board 工具，AI 依設計任務推薦視覺靈感並說明理由，在「探索新素材」和「延續設計者喜歡的方向」之間取得平衡，最後的拼貼仍由設計者決定。
  - 關聯：AI 當「共同發想夥伴」而非代替決策，可以作為你 chatbot 互動設計的參考。
  - 出處：https://userinterfaces.aalto.fi/ccb/
- **Pinterest**
  - 說明：自稱「讓人搜尋、收藏、購物的視覺靈感平台」，每月超過 6 億人使用，是蒐集視覺參考與製作 mood board 最常見的工具。
  - 關聯：這是你的使用者目前最可能的替代方案，報告中可以說明你的 chatbot 和它差在哪。
  - 出處：https://newsroom.pinterest.com/en/company

---

## 5. Multimodal Embeddings + Retrieval / Multimodal RAG（多模態嵌入與檢索增強生成）

**定義**：把圖片和文字轉成同一個向量空間，用相似度找圖；再把找到的圖文交給生成模型回答，就是 multimodal RAG。

| 案例 | 年份 | 作者／公司 | 發表處 |
|---|---|---|---|
| **CLIP**（Learning Transferable Visual Models From Natural Language Supervision） | 2021 | Alec Radford, Jong Wook Kim, Chris Hallacy 等 12 人（OpenAI） | ICML 2021 |
| **MuRAG** | 2022 | Wenhu Chen, Hexiang Hu, Xi Chen, Pat Verga, William Cohen | EMNLP 2022 |
| **Visual Search at Pinterest**（實際系統） | 2015 | Yushi Jing, David Liu, Dmitry Kislyuk 等（Pinterest） | KDD 2015 |

- **CLIP**
  - 說明：用網路上約 4 億組「圖片－說明文字」訓練，讓圖片與文字在同一空間對齊；不需針對任務再訓練，就能用文字描述辨識或搜尋圖片。
  - 關聯：大多數「用一句話找圖」系統的核心元件，你的 chatbot 檢索層很可能就是 CLIP 或它的後繼模型。
  - 出處：https://proceedings.mlr.press/v139/radford21a.html ；https://arxiv.org/abs/2103.00020
- **MuRAG**
  - 說明：早期的多模態 RAG，外部記憶同時包含圖片與文字，在 WebQA 和 MultimodalQA 上比既有模型高 10–20 個百分點。
  - 關聯：說明「先檢索圖文、再讓模型生成回答」這種架構的學術來源。
  - 出處：https://aclanthology.org/2022.emnlp-main.375
- **Visual Search at Pinterest**
  - 說明：Pinterest 說明小團隊如何建置大規模視覺搜尋，並用在「Related Pins」與「Similar Looks」（點圖中物件找相似單品）等功能，線上實驗顯示提升使用者互動。
  - 關聯：證明「用圖找相似圖」在真實產品中可行，也和第 4 節的 Pinterest 互相呼應。
  - 出處：https://arxiv.org/abs/1505.07647

---

## 怎麼用在 Slide 2：為什麼是 chatbot，不是 FAQ 或搜尋頁

1. **視覺需求很難一次說清楚。** 找參考圖的人常常只知道「感覺」，關鍵字搜尋要求使用者一次講對。Guo et al. (2018) 與 ChatIR (2023) 顯示多輪對話能逐步收斂；ChatIR 對話 5 輪後成功率約 78%，單次搜尋約 64%。
2. **使用者最自然的表達是「像這張，但……」。** 搜尋頁很難處理這種相對描述，CIR 研究（Vo et al., 2019；CIRR, 2021）和 Google Lens Multisearch 正是為此而生。
3. **少數好問題比一長串篩選器有效。** CRS 研究（Christakopoulou et al., 2016）指出問兩個問題就能明顯改善推薦，chatbot 可以主動問用途、風格、授權，FAQ 做不到。
4. **找靈感本質上是探索，不是查答案。** Shneiderman (2007) 把「支援探索式搜尋」列為創意支援工具的第一原則；FAQ 只能回答預設問題，無法陪使用者探索。
5. **業界已經往這個方向走。** Google AI Mode（2025）與 Amazon Rufus（2024）都用對話取代篩選器，你的 chatbot 是把同樣的思路聚焦在視覺參考這個特定族群。

建議 slide 2 可以只放 1、2、4 三點，各配一個案例名稱；其餘當作口頭補充或備用。
