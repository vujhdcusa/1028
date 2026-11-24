"""電子獎狀顯示開關：預設關閉（不在科辦選單與工作台顯示），系統管理員可在「系統設定」打開。

程式、資料表與既有獎狀資料都保留；關閉時只是隱藏入口。每次切換都記入操作紀錄。
"""
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

KEY = "show_e_certificate"


def is_enabled():
    """目前是否顯示電子獎狀入口；資料表或資料有問題時一律當作關閉。"""
    from app.models import SystemSetting

    try:
        row = SystemSetting.query.filter_by(key=KEY).first()
    except SQLAlchemyError:
        db.session.rollback()
        return False
    return bool(row and row.value == "1")


def save(enabled, user):
    """儲存開關並寫入操作紀錄；呼叫端負責 commit。"""
    from app.models import AuditLog, SystemSetting

    row = SystemSetting.query.filter_by(key=KEY).first()
    previous = bool(row and row.value == "1")
    value = "1" if enabled else "0"
    if row:
        row.value, row.updated_by_id = value, user.id
    else:
        db.session.add(SystemSetting(key=KEY, value=value, updated_by_id=user.id))
    db.session.add(AuditLog(user_id=user.id, action="system.e_certificate_switch", target_type="system_setting",
                            detail_json={"from": previous, "to": bool(enabled)}))
