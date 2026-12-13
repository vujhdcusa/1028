"""查各校配分（2026-12-14 使用者：簡章要一頁一頁查太累，學生、老師要能直接查想去的學校）。
導師、科辦、管理員用這一頁；學生在「目標校系」搜尋，看到的是同一份資料。數字照抄簡章，不換算、不推估分數。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   T-24 查各校配分（/admission-scoring）
from flask import Blueprint, render_template, request

from app.routes.main import get_current_user, role_required
from app.services.admission_channel_agents import CHANNELS
from app.services.admission_forms_agent import channel_of
from app.services.admission_service import published_programs

scoring_lookup_bp = Blueprint("scoring_lookup", __name__)
PER_PAGE = 40


# ┌ 查各校配分
# │ 這是什麼：使用者打開就會看到的頁面；輸入學校或科系，直接看筆試、面試、書面審查各佔多少
# │ 網址：GET /admission-scoring
# │ 誰能用：導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admission_scoring.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）、簡章指定表件（AdmissionRequiredForm）
# │ 主要規則在：app/services/admission_service.py 的 published_programs()、app/services/admission_score_reader.py 的 total_of()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admission_scoring.html，直接改中文字
# │   ・改一頁列幾個校系 → 改上面的 PER_PAGE
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-24 查各校配分｜程式
@scoring_lookup_bp.get("/admission-scoring")
@role_required("teacher", "staff", "admin")
def page():
    everything = published_programs()
    channels = [(key, row["label"]) for key, row in CHANNELS.items() if any(channel_of(p) == key for p in everything)]
    channel = request.args.get("channel") or ""
    words = (request.args.get("q") or "")[:60].replace("台", "臺").split()
    rows = [p for p in everything if (channel not in CHANNELS or channel_of(p) == channel)
            and all(word in f"{p.school_name} {p.department_name}".replace("台", "臺") for word in words)]
    rows.sort(key=lambda p: (p.school_name, channel_of(p), p.department_name))
    pages = max(1, -(-len(rows) // PER_PAGE))
    number = min(max(request.args.get("page", 1, type=int), 1), pages)
    # 顯示畫面：app/templates/admission_scoring.html
    return render_template("admission_scoring.html", user=get_current_user(), channels=channels, channel=channel,
                           words=request.args.get("q") or "", total=len(everything), found=len(rows), page=number, pages=pages,
                           rows=rows[(number - 1) * PER_PAGE:number * PER_PAGE],
                           label={key: row["label"] for key, row in CHANNELS.items()}, channel_of=channel_of)
