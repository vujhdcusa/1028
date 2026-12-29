"""簡章學年度通知（2026-12-02 使用者：「116 尚未公告、目前顯示 115」要寫在通知裡）。

學生登入時，若校系清單裡還有 116 學年度簡章沒公告、暫用 115 學年度簡章的校系，鈴鐺通知寫一則說明。
同一個學生只通知一次（notify_key 去重）；數字從 app/content/prospectus_scoring.json 的 year_status 算。
"""
from app.extensions import db

NOTIFY_KEY = "prospectus_116_not_announced"
OLD_YEAR_STATUSES = ("not_announced", "current")


# 功能 A-35、C-21、C-23、F-15｜共用程式
def old_year_count():
    from app.services.prospectus_scoring import _load
    return sum(1 for entry in _load().values() if entry.get("year_status") in OLD_YEAR_STATUSES)


# 簡章還沒公告的提醒文字
# 功能 A-35、C-21、C-23、F-15｜共用程式
def message(count):
    return (f"簡章提醒：目前有 {count} 個校系的 116 學年度簡章還沒公告（例如中國科大去年 1 月 27 日才公告），"
            "這些校系顯示的是 115 學年度簡章，只供參考、不是今年的；公告後系統會換成新版。")


# 讀寫的資料表：通知
# 功能 A-35、C-21、C-23、F-15｜共用程式
def ensure_for(user):
    """學生登入時呼叫；已經通知過或沒有舊版校系就不做事。回傳是否新增了通知。"""
    from flask import current_app
    from app.models import Notification
    # 自動化測試預設關（很多舊測試在數學生的通知筆數）；正式與展示站預設開
    if not current_app.config.get("PROSPECTUS_NOTICE", not current_app.testing):
        return False
    if getattr(user, "role", None) != "student":
        return False
    from app.services import admission_year
    if admission_year.active():          # 管理員已指定全站用哪一年，不再說「還沒公告、先用去年的」
        return False
    count = old_year_count()
    if not count or Notification.query.filter_by(recipient_id=user.id, notify_key=NOTIFY_KEY).first():
        return False
    db.session.add(Notification(recipient_id=user.id, notify_key=NOTIFY_KEY, message=message(count)[:255],
                                link="/student/targets?track=twotech"))
    return True
