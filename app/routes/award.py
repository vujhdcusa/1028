"""獎懲記錄匯入：上傳 → AI 逐列讀出 → 學生確認 → 獎勵寫進「活動與經歷」、懲處另外保存。規則見 services/award_record_service.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   S-06 匯入獎懲（/student/award-records）
#   S-07 獎懲匯入確認（/student/award-records/<int:document_id>/review）
#   S-08 獎懲紀錄（懲處）（/student/discipline-records）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

from hashlib import sha256

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import DocumentExtraction, Portfolio, SchoolAwardRecord, SourceDocument
from app.routes.attendance import review_attendance_pdf, review_pasted_totals
from app.routes.main import get_current_user, role_required
from app.security import validate_upload_filename
from app.services import (ai_quota_service, attendance_import, award_record_service, input_guard, screenshot_reader,
                          storage_service)
from app.services.journey_service import CATEGORY_LABELS, grade_for

award_bp = Blueprint("award", __name__)

DOCUMENT_TYPE = "award_record"
REVIEW_COLUMNS = ("reason", "category", "school_year", "semester", "detail", "key")


def _owned_award_document_or_404(document_id):
    document = db.session.get(SourceDocument, document_id)
    if not document or document.document_type != DOCUMENT_TYPE:
        abort(404)
    if document.owner_id != get_current_user().id:
        abort(403)
    return document


def _read_rows(user, stored_path, safe_name):
    """請 AI 逐列讀出；學校金鑰每人每天有次數限制，AI 沒讀出來就退回次數。"""
    from app.services import ai_gateway
    from app.services.deidentify import known_values_for
    known = known_values_for(user)
    if not ai_gateway.ready("award_classify"):
        return award_record_service.extract_rows(stored_path, safe_name, known)
    try:
        ai_quota_service.consume(user)
    except ai_quota_service.QuotaExceeded:
        return [], [f"今天學校 AI 的 {current_app.config.get('SCHOOL_AI_DAILY_LIMIT', 5)} 次已經用完了，"
                    "明天會恢復；現在可以對照上方的原始檔，自己填寫下面的表格。"]
    rows, warnings = award_record_service.extract_rows(stored_path, safe_name, known)
    if not rows:
        ai_quota_service.refund(user)
    return rows, warnings


def _draft_of(document):
    return (document.extraction.result_json or {}) if document.extraction else {}


# ┌ 匯入獎懲
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/award-records
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_upload.html
# │ 讀寫的資料表：原始文件（SourceDocument）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_upload.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-06 匯入獎懲｜程式
@award_bp.get("/student/award-records")
@role_required("student")
def award_upload_page():
    user = get_current_user()
    documents = SourceDocument.query.filter_by(owner_id=user.id, document_type=DOCUMENT_TYPE).order_by(
        SourceDocument.created_at.desc()).all()
    # 顯示畫面：app/templates/award_upload.html
    return render_template("award_upload.html", user=user, documents=documents)


# ┌ 送出動作：貼上學校獎懲表格（組員版）：本機解析，不送 AI、不扣學校 AI 次數。（屬於「獎懲匯入確認」頁面上的按鈕或表單；函式名 award_paste）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/award-records/paste
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_upload.html
# │ 讀寫的資料表：文件辨識結果（DocumentExtraction）、原始文件（SourceDocument）、使用者帳號（User）
# │ 主要規則在：app/services/attendance_import.py 的 looks_like_school_attendance()、app/services/award_record_service.py 的 build_draft()、app/services/award_record_service.py 的 parse_pasted_table()、app/services/storage_service.py 的 discard()、app/services/storage_service.py 的 save()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_upload.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-07 獎懲匯入確認｜程式（送出動作）
@award_bp.post("/student/award-records/paste")
@role_required("student")
def award_paste():
    """貼上學校獎懲表格（組員版）：本機解析，不送 AI、不扣學校 AI 次數。"""
    user = get_current_user()
    text = request.form.get("pasted_table", "")
    if attendance_import.looks_like_school_attendance(text):
        return review_pasted_totals(user, text, from_award=True)
    try:
        student_no = user.student_profile.student_no if user.student_profile else None
        rows = award_record_service.parse_pasted_table(text, student_no)
    except ValueError as error:
        documents = SourceDocument.query.filter_by(owner_id=user.id, document_type=DOCUMENT_TYPE).order_by(
            SourceDocument.created_at.desc()).all()
        return render_template("award_upload.html", user=user, documents=documents,
                               paste_error=str(error), pasted_table=text), 400
    file_bytes = text.encode("utf-8")
    name = "貼上的獎懲表格.txt"
    location = storage_service.save(file_bytes, owner_id=user.id, folder="learning-profile", filename=name)
    try:
        document = SourceDocument(owner_id=user.id, document_type=DOCUMENT_TYPE, display_name=name,
                                  file_path=location, sha256=sha256(file_bytes).hexdigest(), status="extracted")
        db.session.add(document)
        db.session.flush()
        draft = award_record_service.build_draft(rows)
        # 貼上的是學校原文，不是 AI 讀的：把「AI 讀的字可能有錯」換成對照來源的提醒
        draft["warnings"] = ["請對照你貼上的原文逐列檢查；類別是建議，可以改。" if "AI 讀的字" in w else w
                             for w in draft.get("warnings", [])]
        draft["pasted_text"] = text
        db.session.add(DocumentExtraction(source_document_id=document.id, provider="paste", status="extracted",
                                          result_json=draft))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    except Exception:
        db.session.rollback()
        storage_service.discard(location)
        raise
    # 處理完跳到「獎懲匯入確認」（S-07）
    return redirect(url_for("award.award_review", document_id=document.id))


# ┌ 送出動作：按下「上傳」類按鈕後的處理（屬於「匯入獎懲」頁面上的按鈕或表單；函式名 award_upload）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/award-records
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 每日用量（AiDailyUsage）、文件辨識結果（DocumentExtraction）、原始文件（SourceDocument）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/ai_gateway.py 的 ready()、app/services/ai_quota_service.py 的 consume()、app/services/ai_quota_service.py 的 refund()、app/services/award_record_service.py 的 build_draft()、app/services/award_record_service.py 的 extract_rows()、app/services/deidentify.py 的 known_values_for()……
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-06 匯入獎懲｜程式（送出動作）
@award_bp.post("/student/award-records")
@role_required("student")
def award_upload():
    user = get_current_user()
    uploaded = request.files.get("file")
    # 12-01 走查：原本回一行純文字白頁；改用全站「資料沒有存」頁（有回上一頁），狀態碼與原因不變
    if not uploaded or not uploaded.filename:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="請選擇檔案")
    try:
        safe_name = validate_upload_filename(uploaded.filename, current_app.config["LEARNING_PROFILE_ALLOWED_EXTENSIONS"])
    except ValueError as exc:
        abort(400, description=str(exc))
    file_bytes = uploaded.read()
    if not file_bytes:
        abort(400, description="檔案是空的")
    try:  # 12-01 使用者：內容要和副檔名一致（例如 exe 改名 .pdf 會被擋）
        input_guard.check_file_content(safe_name, file_bytes)
    except ValueError as error:
        abort(400, description=str(error))

    location = storage_service.save(file_bytes, owner_id=user.id, folder="learning-profile", filename=safe_name)
    try:
        rows, warnings = _read_rows(user, storage_service.local_path(location), safe_name)
        document = SourceDocument(owner_id=user.id, document_type=DOCUMENT_TYPE, display_name=safe_name,
                                  file_path=location, sha256=sha256(file_bytes).hexdigest(), status="extracted")
        db.session.add(document)
        db.session.flush()
        db.session.add(DocumentExtraction(
            source_document_id=document.id, provider="gemini" if rows else "manual", status="extracted",
            result_json=award_record_service.build_draft(rows, warnings),
        ))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    except Exception:
        db.session.rollback()
        storage_service.discard(location)
        raise
    # 處理完跳到「獎懲匯入確認」（S-07）
    return redirect(url_for("award.award_review", document_id=document.id))


# ┌ 送出動作：上傳獎懲截圖或 PDF，在本機讀字後進核對頁（屬於「匯入獎懲」頁面；函式名 award_screenshot）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/award-records/screenshot
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_upload.html
# │ 讀寫的資料表：文件辨識結果（DocumentExtraction）、原始文件（SourceDocument）
# │ 主要規則在：app/services/screenshot_reader.py 的 read_awards()、app/services/award_record_service.py 的 build_draft()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_upload.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改讀表格的規則 → 改 app/services/screenshot_reader.py
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-06 匯入獎懲｜程式（送出動作）
@award_bp.post("/student/award-records/screenshot")
@role_required("student")
def award_screenshot():
    """12-17 使用者決定恢復圖片上傳：全程本機辨識，不送外部 AI、不扣學校 AI 次數。"""
    user = get_current_user()
    uploaded = request.files.get("file")
    try:
        if not uploaded or not uploaded.filename:
            raise screenshot_reader.ScreenshotError("請選擇獎懲記錄的截圖或 PDF。")
        file_bytes = uploaded.read(screenshot_reader.MAX_BYTES + 1)
        images = screenshot_reader.load_images(uploaded.filename, file_bytes)
        page_words = None
        if uploaded.filename.lower().endswith(".pdf"):
            text = _attendance_pdf_text(file_bytes)
            if text:   # 12-28：學校兩種 PDF 長得像，傳到這裡的缺曠 PDF 直接帶去缺曠核對，不用重傳
                return review_attendance_pdf(user, text, from_award=True)
            page_words = screenshot_reader.pdf_page_words(file_bytes)
        student_no = user.student_profile.student_no if user.student_profile else None
        rows, notes = screenshot_reader.read_awards(images, student_no, page_words)
        safe_name = _safe_screenshot_name(uploaded.filename)
    except ValueError as error:
        documents = SourceDocument.query.filter_by(owner_id=user.id, document_type=DOCUMENT_TYPE).order_by(
            SourceDocument.created_at.desc()).all()
        return render_template("award_upload.html", user=user, documents=documents, screenshot_error=str(error)), 400
    draft = award_record_service.build_draft(rows, notes)
    draft["warnings"] = [w.replace("AI 讀的字", "電腦讀的字") for w in draft["warnings"]]
    location = storage_service.save(file_bytes, owner_id=user.id, folder="learning-profile", filename=safe_name)
    try:
        document = SourceDocument(owner_id=user.id, document_type=DOCUMENT_TYPE, display_name=safe_name,
                                  file_path=location, sha256=sha256(file_bytes).hexdigest(), status="extracted")
        db.session.add(document)
        db.session.flush()
        db.session.add(DocumentExtraction(source_document_id=document.id, provider="rapidocr", status="extracted",
                                          result_json=draft))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    except Exception:
        db.session.rollback()
        storage_service.discard(location)
        raise
    # 處理完跳到「獎懲匯入確認」（S-07）
    return redirect(url_for("award.award_review", document_id=document.id))


def _attendance_pdf_text(content):
    """是學校的缺曠 PDF 就回傳文字，不是回傳 None。"""
    try:
        text = attendance_import.pdf_text(content)
    except ValueError:
        return None
    return text if attendance_import.looks_like_school_attendance(text) else None


def _safe_screenshot_name(filename):
    try:
        return validate_upload_filename(filename, screenshot_reader.EXTENSIONS)
    except ValueError:   # 原訊息是英文，換成學生看得懂的話
        raise screenshot_reader.ScreenshotError("檔名有不能用的符號，請改個檔名再上傳。") from None


def _saved_records(user):
    return SchoolAwardRecord.query.filter_by(student_id=user.id).all()


def _from_image(document):
    return bool(document.extraction and document.extraction.provider in ("rapidocr", "gemini"))


def _render_review(user, document, rows, warnings, punishments, error=None, status=200):
    punishments = award_record_service.mark_known({"punishments": punishments}, _saved_records(user), _from_image(document))[1]
    if not rows:
        rows = [{"reason": "", "category": "", "school_year": "", "semester": "", "detail": "", "key": "", "include": True}
                for _ in range(award_record_service.BLANK_ROWS)]
    return render_template(
        "award_review.html", user=user, document=document, rows=rows, warnings=warnings, error=error,
        punishments=punishments, categories=award_record_service.AWARD_CATEGORIES, category_labels=CATEGORY_LABELS,
    ), status


# ┌ 獎懲匯入確認
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/award-records/<int:document_id>/review
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_review.html
# │ 讀寫的資料表：原始文件（SourceDocument）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_review.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-07 獎懲匯入確認｜程式
@award_bp.get("/student/award-records/<int:document_id>/review")
@role_required("student")
def award_review(document_id):
    document = _owned_award_document_or_404(document_id)
    draft = _draft_of(document)
    rows, _ = award_record_service.mark_known(draft, _saved_records(document.owner), _from_image(document))
    warnings = list(draft.get("warnings") or [])
    known = sum(1 for row in rows if row.get("known"))
    if known and document.status != "confirmed":
        warnings.insert(0, f"有 {known} 筆之前匯入過，已先取消勾選，不會重複計算。")
    return _render_review(get_current_user(), document, rows, warnings, draft.get("punishments") or [])


def _exists(user, key):
    return db.session.query(SchoolAwardRecord.id).filter_by(student_id=user.id, record_key=key).first() is not None


# ┌ 送出動作：按下「確認」類按鈕後的處理（屬於「獎懲匯入確認」頁面上的按鈕或表單；函式名 award_confirm）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/award-records/<int:document_id>/confirm
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_review.html
# │ 讀寫的資料表：學習歷程成果（Portfolio）、學校獎懲紀錄（SchoolAwardRecord）、原始文件（SourceDocument）
# │ 主要規則在：app/services/award_record_service.py 的 record_key()、app/services/journey_service.py 的 grade_for()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_review.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-07 獎懲匯入確認｜程式（送出動作）
@award_bp.post("/student/award-records/<int:document_id>/confirm")
@role_required("student")
def award_confirm(document_id):
    user = get_current_user()
    document = _owned_award_document_or_404(document_id)
    draft = _draft_of(document)
    punishments = draft.get("punishments") or []
    form = request.form

    # 表單欄位逐列對齊；缺的欄位補空字串
    count = len(form.getlist("reason"))
    columns = {}
    for name in REVIEW_COLUMNS:
        values = form.getlist(name)
        columns[name] = values + [""] * (count - len(values))
    rows = [{name: columns[name][index] for name in REVIEW_COLUMNS} for index in range(count)]
    included = {int(value) for value in form.getlist("include") if value.isdecimal()}
    for index, row in enumerate(rows):
        row["include"] = index in included

    chosen = [(index, row) for index, row in enumerate(rows) if row["include"] and row["reason"].strip()]
    if not chosen and not punishments:
        return _render_review(user, document, rows, [], punishments,
                              error="請至少勾選一列要匯入的紀錄。", status=400)
    # 12-02 使用者「這個怎麼可以打中文」：學年度、學期打中文或英文原本被默默清空，改成擋下並說明
    for index, row in chosen:
        year_text, semester_text = row["school_year"].strip(), row["semester"].strip()
        if year_text and not year_text.isdecimal():
            return _render_review(user, document, rows, [], punishments, status=400,
                                  error=f"第 {index + 1} 列學年度只能填數字（例如 114），現在是「{year_text[:10]}」。")
        if semester_text and not semester_text.isdecimal():  # 數字但不是 1、2 的照舊不存學期（12-01 防呆測試）
            return _render_review(user, document, rows, [], punishments, status=400,
                                  error=f"第 {index + 1} 列學期只能填 1 或 2，現在是「{semester_text[:10]}」。")
    # 12-01 使用者：分不出類別的列不要擋下，先放「獎狀」，之後在「活動與經歷」可以改
    guessed = 0
    for index, row in chosen:
        if row["category"] not in award_record_service.AWARD_CATEGORIES:
            row["category"] = "award"
            guessed += 1

    revoked_updated = 0
    facts = {row["key"]: row for row in draft.get("rows") or []}
    saved, from_image = _saved_records(user), _from_image(document)   # 只和「之前」存的比，同一張圖裡的列不互相比
    # 懲處不讓學生勾選，確認時一律保存（不進活動與經歷），同一列只存一次
    for item in punishments:
        known, _ = award_record_service.find_known(saved, item, "punishment", from_image)
        if known is None and _exists(user, item["key"]):
            continue   # 同一張圖裡一模一樣的列只存一次
        if known:
            # 12-17：存過之後才銷過的，再匯入時把銷過欄補上；這次沒寫銷過就保留原本的（可能是舊截圖）
            if item.get("revoked") and item["revoked"] != known.revoked:
                known.revoked = item["revoked"]
                revoked_updated += 1
            continue
        db.session.add(SchoolAwardRecord(
            student_id=user.id, source_document_id=document.id, record_key=item["key"],
            record_type="punishment", date=item.get("date") or None, name=item.get("name") or None,
            count=item.get("count"), reason=item["reason"], revoked=item.get("revoked") or "",
            school_year=item.get("school_year"), semester=item.get("semester"),
        ))

    profile = user.student_profile
    admission_year = profile.admission_year if profile else None
    added = 0
    for _, row in chosen:
        title = row["reason"].strip()[:150]
        key = row["key"].strip()
        if not key or len(key) > 64:  # 12-01 防呆：指紋欄最多 64 字，被改過的超長值改用事由重算，不讓資料庫報錯
            key = record_key_for_manual(title, row)
        # 刻意不排除已刪除的：學生刪掉的匯入紀錄，再匯入一次也不要冒回來（靠 record_key 判斷）
        if _exists(user, key):
            continue
        if key in facts and award_record_service.find_known(saved, facts[key], "reward", from_image)[1] == "same":
            continue   # 只差標點、空白，算同一筆；「很像」的由學生在核對頁自己決定
        year = int(row["school_year"]) if row["school_year"].strip().isdecimal() else None
        if year is not None and not (1 <= year <= 5 or 90 <= year <= 200):
            year = None  # 12-01 防呆：只認年級 1～5 或民國學年度；超大數字以前會讓資料庫溢位當掉
        # 知道入學年度就換成年級（專一～專五），「我的五年」才放得進對的資料夾
        year = grade_for(year, admission_year) or year
        portfolio = Portfolio(
            student_id=user.id, title=title, category=row["category"], description=row["detail"].strip() or None,
            school_year=year,
            semester=int(row["semester"]) if row["semester"].strip() in ("1", "2") else None,
            source="award_record", source_document_id=document.id,
            status="confirmed",  # 學生在上一頁已逐列勾選確認
        )
        db.session.add(portfolio)
        db.session.flush()
        db.session.add(SchoolAwardRecord(
            student_id=user.id, source_document_id=document.id, portfolio_id=portfolio.id, record_key=key,
            record_type="reward", reason=title,
            # 12-17：留下日期、名稱、數量，下次用截圖匯入才比得出是不是同一筆
            date=(facts.get(key) or {}).get("date") or None, name=(facts.get(key) or {}).get("name") or None,
            count=(facts.get(key) or {}).get("count"),
        ))
        added += 1
    document.status = "confirmed"
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    if added:
        message = f"已新增 {added} 筆經歷。照片或獎狀圖檔可以之後再補：按卡片下方「＋ 補照片」（電腦也可以把檔案直接拖到卡片上），找不到也可以不補。"
        if guessed:
            message += f"其中 {guessed} 筆分不出類別，先放在「獎狀」，可以再改。"
        if len(chosen) > added:
            message += f"另有 {len(chosen) - added} 筆之前匯入過，沒有重複新增。"
    else:
        message = f"勾選的 {len(chosen)} 筆之前都匯入過了，沒有重複新增。" if chosen else "懲處紀錄已保存。"
    if revoked_updated:
        message += f"另外更新了 {revoked_updated} 筆懲處的銷過狀態。"
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(message)
    # 處理完跳到「活動與經歷」（S-36）
    return redirect(url_for("student.portfolio_list", imported=added))


def record_key_for_manual(title, row):
    """學生手動新增的列沒有來源指紋，用事由與填寫內容當作指紋。"""
    return award_record_service.record_key("manual", title, row["school_year"], row["semester"], row["detail"])


# ┌ 獎懲紀錄（懲處）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/discipline-records
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/award_discipline.html
# │ 讀寫的資料表：學校獎懲紀錄（SchoolAwardRecord）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/award_discipline.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-08 獎懲紀錄（懲處）｜程式
@award_bp.get("/student/discipline-records")
@role_required("student")
def discipline_records():
    user = get_current_user()
    records = SchoolAwardRecord.query.filter_by(student_id=user.id, record_type="punishment").order_by(
        SchoolAwardRecord.school_year.desc(), SchoolAwardRecord.id.desc()).all()
    # 顯示畫面：app/templates/award_discipline.html
    return render_template("award_discipline.html", user=user, records=records)
