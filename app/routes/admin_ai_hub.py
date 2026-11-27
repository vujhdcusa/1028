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
