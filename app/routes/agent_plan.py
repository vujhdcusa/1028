"""小助手規劃的 GitHub 風格頁面：規劃提案（像 Pull request）、待辦（像 Issues）、行動紀錄（像 Activity）。

後端沿用組員版 assistant_agent_service（同意式計畫，資料存在 AgentTask.result_json）；
這裡只負責整理成頁面。所有查詢都經過 plan_history(目前登入者)，別人的計畫一律 404。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   S-01 我的待辦（/student/agent/issues）
#   S-02 AI 建議清單（/student/agent/proposals）
#   S-03 AI 建議明細與採用（/student/agent/proposals/<int:plan_id>）
#   S-04 行動紀錄（/student/agent/activity）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.routes.main import get_current_user, role_required
from app.services.assistant_agent_service import decide_plan, plan_history, propose_plan, set_todo_status

agent_plan_bp = Blueprint("agent_plan", __name__)

# 待辦種類 → 標籤（像 GitHub 的 label）
LABELS = {
    "ocr": {"text": "OCR 核對", "tone": "danger"},
    "target": {"text": "目標校系", "tone": "info"},
    "gap": {"text": "補足缺件", "tone": "warn"},
    "data": {"text": "補資料", "tone": "plain"},
    "bio": {"text": "自傳", "tone": "done"},
}
KIND_LABEL = {"confirm_ocr": "ocr", "choose_targets": "target", "target_gap": "gap", "category": "data",
              "experience": "data", "autobiography": "bio"}
PLAN_STATE = {"pending": "等你同意", "succeeded": "已同意執行", "cancelled": "未執行"}


def _when(text):
    """plan_history 給的是 ISO 字串；轉回 datetime 交給 taipei_time 顯示台灣時間。"""
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _plans():
    return plan_history(get_current_user(), limit=None)


def _issues(plans):
    """plans 由新到舊；同一個待辦（key 相同）在好幾份計畫都出現時只列最新那份，避免重複規劃後待辦變兩份。"""
    rows, seen = [], set()
    for plan in plans:
        for index, todo in enumerate(plan["todos"]):
            key = todo.get("key")
            if key and key in seen:
                continue
            seen.add(key)
            rows.append({"plan": plan, "index": index, "todo": todo,
                         "label": KIND_LABEL.get(todo.get("kind"), "data"),
                         "closed": todo.get("status") == "completed",
                         "created_at": _when(plan["executed_at"]), "completed_at": _when(todo.get("completed_at"))})
    return rows


def _render(template, tab, plans, **context):
    rows = _issues(plans)
    done = sum(1 for row in rows if row["closed"])
    pending = next((plan for plan in plans if plan["status"] == "pending"), None)
    counts = {"issues": len(rows) - done, "done": done, "total": len(rows), "proposals": len(plans),
              "percent": round(done / len(rows) * 100) if rows else 0,
              "pending_id": pending["id"] if pending else None}
    return render_template(template, user=get_current_user(), tab=tab, counts=counts, labels=LABELS,
                           kind_label=KIND_LABEL, plan_state=PLAN_STATE, when=_when, **context)


# ┌ 送出動作：處理頁面送出的資料（屬於「AI 建議清單」頁面上的按鈕或表單；函式名 plan）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/agent/plan
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 propose_plan()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-02 AI 建議清單｜程式（送出動作）
@agent_plan_bp.post("/student/agent/plan")
@role_required("student")
def plan():
    proposal = propose_plan(get_current_user(), "幫我規劃下一步")
    # 處理完跳到「AI 建議明細與採用」（S-03）
    return redirect(url_for("agent_plan.proposal_page", plan_id=proposal["id"]))


# ┌ 我的待辦
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/agent/issues
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_agent_issues.html
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 plan_history()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_agent_issues.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-01 我的待辦｜程式
@agent_plan_bp.get("/student/agent/issues")
@role_required("student")
def issues():
    plans = _plans()
    state = "closed" if request.args.get("state") == "closed" else "open"
    label = request.args.get("label") if request.args.get("label") in LABELS else None
    rows = [row for row in _issues(plans) if not label or row["label"] == label]
    open_count = sum(1 for row in rows if not row["closed"])
    closed_count = len(rows) - open_count
    rows = [row for row in rows if row["closed"] == (state == "closed")]
    return _render("student_agent_issues.html", "issues", plans, rows=rows, state=state, label=label,
                   open_count=open_count, closed_count=closed_count)


# ┌ 送出動作：處理頁面送出的資料（屬於「我的待辦」頁面上的按鈕或表單；函式名 issue_action）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/agent/issues/<int:plan_id>/<int:index>/<action>
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 set_todo_status()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-01 我的待辦｜程式（送出動作）
@agent_plan_bp.post("/student/agent/issues/<int:plan_id>/<int:index>/<action>")
@role_required("student")
def issue_action(plan_id, index, action):
    if action not in ("close", "reopen"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    todo = set_todo_status(get_current_user(), plan_id, index, "completed" if action == "close" else "open")
    if not todo:
        abort(404)
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"「{todo['title']}」已{'標記完成' if action == 'close' else '重新開啟'}。")
    target = request.form.get("next") or ""
    # 只接受小助手頁面的相對路徑，避免被帶去外部網站
    if not target.startswith("/student/agent/") or "//" in target or "\\" in target:
        target = url_for("agent_plan.issues")
    return redirect(target)


# ┌ AI 建議清單
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/agent/proposals
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_agent_proposals.html
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 plan_history()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_agent_proposals.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-02 AI 建議清單｜程式
@agent_plan_bp.get("/student/agent/proposals")
@role_required("student")
def proposals():
    plans = _plans()
    return _render("student_agent_proposals.html", "proposals", plans, rows=plans)


# ┌ AI 建議明細與採用
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/agent/proposals/<int:plan_id>
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_agent_proposal.html
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 plan_history()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_agent_proposal.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-03 AI 建議明細與採用｜程式
@agent_plan_bp.get("/student/agent/proposals/<int:plan_id>")
@role_required("student")
def proposal_page(plan_id):
    plans = _plans()
    proposal = next((plan for plan in plans if plan["id"] == plan_id), None)
    if proposal is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    return _render("student_agent_proposal.html", "proposals", plans, proposal=proposal,
                   issues=[row for row in _issues([proposal])])


# ┌ 送出動作：處理頁面送出的資料（屬於「AI 建議明細與採用」頁面上的按鈕或表單；函式名 proposal_action）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/agent/proposals/<int:plan_id>/<decision>
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 decide_plan()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-03 AI 建議明細與採用｜程式（送出動作）
@agent_plan_bp.post("/student/agent/proposals/<int:plan_id>/<decision>")
@role_required("student")
def proposal_action(plan_id, decision):
    if decision not in ("approve", "reject"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    result = decide_plan(get_current_user(), plan_id, decision)
    if not result:
        abort(404)
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(result.get("message") or "", "message" if result.get("status") == "succeeded" else "warning")
    if result["status"] == "succeeded":
        # 處理完跳到「我的待辦」（S-01）
        return redirect(url_for("agent_plan.issues"))
    # 處理完跳到「AI 建議明細與採用」（S-03）
    return redirect(url_for("agent_plan.proposal_page", plan_id=plan_id))


# ┌ 行動紀錄
# │ 這是什麼：使用者打開就會看到的頁面；行動紀錄：由計畫與待辦的時間整理出來；只有動作，沒有任何聊天內容。
# │ 網址：GET /student/agent/activity
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_agent_activity.html
# │ 讀寫的資料表：AI 代理工作（AgentTask）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/assistant_agent_service.py 的 plan_history()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_agent_activity.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-04 行動紀錄｜程式
@agent_plan_bp.get("/student/agent/activity")
@role_required("student")
def activity():
    """行動紀錄：由計畫與待辦的時間整理出來；只有動作，沒有任何聊天內容。"""
    plans = _plans()
    events = []
    for plan in plans:
        events.append({"at": _when(plan["created_at"]), "icon": "⇄", "kind": "plan", "text": "小助手提出規劃提案",
                       "plan": plan})
        if plan["status"] == "succeeded":
            events.append({"at": _when(plan["executed_at"]) or _when(plan["finished_at"]), "icon": "✓", "kind": "merged",
                           "text": f"你同意執行，建立了 {len(plan['todos'])} 項待辦", "plan": plan})
        elif plan["status"] == "cancelled":
            events.append({"at": _when(plan["finished_at"]), "icon": "✕", "kind": "closed",
                           "text": "提案沒有執行（不採用或逾時）", "plan": plan})
        for todo in plan["todos"]:
            for entry in todo.get("history") or []:
                closed = entry.get("action") == "completed"
                events.append({"at": _when(entry.get("at")), "icon": "☑" if closed else "↺", "plan": plan,
                               "kind": "done" if closed else "reopen",
                               "text": f"你把「{todo['title']}」標記完成" if closed else f"你重新開啟「{todo['title']}」"})
    events = [event for event in events if event["at"]]
    # 資料庫讀回的時間沒有時區（UTC），JSON 裡的有 +00:00；統一成 UTC 再排序
    events.sort(key=lambda event: event["at"] if event["at"].tzinfo else event["at"].replace(tzinfo=timezone.utc),
                reverse=True)
    return _render("student_agent_activity.html", "activity", plans, events=events)
