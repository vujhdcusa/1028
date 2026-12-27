"""操作說明（每個選單的滑鼠操作動畫）與導覽卡用的動畫網址（2026-12-01）。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-30 操作說明（/guide）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, render_template, request, url_for

from app.routes.main import get_current_user, role_required
from app.services import menu_guide

menu_guide_bp = Blueprint("menu_guide", __name__)


@menu_guide_bp.app_context_processor
def inject_page_guide():
    """每頁把「這頁的操作動畫」交給導覽卡（components.js 讀 body 的 data-guide-gif）。"""
    def page_guide():
        if request.endpoint in (None, "static"):
            return None
        try:
            user = get_current_user()
            row = menu_guide.for_page(user, request.full_path)
        except Exception:  # noqa: BLE001  說明用的小功能，出錯不能讓頁面壞掉
            return None
        if not row:
            return None
        return {"gif": url_for("static", filename="guide/" + row["gif"]), "label": row["label"],
                "url": url_for("menu_guide.page", role=menu_guide.role_key(user) if user.role == "admin" else None)
                + f"#guide-{row['role']}-{row['no']}"}
    return {"page_guide": page_guide}


# ┌ 操作說明
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /guide
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/menu_guide.html
# │ 主要規則在：app/services/menu_guide.py 的 common_hints()、app/services/menu_guide.py 的 groups()、app/services/menu_guide.py 的 role_key()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/menu_guide.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-30 操作說明｜程式
@menu_guide_bp.get("/guide")
@role_required("student", "teacher", "staff", "admin")
def page():
    user = get_current_user()
    own = menu_guide.role_key(user)
    role = own
    if user.role == "admin":
        # 管理員要幫各角色解答，可以切換看每個角色的動畫
        role = request.args.get("role") or own
        if role not in menu_guide.ROLE_NAMES:
            # 找不到這筆資料，顯示「找不到」（404）
            abort(404)
    groups = menu_guide.groups(role)
    if own == "staff":
        # 12-28 大測試 F-06：主任關掉的項目，說明頁不再給「打開這一頁」（點了是 403），改註明主任沒有開
        groups = menu_guide.mark_closed(groups, user)
    # 顯示畫面：app/templates/menu_guide.html
    return render_template("menu_guide.html", user=user, role=role, role_name=menu_guide.ROLE_NAMES[role],
                           own_role=own, groups=groups, count=sum(len(rows) for _, rows in groups),
                           common_hints=menu_guide.common_hints(role),
                           roles=menu_guide.ROLE_NAMES if user.role == "admin" else None)
