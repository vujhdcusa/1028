# 走查修正 A 批報告

起點 a94afdd6；分支 claude/integration-1126。R3a、R9 已確認先前修好，未重做。
測試指令（一次一檔、依序）：`D:/democase/ai/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=D:/t/md tests/<檔>.py`
每項都先補測試再改；沒有啟動伺服器、沒有開子代理、沒有推送。

## 提交清單（由舊到新）
3b084b18 R1／f90f550e R2 R5a／85170538 R3b W5／e27c6228 R6／91132041 R10／f5323b5f R3c W2 W4 W7 R22／7a257679 R7 W3／f12dc749 W6／d0f647fb W1（開發日誌與最後補充另見最終提交）

## 逐項
- R1：兩個我的檔案表格與證照表格加 `sv2-table--stack`；手機單欄、操作格橫排換行、按鈕最小高 44px。檔案：`app/templates/student_files.html`（第 20、47 行）、`app/templates/learning_profile.html`（第 40 行）、`app/static/css/student-v2/ocr.css`（第 69～73 行）。測試：`tests/test_my_files.py::test_r1_my_files_tables_use_stack_class_for_mobile`。影響：共用規則只對有 `--stack` 的表格生效，所以成績表（course-table）、辨認確認頁（`sv2-table` 但沒加類別）版面不變；證照頁（learning_profile 的文件表）有套用。
- R2：`app/templates/student_portfolio.html`（第 8～12、31～38 行等）：`own_page` 時頁首放「＋ 新增實習／學習檔案」，不放獎懲缺曠按鈕與第二標題，也隱藏學校適合與類別篩選；`app/templates/partials/nav.html`（`data_tabs`）開關開時加「實習」「學習檔案」；`app/templates/student_record_summary.html` 與 `student_portfolio_form.html` 導覽亮對應格；`shell.css` 第 1080 行附近手機分頁改單列可滑。測試：`tests/test_my_data_overview.py`（更新 F3 的 `test_filtered_list_pages_keep_my_data_nav_lit`、摘要頁測試，新增 3 個 r2 測試）。
- R3b：`student_record_summary.html`：按鈕 `data-busy-text`、表單 `action="#ai-draft"`、`<div id="ai-draft">` 包住錯誤與草稿。測試：`tests/test_record_summary.py` 新增 2 個。
- R3c：`student_portfolio_form.html` 頁首兩顆錨點（`#evidence-title`、`#ai-summarize`）；`design-system.css` 新增 `ul[data-project-links] { overflow-wrap: anywhere; }`。測試：`tests/test_link_preview.py::test_w7_r22_r3c_edit_page_link_area`。
- R6：`app/templates/partials/record_fields.html` `cat_text` 補 internship、coursework、award（例子皆合成、標「範例」）。測試：`tests/test_my_data_categories.py::test_r6_*`。
- R10：`app/routes/student.py`：`_portfolio_list_url` 認得專題、實習、學習檔案、獎狀；新增與編輯存檔都導回原分類清單帶 `added=<編號>` 與 `#record-<編號>`；清單頁只有 `added` 帶分類代號時才顯示「已新增一筆」（舊連結相容），所以只剩 `flash_done` 一則；編輯頁返回鈕與麵包屑回原分類。副作用：確認、刪除、取消後也回原分類清單。測試：`test_r10_*` 兩個。
- R5a：`shell.css` 第 1097 行附近選擇器加 `student-my-data`、`student-awards`（影響總覽頁與獎狀頁的寬度）。測試：`test_r2_mobile_subnav_is_single_scroll_row` 檢查規則存在（版面寬度本身沒量，需控制者在 5075 目視）。
- R7：`app/services/journey_service.py` 的項目加 `category`；`app/services/journey_home.py` 新增 `NOTE_LABELS`，便條文字用原始分類名，`key`（顏色）不變。專題寫「專題」。測試：`tests/test_journey_home.py::test_r7_*`。
- W1：`app/services/package_exclusion.py` 新增 `CHAPTER_PRIMARY_KEY`、`chapter_keys`；`app/services/package_service.py` 的 `_confirmed_records`、`_unconfirmed_count` 改用它。準備度與必備判斷仍用 `portfolio_keys`。簡歷表（`paper_resume`）沒動。測試：`tests/test_package_docx.py::test_w1_record_appears_in_only_one_chapter`（標題含「專題」的競賽只在競賽章、實習只在專題章、未知分類補位）。
- W2：`evidence_upload`（student.py 第 1509 行附近）實習、學習檔案比照專題：提示「內容有變更，請確認後再按確認」並導回 `#project-links-title`。測試：`tests/test_link_preview.py::test_w2_*`。
- W3：`app/services/internship_resume.py` 第 207 行，專題標「專題」。測試：`test_resume_options_label_internship_and_award_by_real_category` 加專題。
- W4：`student_portfolio_form.html` `link_mode` 補括號。測試：`test_w4_link_mode_has_parentheses`（檢查模板文字）。
- W5：`student_record_summary.html`、`student_project_analysis.html` 拿掉 `</label><br>`。測試：`test_r3b_ai_form_has_busy_text_and_draft_anchor`。
- W6：`app/services/award_gallery.py` `AWARD_NAME_WORDS` 改 獎狀、證書、感謝狀、獎。原測試的「榮譽狀.png」依新規則不再列入，已改成驗證「狀況說明」「現狀」不列入。測試：`tests/test_award_gallery.py`。
- W7：編輯頁連結清單只留名稱文字、macro 的「在新分頁開啟」與移除按鈕。測試同 R3c。
- R22：`partials/link_preview.html` iframe 加 `onerror`，並固定加說明「看不到預覽時，請按下面的『在新分頁開啟』」。測試同 R3c。

## 共用 CSS 影響
- `shell.css`：手機（720px 以下）所有有「我的資料」分頁列的學生頁（成績單、證照、獎狀、總覽、活動與經歷、專題、實習、學習檔案、我的檔案）分頁列改單列左右滑；1100 寬規則多套用總覽頁、獎狀頁。
- `ocr.css`：只影響加了 `sv2-table--stack` 的表格（我的檔案兩表、證照頁文件表）。
- `design-system.css`：只影響編輯頁的連結清單與預覽說明。

## 測試結果（皆為依序單檔）
test_my_data_overview 16 通過；test_my_data_categories 16 通過；test_link_preview 36 通過；test_record_summary 14 通過；test_award_gallery 6 通過；test_my_data_package 6 通過；test_package_docx 11 通過；test_my_files 6 通過；test_journey_home 22 通過；test_assistant_confirm_versions 44 通過；test_internship_resume_draft 30 通過；test_journey_service 5 通過。

## 疑慮
- CSS 只能靠規則字串測試，手機實際版面（R1、R2、R5a）需在 5075 以手機寬度目視。
- R10 讓確認、刪除也回原分類清單；獎狀分類的清單在 `?category=award`，導覽亮「活動與經歷」。
- 工作目錄有不是我造成的未追蹤資料夾 `.agents/`，未動。
