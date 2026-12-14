# 資料來源與授權

每取得一份資料（圖庫、圖片、metadata、API）就追加一列。授權不明的資料不使用。

| 日期 | 名稱 | 來源網址 | 授權 | 取得方式 | 存放路徑 | 備註 |
|---|---|---|---|---|---|---|
| 2026-12-14 | Rijksmuseum 海報清單 | https://data.rijksmuseum.nl/search/collection?type=poster&imageAvailable=true | 清單本身為 metadata（Rijksmuseum Data Services 開放提供） | `src/fetch_rijksmuseum.py ids`（免 key） | data/raw/rijksmuseum/search_ids_20261214.jsonl | 5,047 件有圖片的海報 |
| 2026-12-14 | Rijksmuseum 海報詮釋資料（Linked Art JSON-LD） | https://id.rijksmuseum.nl/<編號> | metadata 開放提供；每件作品的圖片授權另見各件欄位 | `src/fetch_rijksmuseum.py objects --limit 1200`（固定亂數種子 20261214 抽樣）；`parse` 整理 | data/raw/rijksmuseum/objects/；data/processed/rijksmuseum/records.jsonl | 1,200 件：PDM 1.0 共 1,105 件、In Copyright 共 95 件（後者只留連結，不下載圖片）；標題與說明多為荷蘭文 |
| 2026-12-14 | Rijksmuseum 海報圖片 | https://iiif.micr.io/<id>/full/!1024,1024/0/default.jpg | 逐件標示為公有領域標示 PDM 1.0；使用時標示 Rijksmuseum | `src/fetch_rijksmuseum.py images --max 600`（從 1,105 件可下載者中抽 600） | data/raw/rijksmuseum/images/ | 600 張，長邊 1024 px，共約 76 MB；部分 1970 年代以後作者標為 anonymous 的作品被館方標為 PDM，用於簡報前再逐件確認 |
| 2026-12-14 | Rijksmuseum 海報圖片（更正） | 同上 | 同上 | 修正 parse 的館藏號欄位後重跑 `images --max 600` | data/raw/rijksmuseum/images/ | 4 筆館藏號原本誤取序號（1、2、3），其中 2 筆在抽樣內，已用正確館藏號補下載；舊檔 2.jpg、3.jpg 依 data/raw 不修改規則保留，統一目錄不引用 |
