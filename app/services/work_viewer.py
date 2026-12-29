"""導師、科主任在學生頁上直接看作品內容（2026-12-28 使用者：「要能直接呈現內容在前端」，不要點好幾層、不要下載）。

四種作品：完整備審（A4）、實習履歷、學生自己上傳的 Word／PDF、學生填的學校指定表件。
Word 一律先轉成和用 Word 打開一樣的頁面圖（文字、照片、表格都在）；轉檔中或這台電腦不能轉，就先顯示網頁版。
誰看得到（規則和原本各頁相同，沒有放寬）：班導只限自己班、實習履歷專四才開放；科主任與副主任；科助一律看不到。
"""
import base64
import hashlib
import io
import threading
import zipfile

from flask import current_app

from app.extensions import db
from app.models import AdmissionProgram, LearningProfileOutput
from app.services import internship_uploads as base, package_uploads
from app.services.pdf_lock import one_at_a_time

MAX_PAGES = 20


# ---------- 有哪些作品 ----------

def _programs(student):
    """志願序裡的校系，照志願順序；收藏的不列（和導師端原本的規則一樣）。"""
    from app.services import target_preferences
    return [row.program for row, _ in target_preferences.display_rows(student) if not row.is_favorite]


def _name(program):
    return f"{program.school_name} {program.department_name}"


# 功能 T-31、F-36｜共用程式
def groups(student, teacher=True):
    """[{key, label, note, items: [{kind, label, sub, ...網址參數}]}]；沒有內容的種類也列出來，寫明原因。"""
    from app.services import autobiography_service, internship_resume_draft as drafts, school_form_view, student_rules
    programs = _programs(student)
    portfolio, forms, uploads = [], [], []
    for program in programs:
        draft = autobiography_service.latest_draft(student, program)
        portfolio.append({"kind": "portfolio", "program": program.id, "label": _name(program),
                          "sub": f"自傳第 {autobiography_service.version_of(draft)} 版" if draft else "還沒寫自傳", "ready": bool(draft)})
        for row in package_uploads.list_for(student, program):
            uploads.append({"kind": "upload", "upload": row.id, "label": row.content_json["name"],
                            "sub": f"備審・{_name(program)}", "ready": True, "at": row.created_at})
        for form in school_form_view.rows(student, program):
            if form["saved_at"]:
                forms.append({"kind": "form", "program": program.id, "number": form["number"], "label": form["label"],
                              "sub": _name(program), "ready": True, "at": form["saved_at"],
                              "missing": form["missing"]})
    portfolio.sort(key=lambda item: not item["ready"])      # 寫好的排前面，一打開就有內容
    share_note = student_rules.internship_share_note(student) if teacher else None
    resume, resume_note = [], "學生還沒有存過實習履歷。"
    if not share_note:
        row = drafts.latest_row(student, for_teacher=True)
        if row and not (row.content_json or {}).get("choices"):
            resume_note = "學生把實習履歷清空了，還沒有重新填。"
        elif row:
            resume.append({"kind": "resume", "label": "學校格式的實習履歷", "sub": "", "ready": True, "at": row.created_at})
        elif drafts.latest_row(student):       # 有存，但都是專五以後的版本（12-01 使用者決定：專五改的不送老師）
            resume_note = "學生專五以後自己改的實習履歷不開放給老師看；專四時沒有存過，所以這裡沒有內容。"
        for item in base.list_for(student, for_teacher=True):
            uploads.append({"kind": "upload", "upload": item.id, "label": item.content_json["name"], "sub": "實習履歷",
                            "ready": True, "at": item.created_at})
    return [
        {"key": "portfolio", "label": "完整備審", "items": portfolio, "note": "學生還沒有把校系排進志願序，所以沒有備審。"},
        {"key": "resume", "label": "實習履歷", "items": resume,
         "note": f"{share_note}。" if share_note else resume_note},
        {"key": "form", "label": "學校指定表件", "items": forms, "note": "學生還沒有填學校指定的表。"},
        {"key": "upload", "label": "學生上傳的檔案", "items": uploads, "note": "學生還沒有上傳自己改好的檔案。"},
    ]


# ---------- 檔案變成頁面 ----------

