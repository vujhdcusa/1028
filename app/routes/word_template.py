# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-06 二技升學校系（/admin/programs/<校系>/word-templates：學校 Word 表的範本）
# 掛在 admin_bp 上，網址在 /admin 底下。學生填寫的那一頁在 app/routes/student.py 的 _fill_form_word()。
from io import BytesIO

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from app.extensions import db
from app.models import AdmissionProgram
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import audit_service, input_guard, word_template
from app.services.admission_required_forms import required_forms


def _item(program_id, number=None):
    program = db.session.get(AdmissionProgram, program_id) or abort(404)
    items = (required_forms(program) or {"items": []})["items"]
    if number is None:
        return program, items
    if not 1 <= number <= len(items):
        abort(404)
    return program, items[number - 1]


# ┌ Word 範本
# │ 這是什麼：這個校系的每一張指定表件，可以上傳學校的 Word 做成範本；核准後學生就能在網頁上填
# │ 網址：GET /admin/programs/<int:program_id>/word-templates；誰能用：系統管理員
# │ 畫面檔：app/templates/admin_word_templates.html
# │ 主要規則在：app/services/word_template.py
# 功能 A-06 二技升學校系｜程式
@admin_bp.get("/admin/programs/<int:program_id>/word-templates")
@role_required("admin")
def word_templates(program_id):
    program, items = _item(program_id)
    from app.services.school_form_answers import has_own_page
    rows = [{"number": number, "item": item, "own_page": has_own_page(program, item), **word_template.history(program, item)}
            for number, item in enumerate(items, start=1) if item.get("filled_by", "student") == "student"]
    # 12-28：以前有待核准的表件也寫「沒有要填的表」，是錯的；改成列出等著核准的那幾張
    pending = [row for row in program.required_form_rows
               if row.status == "pending" and row.filled_by == "student" and row.kind not in ("admin", "document")]
    # 顯示畫面：app/templates/admin_word_templates.html
    return render_template("admin_word_templates.html", user=get_current_user(), program=program, rows=rows, pending=pending)


# ┌ 送出動作：上傳學校的 Word，或用學校網站上的原檔做範本（屬於「Word 範本」頁）
# │ 網址：POST /admin/programs/<int:program_id>/word-templates/<int:number>；誰能用：系統管理員
# │ 主要規則在：app/services/word_template.py 的 add()；新的一版要核准才會給學生用
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/<int:program_id>/word-templates/<int:number>")
@role_required("admin")
def word_template_add(program_id, number):
    program, item = _item(program_id, number)
    try:
        if request.form.get("source") == "school":
            name, content = f"{item['label']}.docx", _school_file(program, item)
        else:
            uploaded = request.files.get("file")
            if uploaded is None or not uploaded.filename:
                raise ValueError("請選一個 Word 檔。")
            name = uploaded.filename
            if name.lower().endswith(".doc"):
                raise ValueError("這是舊版的 .doc，請用 Word 打開後「另存新檔」成 .docx 再上傳。")
            if not name.lower().endswith(".docx"):
                raise ValueError("只接受 Word 檔（.docx），請換一個檔案。")
            content = uploaded.read(word_template.MAX_FILE + 1)
            if len(content) > word_template.MAX_FILE:
                raise ValueError("檔案超過 5 MB，請確認是學校的空白表。")
            input_guard.check_file_content(name, content)
        version = word_template.add(program, item, name, content, get_current_user())
    except ValueError as reason:
        flash(f"沒有存：{reason}", "error")
        return redirect(url_for("admin.word_templates", program_id=program.id))
    audit_service.record(get_current_user(), "word_template.add", "admission_program", program.id,
                         detail={"form": item["label"], "version": version["number"], "fields": len(version["fields"])})
    db.session.commit()
    return redirect(url_for("admin.word_template_review", program_id=program.id, number=number, version=version["number"]))


def _school_file(program, item):
    from app.services import package_zip
    extension, content = package_zip._school_form(item, package_zip.fetch_url, program.admission_year)
    if extension is None:
        raise ValueError(f"{content}。")
    if extension != "docx":
        raise ValueError(f"學校給的是 {extension.upper()} 檔，不是 Word（.docx），不能做成範本。")
    return content


def _version(program_id, number, version):
    program, item = _item(program_id, number)
    found = word_template.load(program, item, version) or abort(404)
    return program, item, *found


# ┌ 核對範本
# │ 這是什麼：看系統把標記放在哪裡；對了就核准，放錯就下載改好再上傳
# │ 網址：GET /admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>；誰能用：系統管理員
# │ 畫面檔：app/templates/admin_word_template_review.html
# 功能 A-06 二技升學校系｜程式
@admin_bp.get("/admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>")
@role_required("admin")
def word_template_review(program_id, number, version):
    program, item, content, data = _version(program_id, number, version)
    from app.services.school_form_answers import has_own_page
    # 顯示畫面：app/templates/admin_word_template_review.html
    return render_template("admin_word_template_review.html", user=get_current_user(), program=program, item=item, number=number,
                           version=data, blocks=word_template.view(content, data["fields"]), own_page=has_own_page(program, item),
                           in_use=word_template.history(program, item)["approved"] == version)


# ┌ 下載範本：有標記的 Word（拿去改標記），或每一格都填上假資料的 Word（看版面會不會跑掉）
# │ 網址：GET /admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>/<marked｜sample>.docx；誰能用：系統管理員
# 功能 A-06 二技升學校系｜程式
@admin_bp.get("/admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>/<any(marked, sample):which>.docx")
@role_required("admin")
def word_template_file(program_id, number, version, which):
    from app.services.package_zip import _safe
    program, item, content, data = _version(program_id, number, version)
    if which == "sample":
        content = word_template.render(content, data["fields"], {
            name: "1" if field["kind"] == "check" else "測試填寫"[:field["max"] or 4]
            for name, field in data["fields"].items() if field["kind"] != "photo"})
    return send_file(BytesIO(content), as_attachment=True, mimetype=word_template.DOCX,
                     download_name=f"{_safe(program.school_name)}_{_safe(item['label'])}_{'試填' if which == 'sample' else '有標記'}.docx")


# ┌ 送出動作：核准這一版、停用範本（屬於「核對範本」頁）
# │ 網址：POST /admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>/<approve｜stop>；誰能用：系統管理員
# │ 停用不會刪檔案，學生之前填的內容也留著
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/<int:program_id>/word-templates/<int:number>/<int:version>/<any(approve, stop):action>")
@role_required("admin")
def word_template_decide(program_id, number, version, action):
    program, item, _content, _data = _version(program_id, number, version)
    word_template.approve(program, item, version if action == "approve" else None)
    audit_service.record(get_current_user(), f"word_template.{action}", "admission_program", program.id,
                         detail={"form": item["label"], "version": version})
    db.session.commit()
    flash(f"第 {version} 版已核准，學生現在可以在網頁上填「{item['label']}」。" if action == "approve"
          else f"「{item['label']}」已停用範本，學生改回原本的填法。")
    return redirect(url_for("admin.word_templates", program_id=program.id))
