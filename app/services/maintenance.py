"""系統維護中開關（2026-12-01 使用者：管理員按一下，所有人看到紅色大框「系統正在維護中，請稍後再試」）。

- 狀態存在 system_settings 的 maintenance_mode（"1" 開、"0" 關），重開伺服器仍保留，不用加資料表。
- 開著的時候：除了系統管理員，所有人（含未登入的首頁）畫面上方出現紅色大框；
  所有送出（POST）都擋下並回 503，資料不會被改。登入、登出、第二步驗證照常可用，管理員才進得來。
- 管理員自己只看到一條小提醒「目前是維護中」，照常操作。
- 每次切換寫一筆操作紀錄 system.maintenance_switch（從什麼狀態改成什麼狀態）。
"""
from flask import g, jsonify, render_template, request, session
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

KEY = "maintenance_mode"
ACTION = "system.maintenance_switch"
MESSAGE = "系統正在維護中，請稍後再試"
# 維護中仍可送出的端點：沒有它們管理員就登不進來關掉維護
ALLOWED_POST = {"main.login", "main.admin_login", "main.logout"}
ALLOWED_BLUEPRINTS = {"two_factor"}


# 讀寫的資料表：系統設定
# 功能 A-25｜共用程式
def is_on():
    """維護中嗎？同一個請求只查一次資料庫；資料表有問題時當作沒在維護（不要把整個網站擋掉）。"""
    if "_maintenance_on" in g:
        return g._maintenance_on
    from app.models import SystemSetting
    try:
        row = SystemSetting.query.filter_by(key=KEY).first()
        value = bool(row and row.value == "1")
    except SQLAlchemyError:
        db.session.rollback()
        value = False
    g._maintenance_on = value
    return value


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-25｜共用程式
def save(on, user):
    """儲存開關並寫操作紀錄；呼叫端負責 commit。回傳是否有改變。"""
    from app.models import AuditLog, SystemSetting
    previous = is_on()
    row = SystemSetting.query.filter_by(key=KEY).first()
    value = "1" if on else "0"
    if row:
        row.value, row.updated_by_id = value, user.id
    else:
        db.session.add(SystemSetting(key=KEY, value=value, updated_by_id=user.id))
    db.session.add(AuditLog(user_id=user.id, action=ACTION, target_type="system_setting",
                            detail_json={"from": previous, "to": bool(on)}))
    g._maintenance_on = bool(on)
    return previous != bool(on)


def _current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    from app.models import User
    return db.session.get(User, user_id)


def _is_admin():
    user = _current_user()
    return bool(user and user.role == "admin")


# 讀寫的資料表：系統設定、使用者帳號
def viewer_state():
    """模板用：None＝沒在維護；"admin"＝最高管理員看小提醒（附關閉連結）；
    "admin_general"＝一般管理員看小提醒（12-03：沒有系統維護功能，不給連結）；"everyone"＝其他人看紅色大框。"""
    if not is_on():
        return None
    if not _is_admin():
        return "everyone"
    from app.services import staff_accounts
    return "admin" if staff_accounts.is_primary_admin(_current_user()) else "admin_general"


# 讀寫的資料表：系統設定、使用者帳號
def block_writes():
    """before_request：維護中擋下非管理員的送出。回傳 None 表示放行。"""
    if request.method in ("GET", "HEAD", "OPTIONS") or not is_on():
        return None
    endpoint = request.endpoint or ""
    if endpoint in ALLOWED_POST or endpoint.split(".")[0] in ALLOWED_BLUEPRINTS or _is_admin():
        return None
    if request.is_json or request.accept_mimetypes.best == "application/json":
        return jsonify({"error": MESSAGE}), 503
    from app.routes.main import get_current_user
    return render_template("error_page.html", user=get_current_user(), code=503, title="系統維護中",
                           message=MESSAGE + "。這次送出的內容沒有存起來，維護結束後請再送一次。"), 503


def init_app(app):
    app.before_request(block_writes)
    app.context_processor(lambda: {"maintenance_state": viewer_state})
