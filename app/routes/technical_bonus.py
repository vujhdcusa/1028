"""證照競賽加分頁（12-02 使用者要求）：116 技優甄審優待加分標準表、備註 1～9、對照我的資料。
網址固定 /student/technical-bonus（二技相關頁面會直接連這裡）。學生、導師、科辦都能看（簡章是公開資料）；
「對照我的資料」只有學生本人看得到。資料與比對見 app/services/technical_bonus.py。"""
from flask import Blueprint, render_template

from app.routes.main import get_current_user, role_required
from app.services import technical_bonus

technical_bonus_bp = Blueprint("technical_bonus", __name__)


@technical_bonus_bp.get(technical_bonus.PAGE_URL)
@role_required("student", "teacher", "staff", "admin")
def page():
    user = get_current_user()
    data = technical_bonus.load()
    return render_template(
        "student_technical_bonus.html",
        user=user,
        data=data,
        groups=technical_bonus.row_groups(),
        mine=technical_bonus.matches(user) if user.role == "student" else None,
        source_label=technical_bonus.source_label(),
        table_url=technical_bonus.pdf_link(data["source"]["table_pdf_pages"][0]),
        relevance_url=technical_bonus.pdf_link(data["relevance_table"]["pdf_pages"][0]),
        review_note=technical_bonus.REVIEW_NOTE,
    )
