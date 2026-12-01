# 管理員「AI 與 Agent」分類的頁面（2026-11-28，G 批）。掛在 admin_bp 上，網址都在 /admin 底下。
from flask import abort, redirect, render_template, request, url_for

from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.extensions import db
from app.services import ai_catalog


@admin_bp.get("/admin/ai-overview")
@role_required("admin")
def ai_overview():
    """AI 總覽：目前啟用的 AI、模型，以及每個用到 AI 的功能（依誰在用分組）。"""
    return render_template("admin_ai_overview.html", user=get_current_user(), data=ai_catalog.overview())


@admin_bp.get("/admin/ai-assistant")
@admin_bp.post("/admin/ai-assistant")
@role_required("admin")
def ai_assistant_page():
    """小助手：能做什麼（從登記的工具讀出）、每項資料學生端與導師端各自開關（12-01）、
    預覽送給 AI 的資料（12-01）、聊天與規劃待辦的差別、沒開 AI 時怎麼回答。"""
    from app.services import ai_assistant_catalog, assistant_settings, assistant_tools
    actor = get_current_user()
    message = None
    if request.method == "POST":
        # 表單送的是「打勾＝開著」的工具；沒打勾的就是要關的（鎖住的會被略過）
        registries = {"student": assistant_tools.STUDENT_TOOLS, "teacher": assistant_tools.TEACHER_TOOLS}
        changed = assistant_settings.save(actor, {
            role: [name for name in registries[role] if name not in request.form.getlist(f"on_{role}")]
            for role in assistant_settings.ROLES})
        db.session.commit()
        message = "已儲存，小助手下一次回答就照新的設定。" if changed else "沒有任何變動。"
    preview = None
    student_no = (request.args.get("preview") or "").strip()
    if student_no:
        preview = ai_assistant_catalog.preview_for_student(student_no, actor)
        db.session.commit()  # 預覽會寫一筆操作紀錄
    return render_template("admin_ai_assistant.html", user=actor, tools=ai_assistant_catalog.tools(),
                           roles=ai_assistant_catalog.ROLE_LABEL, planning=ai_assistant_catalog.planning(),
                           passages=ai_assistant_catalog.offline_passages(), off=assistant_settings.disabled(),
                           locked=assistant_settings.LOCKED, message=message, preview=preview, student_no=student_no,
                           preview_choices=ai_assistant_catalog.preview_choices())


@admin_bp.get("/admin/ai-models")
@admin_bp.post("/admin/ai-models")
@role_required("admin")
def ai_models_page():
    """AI 模型設定：每家 AI 用哪個模型（和「AI 設定」同一份設定）、自傳用的本機模型、本機已下載的模型。"""
    from app.services import ai_gateway, ai_models
    message = None
    if request.method == "POST":
        changes = ai_gateway.save_models(get_current_user(), {name: request.form.get(f"model_{name}", "")
                                                              for name in ai_gateway.PROVIDERS})
        message = f"已儲存，改了 {len(changes)} 家的模型。" if changes else "沒有任何變動。"
    return render_template("admin_ai_models.html", user=get_current_user(), data=ai_models.overview(), message=message)


@admin_bp.post("/admin/ai-overview/switch/<key>")
@role_required("admin")
def ai_feature_switch(key):
    """AI 總覽每一塊的開關：點了就切換（關閉前頁面會先確認）。只有管理員；資料都保留，只是功能改走替代做法。"""
    if not ai_catalog.switchable(key):
        abort(404)
    ai_catalog.save_enabled(key, request.form.get("enabled") == "1", get_current_user())
    db.session.commit()
    return redirect(url_for("admin.ai_overview", _anchor=f"brick-{key}"))
