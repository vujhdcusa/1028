"""證照競賽加分頁（12-02 使用者要求）：116 技優甄審優待加分標準表、備註 1～9、對照我的資料。
網址固定 /student/technical-bonus（二技相關頁面會直接連這裡）。學生、導師、科辦都能看（簡章是公開資料）；
「對照我的資料」只有學生本人看得到。資料與比對見 app/services/technical_bonus.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   S-72 你的志願用到這一列（/student/technical-bonus）
#   S-73 二技統一入學測驗（統測）重點（12-02 使用者（/student/tcte-2y）
#   S-74 二技簡章怎麼看（/student/twotech-guide）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, render_template

from app.routes.main import get_current_user, role_required
from app.services import tcte_2y, technical_bonus, technical_bonus_calc

technical_bonus_bp = Blueprint("technical_bonus", __name__)


# ┌ 你的志願用到這一列
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/technical-bonus
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/student_technical_bonus.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、技優招生類別與職類相關程度對照（AdmissionSkillRelevance）、證照成果（CredentialRecord）、學習歷程成果（Portfolio）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/technical_bonus.py 的 discrepancy_by_row()、app/services/technical_bonus.py 的 load()、app/services/technical_bonus.py 的 matches()、app/services/technical_bonus.py 的 pdf_link()、app/services/technical_bonus.py 的 row_groups()、app/services/technical_bonus.py 的 source_label()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_technical_bonus.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-72 你的志願用到這一列｜程式
@technical_bonus_bp.get(technical_bonus.PAGE_URL)
@role_required("student", "teacher", "staff", "admin")
def page():
    user = get_current_user()
    data = technical_bonus.load()
    # 顯示畫面：app/templates/student_technical_bonus.html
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
        review_note=technical_bonus.review_note(),
        relevance_pages=technical_bonus.relevance_pages(),
    )


# ┌ 二技統一入學測驗（統測）重點（12-02 使用者
# │ 這是什麼：使用者打開就會看到的頁面；二技統一入學測驗（統測）重點（12-02 使用者要求，和證照競賽加分頁互相連結）。
# │ 網址：GET /student/tcte-2y
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/student_tcte_2y.html
# │ 主要規則在：app/services/tcte_2y.py 的 load()、app/services/tcte_2y.py 的 quote()、app/services/tcte_2y.py 的 source_label()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_tcte_2y.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-73 二技統一入學測驗（統測）重點（12-02 使用者｜程式
@technical_bonus_bp.get(tcte_2y.PAGE_URL)
@role_required("student", "teacher", "staff", "admin")
def tcte_page():
    """二技統一入學測驗（統測）重點（12-02 使用者要求，和證照競賽加分頁互相連結）。"""
    data = tcte_2y.load()
    # 顯示畫面：app/templates/student_tcte_2y.html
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


# ┌ 二技簡章怎麼看
# │ 這是什麼：使用者打開就會看到的頁面；二技簡章怎麼看（12-02 使用者要求）：三種管道一句話區分、三張卡片、簡章前後不一致提醒、各份簡章出處。
# │ 網址：GET /student/twotech-guide
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/student_twotech_guide.html
# │ 主要規則在：app/services/tcte_2y.py 的 load()、app/services/technical_bonus.py 的 discrepancies()、app/services/technical_bonus.py 的 load()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_twotech_guide.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-74 二技簡章怎麼看｜程式
@technical_bonus_bp.get(technical_bonus.GUIDE_URL)
@role_required("student", "teacher", "staff", "admin")
def guide_page():
    """二技簡章怎麼看（12-02 使用者要求）：三種管道一句話區分、三張卡片、簡章前後不一致提醒、各份簡章出處。"""
    user = get_current_user()
    bonus, tcte = technical_bonus.load(), tcte_2y.load()
    # 顯示畫面：app/templates/student_twotech_guide.html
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
