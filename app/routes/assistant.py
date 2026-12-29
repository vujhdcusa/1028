"""資管科小助手的對話介面（右下角聊天視窗呼叫這裡）。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-06 小助手建議清單（/assistant/plans）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

import json

from flask import Blueprint, jsonify, request

from app.routes.main import get_current_user, role_required
from app.services.assistant_agent_service import decide_plan, plan_history, set_todo_status
from app.services.assistant_service import ask, offline_answer

assistant_bp = Blueprint("assistant", __name__)


@assistant_bp.app_context_processor
def graduation_policy_defaults():
    from app.services.graduation_policy_summary import FALLBACK
    from app.services.upkeep_values import url

    return {"graduation_policy_fallback": FALLBACK, "graduation_policy_source": lambda: url("certificate-policy")}


@assistant_bp.app_context_processor
def ai_feature_switch_for_templates():
    """G-F8：模板用 ai_on("功能代號") 問某個 AI 功能有沒有被管理員關閉（沒設定＝開啟）。"""
    from app.services import ai_catalog
    return {"ai_on": ai_catalog.enabled}


@assistant_bp.app_context_processor
def page_intro_for_templates():
    """小助手在這一頁的介紹（12-14）；字在 app/services/assistant_pages.py。"""
    from app.services.assistant_pages import intro_for
    return {"assistant_intro": intro_for}


TOUR_DECLINED_KEY = "tour_declined:{}"


@assistant_bp.app_context_processor
def tour_declined_flag():
    """按過一次「不用導覽」就記在伺服器（2026-11-26 使用者：原本只記在瀏覽器，換網址或換電腦又一直問）。"""
    user = get_current_user()
    if not user:
        return {}
    from app.models import SystemSetting
    row = SystemSetting.query.filter_by(key=TOUR_DECLINED_KEY.format(user.id)).first()
    return {"tour_declined": bool(row)}


# ┌ 送出動作：記住這個帳號不要再主動問「需要導覽嗎？」；每頁仍可從頭像選單「看這頁的導覽」打開。（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 tour_declined）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/tour-declined
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/tour-declined")
@role_required("student", "teacher", "staff", "admin")
def tour_declined():
    """記住這個帳號不要再主動問「需要導覽嗎？」；每頁仍可從頭像選單「看這頁的導覽」打開。"""
    from app.extensions import db
    from app.models import SystemSetting
    user = get_current_user()
    key = TOUR_DECLINED_KEY.format(user.id)
    if not SystemSetting.query.filter_by(key=key).first():
        db.session.add(SystemSetting(key=key, value="1", updated_by_id=user.id))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify({"ok": True})


# ┌ 送出動作：處理頁面送出的資料（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 graduation_policy）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/graduation-policy
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/graduation_policy_summary.py 的 refresh_if_due()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/graduation-policy")
@role_required("student", "teacher", "staff", "admin")
def graduation_policy():
    from app.services.graduation_policy_summary import refresh_if_due

    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(refresh_if_due())


# ┌ 送出動作：處理頁面送出的資料（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 assistant_ask）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/ask
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生時程（AdmissionScheduleEvent）、技優招生類別與職類相關程度對照（AdmissionSkillRelevance）、AI 代理工作（AgentTask）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）……
# │ 主要規則在：app/services/assistant_resume.py 的 family_fill()、app/services/assistant_service.py 的 ask()、app/services/assistant_service.py 的 offline_answer()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/ask")
@role_required("student", "teacher", "staff", "admin")
def assistant_ask():
    from app.services import assistant_guard
    blocked = assistant_guard.gate(get_current_user(), request.form.get("message", ""))
    if blocked:
        return jsonify(blocked)
    if get_current_user().role in ("staff", "admin"):
        message = request.form.get("message", "").strip()[:1500]
        if not message:
            return jsonify({"answer": "請輸入你的問題。", "steps": [], "sources": [], "links": [], "plan": None})
        answer, sources = offline_answer(message, "目前使用本機文件查詢")
        return jsonify({"answer": answer, "steps": ["查科上規定"], "sources": sources, "links": [], "plan": None})
    try:
        history = json.loads(request.form.get("history") or "[]")
    except ValueError:
        history = []
    if not isinstance(history, list):
        history = []
    from app.services.assistant_resume import family_fill
    hit = family_fill(get_current_user(), request.form.get("message", ""), request.form.get("page", ""))
    if hit is not None:  # 實習履歷頁：學生說家庭生活，整理後填進履歷
        return jsonify(hit)
    result = ask(get_current_user(), request.form.get("message", ""), history=history,
                 page=request.form.get("page", ""))
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(result)


# ┌ 送出動作：12-01 使用者：學生問問題時，不要只轉圈，要看到小助手一步一步怎麼查資料、送了什麼給 AI。（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 assistant_process）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/process
# │ 誰能用：學生、導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生時程（AdmissionScheduleEvent）、技優招生類別與職類相關程度對照（AdmissionSkillRelevance）、AI 代理工作（AgentTask）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）……
# │ 主要規則在：app/services/assistant_service.py 的 explain()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/process")
@role_required("student", "teacher")
def assistant_process():
    """12-01 使用者：學生問問題時，不要只轉圈，要看到小助手一步一步怎麼查資料、送了什麼給 AI。
    回傳這個問題會跑的步驟（不呼叫 AI、很快）；畫面先一行一行顯示這些步驟，再呼叫 /assistant/ask 拿回答。
    只看得到自己的資料（導師是自己班），和 /assistant/ask 用同一套權限與遮蔽。"""
    from app.services.assistant_service import explain
    message = (request.form.get("message") or "").strip()[:1500]
    page = request.form.get("page", "")
    if not message or "internship-resume" in page or "實習履歷" in page:
        return jsonify({"steps": [], "ai": False})  # 實習履歷頁的「家庭生活」另有流程，照舊直接回答
    result = explain(get_current_user(), message, run=False, page=page)
    ai = result["path"] in ("gateway", "gemini")
    steps = [s for s in result["steps"] if not s["title"].startswith("送給 AI")]  # 最後一步由畫面自己計秒
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify({"steps": steps, "ai": ai})


# 以下三個由組員版（vujhdcusa/1028）移入：同意式計畫、行動紀錄、待辦狀態。
# ┌ 送出動作：處理頁面送出的資料（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 assistant_plan_decide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/plans/<int:plan_id>/<decision>
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 decide_plan()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/plans/<int:plan_id>/<decision>")
@role_required("student")
def assistant_plan_decide(plan_id, decision):
    result = decide_plan(get_current_user(), plan_id, decision)
    if not result:
        return jsonify({"error": "找不到這份 Agent 計畫。"}), 404
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(result)


# ┌ 小助手建議清單
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /assistant/plans
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 plan_history()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式
@assistant_bp.get("/assistant/plans")
@role_required("student")
def assistant_plan_history():
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify({"plans": plan_history(get_current_user())})


# ┌ 送出動作：處理頁面送出的資料（屬於「小助手建議清單」頁面上的按鈕或表單；函式名 assistant_todo_status）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /assistant/plans/<int:plan_id>/todos/<int:todo_index>/<status>
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 set_todo_status()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-06 小助手建議清單｜程式（送出動作）
@assistant_bp.post("/assistant/plans/<int:plan_id>/todos/<int:todo_index>/<status>")
@role_required("student")
def assistant_todo_status(plan_id, todo_index, status):
    todo = set_todo_status(get_current_user(), plan_id, todo_index, status)
    if not todo:
        return jsonify({"error": "找不到這個待辦。"}), 404
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(todo)
