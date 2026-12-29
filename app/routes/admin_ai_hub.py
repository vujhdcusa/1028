
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-16 AI 總覽（/admin/ai-overview）
#   A-17 小助手（/admin/ai-assistant）
#   A-18 AI 模型設定（/admin/ai-models）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
# 管理員「AI 與 Agent」分類的頁面（2026-11-28，G 批）。掛在 admin_bp 上，網址都在 /admin 底下。
from flask import abort, redirect, render_template, request, url_for

from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.extensions import db
from app.services import ai_catalog


# ┌ AI 總覽
# │ 這是什麼：使用者打開就會看到的頁面；AI 總覽：目前啟用的 AI、模型，以及每個用到 AI 的功能（依誰在用分組）。
# │ 網址：GET /admin/ai-overview
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai_overview.html
# │ 讀寫的資料表：AI 每日用量（AiDailyUsage）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_catalog.py 的 overview()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai_overview.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-16 AI 總覽｜程式
@admin_bp.get("/admin/ai-overview")
@role_required("admin")
def ai_overview():
    """AI 總覽：目前啟用的 AI、模型，以及每個用到 AI 的功能（依誰在用分組）。"""
    # 顯示畫面：app/templates/admin_ai_overview.html
    return render_template("admin_ai_overview.html", user=get_current_user(), data=ai_catalog.overview())


# ┌ 小助手
# │ 這是什麼：使用者打開就會看到的頁面；小助手：能做什麼（從登記的工具讀出）、每項資料學生端與導師端各自開關（12-01）、
# │ 網址：POST /admin/ai-assistant；GET /admin/ai-assistant
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai_assistant.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_assistant_catalog.py 的 offline_passages()、app/services/ai_assistant_catalog.py 的 planning()、app/services/ai_assistant_catalog.py 的 tools()、app/services/assistant_settings.py 的 disabled()、app/services/assistant_settings.py 的 save()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai_assistant.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-17 小助手｜程式
@admin_bp.get("/admin/ai-assistant")
@admin_bp.post("/admin/ai-assistant")
@role_required("admin")
def ai_assistant_page():
    """小助手：能做什麼（從登記的工具讀出）、每項資料學生端與導師端各自開關（12-01）、
    聊天與規劃待辦的差別、沒開 AI 時怎麼回答。"""
    from app.services import ai_assistant_catalog, assistant_settings, assistant_tools
    actor = get_current_user()
    message = None
    if request.method == "POST":
        # 表單送的是「打勾＝開著」的工具；沒打勾的就是要關的（鎖住的會被略過）
        registries = {"student": assistant_tools.STUDENT_TOOLS, "teacher": assistant_tools.TEACHER_TOOLS}
        changed = assistant_settings.save(actor, {
            role: [name for name in registries[role] if name not in request.form.getlist(f"on_{role}")]
            for role in assistant_settings.ROLES})
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        message = "已儲存，小助手下一次回答就照新的設定。" if changed else "沒有任何變動。"
    # 顯示畫面：app/templates/admin_ai_assistant.html
    return render_template("admin_ai_assistant.html", user=actor, tools=ai_assistant_catalog.tools(),
                           roles=ai_assistant_catalog.ROLE_LABEL, planning=ai_assistant_catalog.planning(),
                           passages=ai_assistant_catalog.offline_passages(), off=assistant_settings.disabled(),
                           locked=assistant_settings.LOCKED, message=message)


# ┌ AI 模型設定
# │ 這是什麼：使用者打開就會看到的頁面；AI 模型設定：每家 AI 用哪個模型（和「AI 設定」同一份設定）、自傳用的本機模型、本機已下載的模型。
# │ 網址：POST /admin/ai-models；GET /admin/ai-models
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai_models.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_gateway.py 的 save_models()、app/services/ai_models.py 的 overview()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai_models.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-18 AI 模型設定｜程式
@admin_bp.get("/admin/ai-models")
@admin_bp.post("/admin/ai-models")
@role_required("admin")
def ai_models_page():
    """AI 模型設定：每家 AI 用哪個模型（和「AI 設定」同一份設定）、自傳用的本機模型、本機已下載的模型。"""
    from app.services import ai_gateway, ai_models
    message, status = None, 200
    if request.method == "POST":
        try:
            changes = ai_gateway.save_models(get_current_user(), {name: request.form.get(f"model_{name}", "")
                                                                  for name in ai_gateway.PROVIDERS})
            message = f"已儲存，改了 {len(changes)} 家的模型。" if changes else "沒有任何變動。"
        except ValueError as error:
            message, status = f"沒有儲存：{error}", 400
    # 顯示畫面：app/templates/admin_ai_models.html
    return render_template("admin_ai_models.html", user=get_current_user(), data=ai_models.overview(),
                           message=message), status


# ┌ 送出動作：AI 總覽每一塊的開關：點了就切換（關閉前頁面會先確認）。只有管理員；資料都保留，只是功能改走替代做法。（屬於「AI 總覽」頁面上的按鈕或表單；函式名 ai_feature_switch）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/ai-overview/switch/<key>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_catalog.py 的 save_enabled()、app/services/ai_catalog.py 的 switchable()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-16 AI 總覽｜程式（送出動作）
@admin_bp.post("/admin/ai-overview/switch/<key>")
@role_required("admin")
def ai_feature_switch(key):
    """AI 總覽每一塊的開關：點了就切換（關閉前頁面會先確認）。只有管理員；資料都保留，只是功能改走替代做法。"""
    if not ai_catalog.switchable(key):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    ai_catalog.save_enabled(key, request.form.get("enabled") == "1", get_current_user())
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「AI 總覽」（A-16）
    return redirect(url_for("admin.ai_overview", _anchor=f"brick-{key}"))
