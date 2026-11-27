"""資管科小助手的對話介面（右下角聊天視窗呼叫這裡）。"""

import json

from flask import Blueprint, jsonify, request

from app.routes.main import get_current_user, role_required
from app.services.assistant_agent_service import decide_plan, plan_history, set_todo_status
from app.services.assistant_service import ask, offline_answer

assistant_bp = Blueprint("assistant", __name__)


@assistant_bp.app_context_processor
def graduation_policy_defaults():
    from app.services.graduation_policy_summary import FALLBACK, SOURCE

    return {"graduation_policy_fallback": FALLBACK, "graduation_policy_source": SOURCE}


@assistant_bp.app_context_processor
def ai_feature_switch_for_templates():
    """G-F8：模板用 ai_on("功能代號") 問某個 AI 功能有沒有被管理員關閉（沒設定＝開啟）。"""
    from app.services import ai_catalog
    return {"ai_on": ai_catalog.enabled}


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
        db.session.commit()
    return jsonify({"ok": True})


@assistant_bp.post("/assistant/graduation-policy")
@role_required("student", "teacher", "staff", "admin")
def graduation_policy():
    from app.services.graduation_policy_summary import refresh_if_due

    return jsonify(refresh_if_due())


@assistant_bp.post("/assistant/ask")
@role_required("student", "teacher", "staff", "admin")
def assistant_ask():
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
    return jsonify(result)


# 以下三個由組員版（vujhdcusa/1028）移入：同意式計畫、行動紀錄、待辦狀態。
@assistant_bp.post("/assistant/plans/<int:plan_id>/<decision>")
@role_required("student")
def assistant_plan_decide(plan_id, decision):
    result = decide_plan(get_current_user(), plan_id, decision)
    if not result:
        return jsonify({"error": "找不到這份 Agent 計畫。"}), 404
    return jsonify(result)


@assistant_bp.get("/assistant/plans")
@role_required("student")
def assistant_plan_history():
    return jsonify({"plans": plan_history(get_current_user())})


@assistant_bp.post("/assistant/plans/<int:plan_id>/todos/<int:todo_index>/<status>")
@role_required("student")
def assistant_todo_status(plan_id, todo_index, status):
    todo = set_todo_status(get_current_user(), plan_id, todo_index, status)
    if not todo:
        return jsonify({"error": "找不到這個待辦。"}), 404
    return jsonify(todo)