@one_at_a_time
def _images(pdf_bytes):
    """PDF 每一頁變成一張圖，直接放進網頁裡（不用另外開圖片網址，權限只要檢查一次）。回傳 (圖片, 總頁數)；讀不了是 ([], 0)。"""
    import pypdfium2 as pdfium
    pages = []
    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
        try:
            pdf.init_forms()        # 可填寫的 PDF：沒有這行，學生填在格子裡的字不會畫出來
            total = len(pdf)
            for index in range(min(total, MAX_PAGES)):
                buffer = io.BytesIO()
                pdf[index].render(scale=base.PREVIEW_SCALE, may_draw_forms=True).to_pil().convert("RGB").save(
                    buffer, "WEBP", quality=82)
                pages.append("data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode())
        finally:
            pdf.close()
    except Exception:           # 壞檔、加密檔：畫面改顯示說明，不要整頁出錯
        current_app.logger.warning("PDF 變成頁面圖失敗", exc_info=True)
        return [], 0
    return pages, total


def _pages(pdf_bytes):
    """給畫面用的結果；讀不了就是「不能直接看」。"""
    pages, total = _images(pdf_bytes)
    return {"state": "pages", "pages": pages, "total": total} if pages else {"state": "html", "html": None}


def _digest(content):
    """Word 每次產生的時間戳記不同，只比裡面的內容，內容沒變就不用重轉。"""
    digest = hashlib.sha256()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in sorted(archive.namelist()):
                if not name.startswith("docProps/"):
                    digest.update(name.encode())
                    digest.update(archive.read(name))
    except zipfile.BadZipFile:
        digest.update(content)
    return digest.hexdigest()[:20]


def _convert_later(source, target):
    """在背景把 Word 轉成 PDF；和學生上傳的預覽共用同一個排隊，不會同時開好幾個 Word。"""
    if not current_app.config.get("UPLOAD_PDF_PREVIEW", not current_app.config.get("TESTING")):
        return False
    key = str(target)
    if key in base._failed:
        return False
    if key in base._converting:
        return True
    base._converting.add(key)

    def work():
        try:
            with base._convert_slot:
                if not base.convert_to_pdf(source, target):
                    base._failed.add(key)
        except Exception:       # 轉不了就一直用網頁版
            base._failed.add(key)
        finally:
            base._converting.discard(key)
    threading.Thread(target=work, daemon=True).start()
    return True


def _word(folder, slot, content, extension):
    """系統產生的 Word（履歷、學校表件）→ 頁面。同一份作品只留最新一次轉好的檔。"""
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{slot}-{_digest(content)}"
    source, target = folder / f"{name}.{extension}", folder / f"{name}.pdf"
    if target.exists():
        return _pages(target.read_bytes())
    if not source.exists():
        for old in folder.glob(f"{slot}-*"):        # 只清這個功能自己產生的舊預覽
            if str(old.with_suffix(".pdf")) not in base._converting:
                old.unlink(missing_ok=True)
        source.write_bytes(content)
    converting = _convert_later(source, target)
    html = base.docx_preview_html(source, image_alt="文件裡的圖片") if extension == "docx" else None
    return {"state": "converting" if converting else "html", "html": html}


# 功能 T-31、F-36｜共用程式
def upload(row):
    """學生上傳的檔案。"""
    if package_uploads.is_upload(row):
        package_uploads.preview(row)        # 還沒轉的話，在背景開始轉
    elif base.preview_state(row) == "html":
        base.start_pdf_preview(row)
    state, source = base.preview_state(row), base._pdf_source(row)
    if state == "pdf" and source:
        return _pages(source.read_bytes())
    return {"state": "converting" if state == "converting" else "html", "html": base.preview_html(row)}


# 功能 T-31、F-36｜共用程式
def resume(student):
    """實習履歷：學生最後存的那一份，照學校格式產生 Word 再變成頁面。沒有存過回傳 None。"""
    from app.services import internship_resume, internship_resume_draft as drafts
    from app.services.journey_service import build_journey
    if not drafts.latest_row(student, for_teacher=True):
        return None
    choices = drafts.saved_choices(student, for_teacher=True)
    if not choices:
        return None
    options = internship_resume.build_options(student, build_journey(student))
    # 存檔只記編號和放在哪一欄、哪一段；內容用現在的資料接回來（已刪掉的就不列）
    known = {kind: {str(item["id"]): item for item in options[kind]} for kind in ("credentials", "experiences")}
    choices = {**choices, **{kind: [{**known[kind][str(row["id"])], **row} for row in choices.get(kind) or []
                                    if str(row["id"]) in known[kind]] for kind in known}}
    content = drafts.build_docx(student, options, choices, drafts.load(student, for_teacher=True)).getvalue()
    return _word(base._folder(student.id, "work_preview"), "resume", content, "docx")


# 功能 T-31、F-36｜共用程式
def school_form(student, program, number):
    """學生填好的學校指定表件。回傳 (頁面, 看不到的原因)。"""
    from app.services import school_form_view
    result, reason = school_form_view.download(student, program, number)
    if not result:
        return None, reason
    if result["extension"] == "pdf":
        return _pages(result["content"]), None
    return _word(base._folder(student.id, "work_preview"), f"form-{program.id}-{number}", result["content"], result["extension"]), None


# 功能 A-06、S-60｜共用程式
def blank(item, year):
    """學校的空白表（Word 或 PDF）直接變成頁面，不用下載（12-28 使用者）。回傳 (頁面, 看不到的原因)。"""
    from pathlib import Path

    from app.services import package_zip, school_form_store
    extension, content = package_zip._school_form(item, package_zip.fetch_url, year)
    if extension is None:
        return None, content
    if school_form_store.load(year, item["url"], item.get("form_pages")) is None:
        school_form_store.save(year, item["url"], item.get("form_pages"), content)      # 之後不用再連學校網站
    if extension == "pdf":
        return _pages(content), None
    if extension not in ("doc", "docx"):
        return None, "這張表不是 Word 或 PDF，不能在網頁上直接看，請按「下載原檔」。"
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / "school_forms" / "preview"
    slot = "blank-" + hashlib.sha256(f"{year}|{item['url']}".encode()).hexdigest()[:16]
    return _word(folder, slot, content, extension), None


def upload_row(student, upload_id, teacher):
    """這位學生的上傳檔；不是他的、移出志願序的、不給導師看的，一律當作找不到。"""
    from app.services import student_rules
    row = db.session.get(LearningProfileOutput, upload_id or 0)
    if not row or row.student_id != student.id:
        return None
    if package_uploads.is_upload(row):
        return row if package_uploads.in_preferences(student.id, package_uploads.program_id_of(row)) else None
    if row.output_type != base.OUTPUT_TYPE or (row.content_json or {}).get("_private"):
        return None
    return None if teacher and student_rules.internship_share_note(student) else row


def program_of(student, program_id):
    program = db.session.get(AdmissionProgram, program_id or 0)
    return program if program and package_uploads.in_preferences(student.id, program.id) else None
