# 給 GPT 的交接（2026-11-17 晚，Claude 額度將用完）

開工前先讀：`D:\democase\AGENTS.md`、`D:\democase\ai\AGENTS.md`、`D:\democase\ai\docs\05_交接與專案管理\現況一頁.md`（唯一的現況清單，做完要更新）。
**沒有使用者同意，不推送、不重啟公開展示站 5097、不合併新分支。**

## 一、整合分支目前狀態（`preview/student-v2`，工作目錄 `D:\democase\_worktrees\ai-wt-v2-preview`）

最新提交 `47fd2f1`，依序包含：
1. 組員老師端三項（`85cfef6`）
2. 專題作品集（GPT `6e85f90`＋Claude 補：移除貼錯連結 `17b537e`；導師頁網址顯示成連結、備審 Word 列出作品連結、去補連結 `d7b4321`；專題作品 1 件就算完成 `1f4d56c`，使用者決定）——合併提交 `7666cdc`、`816a7b5`
3. 背景方塊動畫（`feat/bg-animation`）——合併提交 `22136c4`
4. 小助手置中視窗：只搬了小助手自己的 3 筆提交（`fa24830`、`763d9a0`、`47fd2f1`，對應 `feat/assistant-dialog` 的 `d5a55bb`、`391a693`、`a089d34`）。**首頁改版（`feat/home-pieces`）沒有帶進來**，等使用者決定。

驗證：
- `816a7b5` 之前（含專題作品後續修正 `7666cdc`）：完整測試 1758 通過、2 略過；固定驗收 98 項通過。
- 合併背景動畫與小助手後（`47fd2f1`）：Claude 開始跑完整測試與驗收，記錄在 `D:\democase\_worktrees\ai-wt-v2-preview\logs\test-runs\merge-assistant.txt` 與 `merge-assistant-acceptance.txt`。**交接時跑到約 56%，尚未知道結果。** 請先看這兩個檔的最後一行；如果檔案沒寫完（程序被中止），請在該工作目錄重跑：
  ```
  D:\democase\ai\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --basetemp=logs/test-runs/merge-assistant
  D:\democase\ai\.venv\Scripts\python.exe -X utf8 scripts/acceptance_check.py
  ```
  （驗收占 5099 埠，先確認沒人用）。有失敗就照實寫進現況一頁，不要說通過。
  **更新：已跑完。完整測試 1769 通過、2 略過、0 失敗；固定驗收 100 項全部通過。** 不用重跑，直接把這組數字寫進開發日誌與現況一頁。

## 二、請 GPT 做的文件工作

1. **開發日誌**：在 `D:\democase\_worktrees\ai-wt-v2-preview\docs\03_開發紀錄\development-log.md` 最上面補一節「合併背景方塊動畫與小助手置中視窗」：寫上面第一節 3、4 點、合併時只解了開發日誌與 `scripts/acceptance_check.py` 的衝突（固定驗收只保留「學生可新增專題與作品集」和「小助手共用置中視窗控制」，首頁與實習履歷的檢查沒帶進來）、測試結果。
2. **現況一頁**：
   - 第二節「專題作品連結與小助手分析」那一列：補「專題作品 1 件已確認就算完成（`1f4d56c`，使用者決定）」，拿掉「待使用者決定」那句。
   - 第三節（已完成）補背景方塊動畫、小助手置中視窗已合併。
   - 更新紀錄最上面加一行。
3. **報告書與簡報裡的準備度規則**：如果有寫「專題作品 1 筆＝0.5、2 筆以上＝1」，改成「1 件已確認就算完成」。報告書最新版是 `D:\democase\ai\docs\01_正式規格\正式報告書\資管科智慧學習歷程系統_專題報告書_V2_2026-11-17.docx`（另一個 Claude 對話已改 13 項必改、換了甘特圖；**ERD 和展示截圖還沒更新，還沒上傳雲端**）。檢核清單在同資料夾 `雲端文件檢核_2026-11-17.md`。報告書寫作日誌放同資料夾 `寫作日誌.md`。
4. **簡報整合**：照 `D:\democase\ai\docs\05_交接與專案管理\給GPT的任務_簡報整合_2026-11-17.md`（只能用 11-17 版流程圖與底稿）。
5. 原本就交給 GPT 的：B3（流程圖放進簡報）、B4（講稿與預想問答），提示詞在 `給GPT的提示詞_B3_B4.md`；B29（確認頁技術用詞等）。

## 三、還沒做完、不是文件的工作（記錄就好，GPT 不用做程式）

| 項目 | 狀態 |
| --- | --- |
| 組員老師端完整併入＋導師共同處理（多位導師、依學年度對應、看過人數） | 新對話已建分支 `feat/teacher-scope-full`（`D:\democase\_worktrees\ai-wt-teacher-scope-full`，還在 `47fd2f1`，**沒有任何程式修改**）。那個對話中途改去寫簡報任務檔，程式工作停著。下一個 Claude 接手。 |
| 首頁改版 `feat/home-pieces`（`D:\democase\_worktrees\ai-wt-home-pieces`，最新 `35e8c28`） | 未合併，等使用者決定。合併時要保留 Claude 的 `7270df1`，且小助手 3 筆提交已在整合分支，注意不要重複。 |
| 準備度與日曆 `fix/readiness-calendar` | GPT 的未提交修改還在工作目錄，未合併。 |
| 專題作品分析 | 真實小助手服務（沒有金鑰）、Canva（網站回 403）、手機畫面都未驗證。 |
| 推送與展示站 | 整合分支沒有推送；公開展示站 5097 還是舊版。都要使用者同意。 |
| 其他阻塞 | A12 寄信帳號、B5、B8（等 A7）、B17、B21、B23，見現況一頁。 |
