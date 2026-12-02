"""證照競賽加分頁（12-02 使用者要求）：116 技優甄審優待加分標準表、備註 1～9、對照我的資料。
網址固定 /student/technical-bonus（二技相關頁面會直接連這裡）。學生、導師、科辦都能看（簡章是公開資料）；
「對照我的資料」只有學生本人看得到。資料與比對見 app/services/technical_bonus.py。"""
from flask import Blueprint, render_template

from app.routes.main import get_current_user, role_required
from app.services import tcte_2y, technical_bonus, technical_bonus_calc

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
        # 12-02：對照我的資料改成照志願序每一所算出確定的 %（technical_bonus_calc，照簡章固定規則，不用 AI）
        plans=technical_bonus_calc.plans_for(user) if user.role == "student" else None,
        has_records=bool(technical_bonus.matches(user)) if user.role == "student" else False,
        source_label=technical_bonus.source_label(),
        table_url=technical_bonus.pdf_link(data["source"]["table_pdf_pages"][0]),
        relevance_url=technical_bonus.pdf_link(data["relevance_table"]["pdf_pages"][0]),
        conflicts=technical_bonus.discrepancy_by_row(),
        guide_anchor=technical_bonus.DISCREPANCY_ANCHOR,
        review_note=technical_bonus.REVIEW_NOTE,
    )


@technical_bonus_bp.get(tcte_2y.PAGE_URL)
@role_required("student", "teacher", "staff", "admin")
def tcte_page():
    """二技統一入學測驗（統測）重點（12-02 使用者要求，和證照競賽加分頁互相連結）。"""
    data = tcte_2y.load()
    return render_template(
        "student_tcte_2y.html",
        user=get_current_user(),
        data=data,
        source_label=tcte_2y.source_label(),
        pdf_link=tcte_2y.pdf_link,
        school_note=tcte_2y.SCHOOL_NOTE,
        reminder=tcte_2y.quote("school_decides"),
        bonus_url=technical_bonus.PAGE_URL,
    )


@technical_bonus_bp.get(technical_bonus.GUIDE_URL)
@role_required("student", "teacher", "staff", "admin")
def guide_page():
    """二技簡章怎麼看（12-02 使用者要求）：三種管道一句話區分、三張卡片、簡章前後不一致提醒、各份簡章出處。"""
    user = get_current_user()
    bonus, tcte = technical_bonus.load(), tcte_2y.load()
    return render_template(
        "student_twotech_guide.html",
        user=user,
        discrepancies=technical_bonus.discrepancies(),
        contact=bonus["committee_contact"],
        bonus_pdf=technical_bonus.pdf_link,
        bonus_source=bonus["source"],
        tcte_source=tcte["source"],
        bonus_url=technical_bonus.PAGE_URL,
        tcte_url=tcte_2y.PAGE_URL,
    )
