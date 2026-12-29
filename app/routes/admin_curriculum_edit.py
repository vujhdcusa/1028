# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-09 修業科目表：自己上傳 PDF、手動新增修改刪除科目與學分
# 掛在 admin_bp 上，網址在 /admin 底下。
from flask import abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import CurriculumVersion
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import curriculum_agent_service as curriculum
from app.services import curriculum_parser as parser
from app.services import input_guard
from app.services import page_notice

MAX_PDF = 10 * 1024 * 1024
MAX_COURSES = 300
CATEGORIES = parser.REQUIRED_CATEGORIES + parser.ELECTIVE_CATEGORIES


# ┌ 送出動作：上傳修業科目表 PDF（屬於「修業科目表」頁）
# │ 網址：POST /admin/curriculum/upload；誰能用：系統管理員
# │ 主要規則在：app/services/curriculum_agent_service.py 的 import_pdf()
# 功能 A-09 修業科目表｜程式（送出動作）
@admin_bp.post("/admin/curriculum/upload")
@role_required("admin")
def curriculum_upload():
    uploaded, year = request.files.get("file"), request.form.get("year", type=int)
    try:
        if year is None or not 109 <= year <= 199:
            raise ValueError("入學年度要填民國學年度，例如 115。")
        if uploaded is None or not uploaded.filename:
            raise ValueError("請選一個 PDF 檔。")
        if not uploaded.filename.lower().endswith(".pdf"):
            raise ValueError("只接受 PDF，請換一個檔案。")
        content = uploaded.read(MAX_PDF + 1)
        if not content:
            raise ValueError("這個檔案是空的，請重新下載一次。")
        if len(content) > MAX_PDF:
            raise ValueError("檔案超過 10 MB，請確認是科目表的 PDF。")
        input_guard.check_file_content(uploaded.filename, content)
        version = curriculum.import_pdf(year, uploaded.filename, content, get_current_user())
    except (ValueError, curriculum.CurriculumError) as exc:
        db.session.rollback()
        page_notice.put("admin_curriculum", error=str(exc))  # 12-28 A-18：提示不放網址
        return redirect(url_for("admin.curriculum_home"))
    db.session.commit()
    done = "已讀完並通過檢查，請核對後確認" if version.status == "candidate" else "已讀完，但檢查沒通過，請看下面的原因"
    page_notice.put("admin_curriculum", message=f"{year} 學年度：{done}。")
    return redirect(url_for("admin.curriculum_home"))


def _whole(value, label, low, high):
    try:
        number = int(str(value).strip())
    except ValueError:
        raise ValueError(f"{label}要填數字") from None
    if not low <= number <= high:
        raise ValueError(f"{label}要在 {low}～{high}")
    return number


def _form_courses(base):
    """畫面上的每一列 → 科目；勾了刪除的不收，整列空白的略過。"""
    form = request.form
    columns = [form.getlist(name) for name in ("origin", "category", "name", "credits", "hours", "note")]
    if len({len(column) for column in columns}) != 1 or len(columns[0]) > MAX_COURSES:
        raise ValueError("表格內容不完整，請重新打開再改")
    removed, english = set(form.getlist("remove")), {str(course.id): course.english_name or "" for course in base.courses}
    courses = []
    for origin, category, name, credit, hours, note in zip(*columns):
        name = " ".join(name.split())
        blank = not (category or name or credit.strip() or hours.strip() or note.strip())
        if origin and origin in removed or not origin and blank:
            continue
        if not name or len(name) > 100:
            raise ValueError("有一列填了資料但沒有科目名稱（最多 100 個字）；不要的科目請勾「刪除」")
        if category not in CATEGORIES:
            raise ValueError(f"「{name}」要選類別")
        courses.append({"category": category, "name": name, "english": english.get(origin, ""),
                        "credits": _whole(credit, f"「{name}」的學分", 0, 30), "hours": _whole(hours or 0, f"「{name}」的時數", 0, 60),
                        "note": note.strip()[:100]})
    return courses


# ┌ 手動修改修業科目表
# │ 這是什麼：新增、修改、刪除科目和學分；存成新的待確認版本，原本那一版不動
# │ 網址：GET、POST /admin/curriculum/<version_id>/edit；誰能用：系統管理員
# │ 畫面檔：app/templates/admin_curriculum_edit.html
# │ 主要規則在：app/services/curriculum_agent_service.py 的 save_edited()
# 功能 A-09 修業科目表｜程式（手動修改）
@admin_bp.route("/admin/curriculum/<int:version_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def curriculum_edit(version_id):
    base = db.session.get(CurriculumVersion, version_id)
    if base is None:
        abort(404)
    rows = [{"origin": course.id, "category": course.category, "name": course.name, "credits": course.credits,
             "hours": course.hours, "note": course.note or ""} for course in base.courses]
    values = {"year": base.admission_year, "total": base.total_credits, "required": base.required_credits,
              "elective": base.elective_credits}
    error, removed = None, set()
    if request.method == "POST":
        try:
            year = _whole(request.form.get("year", ""), "入學年度", 109, 199)
            totals = {key: _whole(request.form.get(key, ""), label, 0, 400) for key, label in (
                ("total", "總畢業學分"), ("required", "必修學分"), ("elective", "選修學分"))}
            version = curriculum.save_edited(base, year, totals, _form_courses(base), get_current_user())
            db.session.commit()
            done = "檢查通過，請核對後確認" if version.status == "candidate" else "檢查沒通過，請看原因再改"
            page_notice.put("admin_curriculum", message=f"已存成 {year} 學年度的新版本，{done}。")
            return redirect(url_for("admin.curriculum_home", _anchor="curriculum-pending"))
        except (ValueError, curriculum.CurriculumError) as exc:
            db.session.rollback()
            error, removed = str(exc).rstrip("。"), set(request.form.getlist("remove"))
            values = {key: request.form.get(key, "") for key in values}      # 填錯時保留剛才打的內容
            names = ("origin", "category", "name", "credits", "hours", "note")
            rows = [dict(zip(names, row)) for row in zip(*(request.form.getlist(name) for name in names))][:MAX_COURSES]
    # 顯示畫面：app/templates/admin_curriculum_edit.html
    return render_template("admin_curriculum_edit.html", user=get_current_user(), version=base, rows=rows, values=values,
                           categories=CATEGORIES, required_categories=parser.REQUIRED_CATEGORIES, removed=removed,
                           error=error), 400 if error else 200
