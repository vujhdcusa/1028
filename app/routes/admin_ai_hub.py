# 管理員「AI 與 Agent」分類的頁面（2026-11-28，G 批）。掛在 admin_bp 上，網址都在 /admin 底下。
from flask import render_template

from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import ai_catalog


@admin_bp.get("/admin/ai-overview")
@role_required("admin")
def ai_overview():
    """AI 總覽：目前啟用的 AI、模型，以及每個用到 AI 的功能（依誰在用分組）。"""
    return render_template("admin_ai_overview.html", user=get_current_user(), data=ai_catalog.overview())


@admin_bp.get("/admin/ai-assistant")
@role_required("admin")
def ai_assistant_page():
    """小助手：能做什麼（從登記的工具讀出）、聊天與規劃待辦的差別、沒開 AI 時怎麼回答。"""
    from app.services import ai_assistant_catalog
    return render_template("admin_ai_assistant.html", user=get_current_user(), tools=ai_assistant_catalog.tools(),
                           roles=ai_assistant_catalog.ROLE_LABEL, planning=ai_assistant_catalog.planning(),
                           passages=ai_assistant_catalog.offline_passages())
