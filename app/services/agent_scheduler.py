"""升學 Agent 定期自動巡查（2026-11-27 使用者：Agent 要設定排程，每半年抓各校最新的招生資訊）。

做法：網站開著時，背景每 6 小時看一次「距離上次自動巡查滿幾天」，到期就執行一次 run_patrol
（到各校招生網站找簡章 → 檢查更新 → 用「AI 設定」裡的 AI 擷取成候選），結果照舊要管理員核准。

- 不改 Windows 工作排程器等系統設定；網站關著時不會跑，下次開站到期就補跑。
- 第一次啟動只開始計時，不會馬上跑（展示當下不會突然在背景大量連外網）。
- 間隔由管理員在「升學管道與簡章 Agent」頁或「Agent 組織圖」頁調整：每天、每 30 天、每季、每半年（預設）、每年或關閉。
- 查到官方來源有變動才發站內通知給管理員；沒變不通知。
- 自動測試（TESTING）與設定 AGENT_AUTO_PATROL=false 時不啟動。
"""
import threading
import time
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import SystemSetting

LAST_KEY = "agent_auto_patrol_last"
DAYS_KEY = "agent_auto_patrol_days"
DEFAULT_DAYS = 182
CHOICES = ((1, "每天"), (30, "每 30 天"), (91, "每季"), (182, "每半年"), (365, "每年"), (0, "關閉"))   # 12-27：招生期間要能查勤一點
CHECK_EVERY_SECONDS = 6 * 3600
FIRST_CHECK_AFTER_SECONDS = 300


def _now():
    return datetime.now(timezone.utc)


def _get(key):
    row = SystemSetting.query.filter_by(key=key).first()
    return row.value if row else None


def _set(key, value, actor=None):
    row = SystemSetting.query.filter_by(key=key).first()
    if row is None:
        row = SystemSetting(key=key, value=value)
        db.session.add(row)
    else:
        row.value = value
    if actor is not None:
        row.updated_by_id = actor.id
    db.session.commit()


# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def interval_days():
    try:
        return int(_get(DAYS_KEY) or DEFAULT_DAYS)
    except ValueError:
        return DEFAULT_DAYS


# 設定升學 Agent 自動巡查的間隔天數（只能選畫面上的選項）
# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def set_interval(days, actor):
    if days not in {value for value, _label in CHOICES}:
        raise ValueError("間隔只能選每天、每 30 天、每季、每半年、每年或關閉。")
    _set(DAYS_KEY, str(days), actor)


# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def last_run():
    value = _get(LAST_KEY)
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def status(now=None):
    """給管理員頁看：{days, label, last, next}；關閉時 next 是 None。"""
    now = now or _now()
    days, last = interval_days(), last_run()
    label = dict(CHOICES).get(days, f"每 {days} 天")
    following = (last + timedelta(days=days)) if (last and days) else None
    return {"days": days, "label": label, "last": last, "next": following, "choices": CHOICES}


# 讀寫的資料表：報考資格規則、招生規則版本、招生規則項目、招生時程、AI 代理工作、公開資料來源、公開來源變更、公開來源檢查快照……
def _changes():
    """官方來源到目前為止被記下幾次變動；巡查前後相減就知道這次有沒有查到新的。"""
    from app.models import PublicSourceChange
    return PublicSourceChange.query.count()


# 讀寫的資料表：通知
# 功能 A-07｜共用程式
def notify_admins(found, now):
    """有查到變動才通知管理員（12-24 指導老師：有變再講，沒變不要吵）。同一天只通知一次。"""
    from app.models import Notification, User
    key = f"auto-patrol-{now.date().isoformat()}"
    for admin in User.query.filter_by(role="admin"):
        if not Notification.query.filter_by(recipient_id=admin.id, notify_key=key).first():
            db.session.add(Notification(recipient_id=admin.id, notify_key=key, link="/admin/agent",
                                        message=f"自動巡查發現官方招生資料有 {found} 處更新，等你核對；你核准後學生才看得到。"))
    db.session.commit()


def run_if_due(now=None, runner=None, count=None):
    """到期就巡查一次並記下時間；第一次只記開始計時。回傳 "started"、"ran"、"not_due" 或 "off"。"""
    now = now or _now()
    days = interval_days()
    if not days:
        return "off"
    last = last_run()
    if last is None:
        _set(LAST_KEY, now.isoformat())
        return "started"
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if now - last < timedelta(days=days):
        return "not_due"
    _set(LAST_KEY, now.isoformat())  # 先記時間：巡查很久或失敗也不會每 6 小時一直重跑
    if runner is None:
        from app.models import User
        from app.services.agent_patrol import run_patrol
        admin = User.query.filter_by(role="admin").order_by(User.id).first()
        if admin is None:
            return "not_due"
        runner = lambda: run_patrol(admin)  # noqa: E731
    count = count or _changes
    before = count()
    runner()
    found = count() - before
    if found > 0:
        notify_admins(found, now)
    return "ran"


# 讀寫的資料表：報考資格規則、招生規則版本、招生規則項目、招生時程、AI 代理工作、公開資料來源、公開來源變更、公開來源檢查快照……
def start(app):
    """在背景啟動定期檢查（daemon 執行緒，網站關掉就跟著結束）。"""
    if app.config.get("TESTING") or not app.config.get("AGENT_AUTO_PATROL", True):
        return None

    def loop():
        time.sleep(FIRST_CHECK_AFTER_SECONDS)
        while True:
            with app.app_context():
                try:
                    run_if_due()
                except Exception:  # 背景執行沒有人接例外；記在網站紀錄，下次再試
                    app.logger.exception("定期自動巡查失敗")
                finally:
                    db.session.remove()
            time.sleep(CHECK_EVERY_SECONDS)

    thread = threading.Thread(target=loop, name="agent-auto-patrol", daemon=True)
    thread.start()
    return thread
