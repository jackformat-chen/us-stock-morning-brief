# 美股隔夜 AI 晨間深度早報 ＆ Podcast 自動化系統

這是一套**零月費／雲端全自動執行**的個人美股晨間簡報系統：
* **每天台灣時間早上 06:30 前自動完成**（電腦關機也能照常運作）
  * 週二～週六：**隔夜美股深度早報**
  * 週日：**本週美股總結與持股週報**
  * 週一：**本週美股財經大事與財報前瞻**
* **自動同步存入 Google Drive**：同時產出 **大字體護眼 PDF ＋ Markdown 純文字 ＋ MP3 語音檔**，依月份自動分類歸檔。
* **6–10 分鐘深度台灣中文 Podcast**：預設為一男一女自然財經對談（可一鍵改單人主播），支援 **iPhone 捷徑早晨自動播到手機擴音或 HomePod mini**，以及 **Apple Podcast App 隨時重播、倍速與快轉**。
* **手機隨時改自選股**：直接在 Google Drive 編輯 `watchlist` 文件／試算表，隔天立刻生效。

---

## 快速開始（只要照著這 3 份中文指南依序完成）

你**不需要在電腦安裝 Python 或 Git**，全程用瀏覽器點擊即可完成：

1. 👉 **[指南 01：申請免費金鑰與 Google Drive 設定](guides/01_申請免費金鑰與GoogleDrive設定.md)**（約 10 分鐘）
2. 👉 **[指南 02：上傳到 GitHub 並啟動每日自動排程](guides/02_上傳GitHub與啟動每日排程.md)**（約 8 分鐘）
3. 👉 **[指南 03：設定 iPhone 捷徑與 HomePod mini 自動播報](guides/03_iPhone捷徑與HomePodMini播放設定.md)**（約 5 分鐘）

---

## 常用客製化調整（在 GitHub 網頁就能改，不用動程式碼）

在你的 GitHub 專案頁點 **Settings → Secrets and variables → Actions → Variables**，新增以下變數即可調整：

| 變數名稱 | 預設值 | 可調整內容 |
| :--- | :--- | :--- |
| `PODCAST_STYLE` | `dual` | `dual`（一男一女財經對談）或 `single`（單人女主播） |
| `TTS_RATE` | `-3%` | 語音速度，例如 `-8%`（更慢更清楚）或 `+5%`（稍快） |
| `COLOR_SCHEME` | `tw` | `tw`（台灣習慣：紅漲綠跌）或 `us`（美股習慣：綠漲紅跌） |
| `PODCAST_KEEP_DAYS` | `14` | Podcast 保留最近幾天集數（Google Drive 會永久保留全部檔案） |
