"""學生上傳自己改好的備審（2026-12-28 使用者：「備審上傳 Word 要加，PDF 刪掉」；上一屆評審建議「上傳最後版本備審供導師參考」）。

- 只收 Word（.docx、.doc），一份最多 30 MB（使用者 12-28 決定；備審常放作品圖）；PDF 不收。要多收一種格式，改下面的 ACCEPT 與 ACCEPT_TEXT。
- 跟著「某一個目標校系」存：每個校系的備審內容不同，學生在那個校系的備審頁上傳，導師在同一個校系底下看到。
- 沿用實習履歷上傳（app/services/internship_uploads.py）的存檔、檢查與預覽，不另外寫一套、不新增資料表：
  每次上傳另存一筆 learning_profile_outputs（output_type＝package_upload，content_json 多記 program_id），舊的保留不刪。
- 檔案放在 UPLOAD_FOLDER/package-uploads/<學生編號>/<隨機名>.<副檔名>；不送 AI。
- 誰看得到由路由決定（app/routes/package_upload.py）：本人、班導、科主任與副主任；科助看不到。
"""
from datetime import datetime, timedelta, timezone

from app.models import StudentTarget
from app.services import internship_uploads as base

OUTPUT_TYPE = "package_upload"
ACCEPT = (".docx", ".doc")
ACCEPT_TEXT = "只收 Word 檔（.docx、.doc）。如果手上是 PDF，請回到 Word 另存成 .docx 再上傳。"
UploadError = base.UploadError
SameUploadError = base.SameUploadError
# 12-28 大測試 S-05：同一個校系、同一個檔名、內容一模一樣的檔 1 分鐘內重複送（連點、重新整理）只留一筆
SAME_TEXT = "這份剛剛已經傳過了，已經存好，不用再傳一次。"
MIMETYPES = base.MIMETYPES
# 12-28 審查後加：只有「志願序」裡的校系能上傳、導師與科主任也只看得到志願序裡的（比照導師端既有規則 is_favorite=False）。
NOT_RANKED_TEXT = "這個校系還在收藏裡，導師看不到；先把它排進志願序，再回來上傳。"
# 12-28 審查後加：同一位學生 10 分鐘內最多傳 10 份（每份都會在背景開一次 Word 轉檔，連續傳太多會拖慢整站）。
RATE_COUNT = 10
RATE_MINUTES = 10
RATE_TEXT = "你在 10 分鐘內已經上傳 10 份了，請等幾分鐘再傳。"


# 這個校系是不是在這位學生的志願序裡（收藏的、已經拿掉的都不算）
# 讀寫的資料表：學生升學目標
# 功能 S-57、T-10、T-26、F-21、F-31｜共用程式
def in_preferences(student_id, program_id):
    if not program_id:
        return False
    return StudentTarget.query.filter_by(student_id=student_id, rule_version_id=program_id, is_favorite=False).first() is not None


def _recent_count(student):
    since = datetime.now(timezone.utc) - timedelta(minutes=RATE_MINUTES)
    count = 0
    for row in base.list_for(student, output_type=OUTPUT_TYPE):
        made = row.created_at
        if made is None:
            continue
        if made.tzinfo is None:   # 資料庫取回來的時間不帶時區，存的是世界標準時間
            made = made.replace(tzinfo=timezone.utc)
        count += made >= since
    return count


# 存一份學生上傳的備審（檢查沿用實習履歷上傳）
# 讀寫的資料表：學習歷程產出
# 功能 S-57｜共用程式
MAX_BYTES = 30 * 1024 * 1024  # 備審一份最多 30 MB；全站一次送出的上限也是 30 MB（app/config.py），所以畫面上先擋


def save(student, program, upload):
    if not in_preferences(student.id, program.id):
        raise UploadError(NOT_RANKED_TEXT)
    if _recent_count(student) >= RATE_COUNT:
        raise UploadError(RATE_TEXT)
    return base.save(student, upload, output_type=OUTPUT_TYPE, accept=ACCEPT, accept_text=ACCEPT_TEXT,
                     label="備審資料", check_owner=False, extra={"program_id": int(program.id)},
                     max_bytes=MAX_BYTES, same_text=SAME_TEXT)


# 列出這位學生上傳過的備審（新的在上面）；給校系就只列那個校系的
# 讀寫的資料表：學習歷程產出
# 功能 S-57、T-10、F-21｜共用程式
def list_for(student, program=None):
    rows = base.list_for(student, output_type=OUTPUT_TYPE)
    if program is None:
        return rows
    return [row for row in rows if program_id_of(row) == program.id]


# 把這位學生上傳的備審照校系分組：{校系編號: [新的在上面]}
# 功能 T-10、F-21｜共用程式
def by_program(student):
    groups = {}
    for row in list_for(student):
        groups.setdefault(program_id_of(row), []).append(row)
    return groups


# 這一筆上傳是哪個校系的
# 功能 S-57、S-78、T-10、T-26、F-31｜共用程式
def program_id_of(row):
    return (row.content_json or {}).get("program_id")


# 是不是備審上傳的紀錄（別種產出一律不算，網址亂填編號拿不到別的檔）
# 功能 S-78、S-79、S-80、S-81、T-26、T-27、T-28、T-29、F-31、F-32、F-33、F-34｜共用程式
def is_upload(row):
    return bool(row) and row.output_type == OUTPUT_TYPE


# 檢視頁要用的資料：顯示方式、頁數、轉成網頁的內容（沿用實習履歷的預覽）
# 功能 S-78、T-26、F-31｜共用程式
def preview(row):
    if base.preview_state(row) == "html":
        base.start_pdf_preview(row)   # Word 在背景轉成頁面圖，轉好前先給網頁版
    state = base.preview_state(row)
    return {"state": state, "pages": base.page_images(row) if state == "pdf" else 0,
            "docx_html": base.preview_html(row) if state != "pdf" else None}


path_of = base.path_of
page_image_path = base.page_image_path
inline_pdf = base.inline_pdf
start_pdf_preview = base.start_pdf_preview
