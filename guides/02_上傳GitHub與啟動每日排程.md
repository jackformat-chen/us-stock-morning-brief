# 指南 02：上傳到 GitHub 並啟動每日自動排程

全程使用瀏覽器點擊，**不需要在電腦安裝 Git 或打指令**。

---

## 步驟一：建立 GitHub 專案（約 2 分鐘）

1. 打開 `https://github.com` 並登入（如果還沒有帳號，免費註冊一個即可）。
2. 點右上角的 **`+`** → **「New repository」**。
3. 填寫設定：
   * **Repository name**：填 `us-stock-morning-brief`
   * **權限選擇（重要說明）**：
     * **推薦選 `Public`（公開）**：GitHub Actions 免費無限分鐘 ＋ **免費開啟 GitHub Pages**（這樣 iPhone Apple Podcast 和捷徑就能免費直接抓 MP3！）。別擔心隱私——**你的 API 金鑰全部加密鎖在 Secrets 裡外人看不到，且自選股只會有代碼、不會包含你的持股張數或帳戶金額**。
     * 若你希望專案設為 `Private`（私人），GitHub 免費版無法使用 GitHub Pages，則可改用 Google Drive App 聽 MP3（或未來改接免費的 Netlify 託管 MP3）。
   * 勾選 **「Add a README file」** 旁的不要勾（保持空白專案即可），按下方綠色按鈕 **「Create repository」**。

---

## 步驟二：用瀏覽器把專案檔案傳上去（約 2 分鐘）

1. 在剛建好的空專案頁面，點中間偏上方的藍色文字 **「uploading an existing file」**。
2. 打開電腦的檔案總管，前往：
   ```text
   C:\Users\jackf\.gemini\antigravity\scratch\us-stock-morning-brief
   ```
3. **全選資料夾內的所有檔案與資料夾**（包含 `.github` 資料夾、`src` 資料夾、`guides` 資料夾、`requirements.txt`、`watchlist.txt`、`README.md` 等），直接用滑鼠**拖曳**進瀏覽器的虛線框內。
   > 小提醒：若檔案總管看不到 `.github` 資料夾，請在檔案總管上方點「檢視」→ 勾選「隱藏的項目」。
4. 等上傳條跑完後，滑到最下面按綠色按鈕 **「Commit changes」**。

---

## 步驟三：把指南 01 的 3 個金鑰放進 GitHub Secrets（約 2 分鐘）

1. 在專案頁面上方點 **「Settings（設定）」**。
2. 左側選單找到 **「Secrets and variables」→「Actions」**。
3. 在 **Secrets** 分頁，點 **「New repository secret」**，依序新增以下 **4 個** 機密資料：

| Name（名稱，完全照打） | Secret（貼上的內容） |
| :--- | :--- |
| `GEMINI_API_KEY` | 指南 01 取得的 `AIza...` 金鑰 |
| `GOOGLE_DRIVE_FOLDER_ID` | 指南 01 取得的 Google Drive 資料夾 ID |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | 指南 01 下載的 `.json` 檔案**全部內容**（從 `{` 到 `}` 完整貼上） |
| `PODCAST_SECRET_PATH` | 自己隨便打一串英數字（例：`jack-us-brief-9821`），當作你的專屬 Podcast 路徑 |

---

## 步驟四：開啟 GitHub Pages（讓 iPhone 抓得到 MP3 與 Podcast）

1. 在同一個 **Settings** 頁面，左側選單點 **「Pages」**。
2. 在 **Build and deployment → Source** 選 **「Deploy from a branch」**。
3. **Branch** 選 **`main`**，旁邊資料夾選 **`/docs`** → 按 **「Save」**。
   > 如果這時還沒看到 `/docs` 選項沒關係，先做完下面「步驟五：手動試跑一次」就會自動產生 `docs` 資料夾，再回來把 `/docs` 選起來按 Save 即可！

---

## 步驟五：一鍵手動試跑，馬上驗收成果！（約 3 分鐘）

1. 點專案頁面上方的 **「Actions」** 分頁。
2. 左側點 **「Daily US Stock Morning Brief」**。
3. 點右側的 **「Run workflow」** → 再按綠色的 **「Run workflow」** 開始執行！
4. 等待約 2–3 分鐘變成綠色勾勾 ✅ 後，你的三個專屬網址如下（把 `你的帳號` 與 `你的密徑` 換成你剛才設定的字；執行紀錄裡為了保護隱私會把密徑遮罩顯示成 `***`）：
   * **Podcast RSS 網址**：`https://你的帳號.github.io/us-stock-morning-brief/你的密徑/feed.xml`
   * **最新 MP3 網址（iPhone 捷徑用）**：`https://你的帳號.github.io/us-stock-morning-brief/你的密徑/latest.mp3`
   * **大字體網頁播放器**：`https://你的帳號.github.io/us-stock-morning-brief/你的密徑/index.html`
5. 現在打開你的 **Google Drive →「美股每日早報」**，應該已經看到今天的 **大字體 PDF、Markdown 與 MP3** 乖乖躺在那裡了！

確認成功後，最後一步前往 👉 **[指南 03：設定 iPhone 捷徑與 HomePod mini 自動播報](03_iPhone捷徑與HomePodMini播放設定.md)**！
