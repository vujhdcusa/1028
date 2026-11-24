# 招生時程「加入 Google 日曆」：Google Cloud 設定步驟

日期：2026-11-25（台灣時間）

適用：已經照《Google文件自傳編輯_設定步驟》建立過 Google Cloud 專案與 OAuth 用戶端的人。**不用另外建立新專案或新用戶端**，只要再做下面四件事。程式與測試都已完成，只差這份設定；沒設定時，按鈕會停用並顯示「此站尚未啟用 Google 授權」，其他功能照常。

## 2026-11-25 已完成的設定（Claude 在使用者已登入的瀏覽器操作）

專案：`smart-learning-demo`。

- 已啟用 Google Calendar API（狀態：已啟用）。
- 已在「資料存取權」加入範圍 `https://www.googleapis.com/auth/calendar.events.owned` 並儲存。
- 兩個網頁用戶端（網路用戶端 1、2）原本就登記了這四組網址的日曆回呼，不用再加：
  `https://anthem-wand-romp.ngrok-free.dev`（公開網址）、`http://127.0.0.1:5097`、`http://127.0.0.1:5019`、`http://127.0.0.1:5021`，路徑都是 `/student/calendar/google/callback`。
- 「目標對象」為外部、測試中，已有 5 位測試使用者（含 111534105、111534107、111534124 三個學校信箱、kimminnie20081127、lisa20051127）。**要示範的 Google 帳號必須在這份名單裡。**
- 用戶端 ID 與密鑰沒有動，也沒有複製或貼到任何地方。

**後來補登記（使用者同意）：** 在「網路用戶端 1」（目前各站使用的用戶端，ID 開頭 `59923489592-aqu35`）加入 5013、5241 兩個埠各四組回呼（登入、儲存、Google 文件、日曆），共 24 組，重新載入確認已存檔。還沒登記的只有 5093（我的測試站，用完即關）；其他新埠要在這個用戶端加 `http://127.0.0.1:<埠號>/student/calendar/google/callback`。公開網址維持 ngrok 固定網域，不要改用每次重開都會換的 trycloudflare 網址。

**各站如何拿到憑證：** `scripts/run_public_demo_google.py` 會從 `D:\democase\ai\instance\google-oauth\oauth.env` 讀用戶端 ID 與密鑰，並自動把 `GOOGLE_CALENDAR_REDIRECT_URI` 設成公開網址的日曆回呼；其他站（5019、5021 等）要在啟動時有這三個環境變數，按鈕才會亮。程式合併、重啟後，沒亮的站先查這裡。

---

## 這個功能做什麼

學生在招生時程頁按「加入 Google 日曆」→ 在同一個分頁選 Google 帳號並同意 → 自動回到本頁，顯示「新增 N 筆、更新 M 筆」。同步的內容是整份月曆：二技日程、各校日期、畢業檢核，以及學生自己新增的行程。之後有新增或修改，再按一次就更新，不會重複。

- 權限只要 `calendar.events.owned`：只能管理**系統自己建立的事件**，看不到也改不到學生日曆裡的其他事件。
- 系統不保存學生的 Google 授權，所以沒有自動同步；在本站刪掉的行程也不會自動從 Google 日曆移除。

## 要做的四件事（在 <https://console.cloud.google.com/> 用建立專案的那個 Google 帳號登入）

1. **啟用 Google Calendar API**：切換到原本的專案 →「API 和服務」→「程式庫」→ 搜尋 `Google Calendar API` →「啟用」。
2. **在 OAuth 同意畫面加一個範圍**：「Google Auth Platform」→「資料存取」→「新增或移除範圍」→ 加入 `https://www.googleapis.com/auth/calendar.events.owned` → 儲存。（原本的 `drive.file` 等範圍保留不動。發布狀態維持「測試」，要示範的 Google 帳號要在「測試使用者」名單裡。）
3. **在原本的 OAuth 用戶端加一個重新導向 URI**：「API 和服務」→「憑證」→ 點原本的「網頁應用程式」用戶端 →「已授權的重新導向 URI」→「新增 URI」：

   ```
   http://localhost:5019/student/calendar/google/callback
   ```

   埠號要和你實際開的展示站一致（5019 是目前的展示站）。如果用 `127.0.0.1` 開站，就要另外加 `http://127.0.0.1:5019/student/calendar/google/callback`，而且 `.env` 的值要和你實際開站的網址完全一樣（一個字都不能差）。
4. **在自己的 `.env` 加一行**（`.env` 不提交 Git，也不要貼到對話或文件裡）：

   ```
   GOOGLE_CALENDAR_REDIRECT_URI=http://localhost:5019/student/calendar/google/callback
   ```

   `GOOGLE_OAUTH_CLIENT_ID`、`GOOGLE_OAUTH_CLIENT_SECRET` 沿用原本已填的值，不用改。三個值都有，按鈕才會亮起來。

然後**重新啟動展示站**，用學生帳號登入 → 招生時程 → 按「加入 Google 日曆」。

## 公開展示網址（trycloudflare）要注意

臨時公開網址每次重開都會換，而 Google 只接受事先登記好的重新導向 URI，所以**公開網址上按這顆按鈕會失敗**（Google 顯示 `redirect_uri_mismatch`）。12/3 報告建議在**本機展示站**（`localhost`）示範這個功能；公開網址上按鈕維持原樣即可，不影響其他功能。

## 第一次按按鈕時會看到什麼

- Google 顯示「Google 尚未驗證這個應用程式」：測試模式的正常現象，按「進階」→「前往（不安全）」或「繼續」即可，不需要送審。
- 帳號不在「測試使用者」名單：Google 會擋下，回到步驟 2 把帳號加進名單。
- 授權後回到招生時程頁，最上面出現「已同步到你的 Google 日曆：新增 N 筆、更新 M 筆」，打開 Google 日曆就看得到。

## 示範結束後

- 到 <https://myaccount.google.com/permissions> 移除本系統的存取權。
- 同步進去的事件在學生自己的 Google 日曆，可直接刪除。
- 不再使用時，可把 `.env` 的 `GOOGLE_CALENDAR_REDIRECT_URI` 清空，按鈕就會自動停用。

## 常見錯誤

| 畫面或訊息 | 原因 | 處理 |
| --- | --- | --- |
| 按鈕是灰的，寫「此站尚未啟用 Google 授權」 | `.env` 三個值少一個 | 補齊後重啟展示站 |
| Google 顯示 `redirect_uri_mismatch` | `.env` 的網址和 Google 登記的不完全一樣（埠號、`localhost` 與 `127.0.0.1`、結尾斜線） | 兩邊改成一模一樣 |
| Google 顯示 `access_denied` 或「應用程式未通過驗證」擋住 | 帳號不在測試使用者名單 | 步驟 2 加入名單 |
| 回到本頁寫「未能確認所有行程都已同步」 | 連線中斷或 Calendar API 沒啟用 | 確認步驟 1 後再按一次，不會重複加入 |
