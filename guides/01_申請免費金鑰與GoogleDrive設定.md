# 指南 01：申請免費金鑰與 Google Drive 設定

這個步驟只需做一次，全程**免費**，我們要準備 **3 個資料**（建議先開一個記事本暫存起來，等一下貼進 GitHub）：

1. **Gemini API Key**（讓 AI 幫你分析美股與寫 Podcast 稿）
2. **Google Drive 資料夾 ID**（決定每天的 PDF 與 Markdown 存到哪裡）
3. **Google Cloud 服務帳號 JSON 金鑰**（讓雲端程式每天自動幫你上傳檔案，不會過期）

---

## 步驟一：取得免費 Gemini API Key（約 2 分鐘）

1. 用瀏覽器打開 **Google AI Studio**：`https://aistudio.google.com/apikey`
2. 登入你的 Google 帳號。
3. 點擊 **「Create API key（建立 API 金鑰）」**。
4. 複製產生出來的一串 `AIza...` 開頭文字，貼到記事本備用，標記為 **`GEMINI_API_KEY`**。

---

## 步驟二：建立 Google Drive「美股每日早報」資料夾與自選股清單（約 3 分鐘）

1. 打開你的 **Google Drive（雲端硬碟）**：`https://drive.google.com`
2. 在「我的雲端硬碟」點左上角 **「+ 新增」→「新資料夾」**，命名為 **`美股每日早報`**。
3. 點進這個 **`美股每日早報`** 資料夾，看一下瀏覽器最上方的網址列：
   ```text
   https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz
   ```
   最後面 `/folders/` 後面那一串英數字（例如 `1AbCdEfGhIjKlMnOpQrStUvWxYz`），就是你的 **`GOOGLE_DRIVE_FOLDER_ID`**！複製貼到記事本備用。
4. **建立你的自選股清單**（以後在 iPhone 上就能隨時修改）：
   * 在這個資料夾內，點左上角 **「+ 新增」→「Google 文件」**（或「Google 試算表」也可以）。
   * 把文件名稱改成 **`自選股`**（或 `watchlist`）。
   * 在裡面一行打一個你想追蹤的美股代碼，例如：
     ```text
     NVDA
     AAPL
     MSFT
     TSM
     VOO
     ```
   * 關掉即可自動儲存！以後買賣股票，只要用 iPhone 的 Google 文件 App 改這份清單，隔天早上就會自動追蹤新股票。

---

## 步驟三：建立免費 Google Cloud 服務帳號（約 5 分鐘）

這一步是讓雲端程式能安全地讀寫「你剛剛建的那一個資料夾」（它看不到你雲端硬碟裡的其他私密檔案）。

1. 打開 **Google Cloud Console**：`https://console.cloud.google.com/`
2. 點左上角專案選單 → 點 **「新增專案 (New Project)」** → 名字取 `us-stock-brief` → 按 **「建立」**，完成後切換到該專案。
3. **啟用 Google Drive API**：
   * 在上方搜尋欄輸入 **`Google Drive API`** → 點進去 → 按下藍色的 **「啟用 (Enable)」**。
4. **建立服務帳號 (Service Account)**：
   * 左側選單（或上方搜尋欄）找 **「IAM 與管理」→「服務帳戶 (Service Accounts)」**。
   * 點上方 **「+ 建立服務帳戶」**。
   * 名稱輸入 `brief-bot`，按 **「建立並繼續」** → 下一步都直接按 **「完成」**。
5. **下載 JSON 金鑰**：
   * 在清單中點進剛剛建立的 `brief-bot@...iam.gserviceaccount.com`。
   * 記下這串長得像 Email 的 **`client_email`** 地址！
   * 切換到上方的 **「金鑰 (Keys)」** 分頁 → 點 **「新增金鑰」→「建立新金鑰」** → 選 **JSON** → 按「建立」，電腦會自動下載一個 `.json` 檔案。
   * 用「記事本」打開這個 `.json` 檔案，裡面整段文字就是等一下要貼的 **`GOOGLE_SERVICE_ACCOUNT_JSON`**。
6. **把 Google Drive 資料夾共用給這個機器人（最關鍵的一步！）**：
   * 回到剛剛的 Google Drive **`美股每日早報`** 資料夾。
   * 在資料夾上按右鍵 → **「共用 (Share)」**。
   * 貼上第 5 步記下來的 `brief-bot@...iam.gserviceaccount.com`，權限選 **「編輯者 (Editor)」**，取消勾選通知（或直接按傳送）即可！

完成這三步後，就可以前往 👉 **[指南 02：上傳到 GitHub 並啟動每日自動排程](02_上傳GitHub與啟動每日排程.md)**！
