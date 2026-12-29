"""資源回收桶（2026-12-14 使用者：像 Google 雲端硬碟，刪掉的先放著，列清單讓學生決定）。

收活動經歷與佐證檔案：刪除時先標記 deleted_at，保留 30 天；學生可以還原，也可以自己永久刪除。
滿 30 天就真的從資料庫和硬碟刪掉（使用者 2026-12-14 決定，取代規格 M10 的「一直保留」）。
現場要改保留幾天：改下面的 KEEP_DAYS；要改剩幾天提醒：改 WARN_DAYS。
"""
import threading
import time
from datetime import datetime, timedelta, timezone

from app import db
from app.models import Notification, Portfolio, PortfolioEvidence, SourceDocument, SystemSetting, User
from app.models.award_record import SchoolAwardRecord
from app.models.submission import SubmissionEvidence
from app.services import audit_service, review_snapshot_service, storage_service

KEEP_DAYS = 30
WARN_DAYS = 7
SINCE_KEY = "trash_since"  # 回收桶上線時間：更早刪的舊資料從這天開始算，不會一上線就被清掉
CHECK_EVERY_SECONDS = 6 * 3600

PROJECT_LIKE = ("project", "works")  # 專題與作品集，和 app/routes/student.py 的同名設定一致


# 讀寫的資料表：學習歷程成果、成果佐證
# 功能 S-77｜共用程式
def listing(student):
    """回傳 (經歷, 佐證)，最近刪的在前面。經歷還在回收桶時，它的佐證跟著經歷一起還原，不另外列。"""
    records = (Portfolio.query.filter_by(student_id=student.id).filter(Portfolio.deleted_at.isnot(None))
               .order_by(Portfolio.deleted_at.desc(), Portfolio.id.desc()).all())
    evidence = (PortfolioEvidence.query.join(Portfolio, Portfolio.id == PortfolioEvidence.portfolio_id)
                .filter(Portfolio.student_id == student.id, Portfolio.deleted_at.is_(None),
                        PortfolioEvidence.deleted_at.isnot(None))
                .order_by(PortfolioEvidence.deleted_at.desc(), PortfolioEvidence.id.desc()).all())
    return records, evidence


def together(record):
    """跟這筆經歷同一次刪掉的佐證；更早自己先刪掉的不算，還原後仍留在回收桶。"""
    return [item for item in record.all_evidence_items if item.deleted_at and item.deleted_at == record.deleted_at]


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)  # 資料庫存的是沒有時區標記的世界標準時間


# 讀寫的資料表：系統設定
# 功能 S-77｜共用程式
def since():
    """回收桶從什麼時候開始計時；第一次用到時記下現在。"""
    row = SystemSetting.query.filter_by(key=SINCE_KEY).first()
    if row is None:
        row = SystemSetting(key=SINCE_KEY, value=_now().isoformat())
        db.session.add(row)
        db.session.commit()
    return datetime.fromisoformat(row.value)


def expires_at(item, start):
    return max(item.deleted_at.replace(tzinfo=None), start) + timedelta(days=KEEP_DAYS)


def days_left(item, start):
    return max(0, -(-(expires_at(item, start) - _now()) // timedelta(days=1)))


def kept_reason(item):
    """不能永久刪除的原因；可以刪就回傳空字串。送審過的、已申請電子獎狀的是正式紀錄，要留著。"""
    record = item if isinstance(item, Portfolio) else item.portfolio
    if isinstance(item, Portfolio):
        if item.certificate:
            return "已申請電子獎狀，會一直保留"
        evidence_ids = [row.id for row in item.all_evidence_items]
        if review_snapshot_service.is_submitted(record):
            return "已送審，會一直保留"
    else:
        evidence_ids = [item.id]
    if evidence_ids and SubmissionEvidence.query.filter(SubmissionEvidence.evidence_id.in_(evidence_ids)).first():
        return "已送審，會一直保留"
    return ""


def _shared(location):
    """同一個檔案還有別筆資料在用，就不能刪檔案。"""
    return (PortfolioEvidence.query.filter_by(file_path=location).first() is not None
            or SourceDocument.query.filter_by(file_path=location).first() is not None)


# 讀寫的資料表：操作稽核紀錄、學習歷程成果、成果佐證、學校獎懲紀錄
# 功能 S-77｜共用程式
def purge(items, actor=None):
    """真的刪掉，不能復原。actor 是按下按鈕的學生；None 代表滿 30 天由系統清除。

    先刪資料庫、確定存好才刪檔案。操作紀錄只記編號與方式，不記內容。回傳 (刪了幾筆, 不能刪的名稱)。"""
    locations, blocked, count = set(), [], 0
    for item in items:
        is_record = isinstance(item, Portfolio)
        if kept_reason(item):
            blocked.append(item.title if is_record else item.display_name)
            continue
        if is_record:
            SchoolAwardRecord.query.filter_by(portfolio_id=item.id).update({"portfolio_id": None})
            rows = list(item.all_evidence_items)
        else:
            rows = [item]
        for row in rows:
            locations.add(row.file_path)
            db.session.delete(row)
        audit_service.record(actor, "portfolio.purge" if is_record else "evidence.purge",
                             "portfolio" if is_record else "portfolio_evidence", item.id,
                             detail={"by": "student" if actor else "expired"})
        if is_record:
            db.session.flush()
            db.session.expire(item)
            db.session.delete(item)
        count += 1
    db.session.commit()
    for location in locations - {None, ""}:
        if not _shared(location):
            storage_service.discard(location)
    return count, blocked


# 功能 S-77｜共用程式
def purge_selected(student, keys):
    """學生自己按「永久刪除」；只認得自己回收桶裡的東西。"""
    records, evidence = listing(student)
    wanted = set(keys)
    return purge([r for r in records if f"record:{r.id}" in wanted]
                 + [e for e in evidence if f"evidence:{e.id}" in wanted], actor=student)


# 讀寫的資料表：學習歷程成果、成果佐證、站內通知、系統設定
# 功能 S-77｜共用程式
def run_daily():
    """清掉滿 30 天的資料，並提醒剩 7 天內的學生。背景每 6 小時看一次。"""
    start, now, count = since(), _now(), 0
    owners = {row[0] for row in db.session.query(Portfolio.student_id).filter(Portfolio.deleted_at.isnot(None))}
    owners |= {row[0] for row in db.session.query(Portfolio.student_id).join(
        PortfolioEvidence, PortfolioEvidence.portfolio_id == Portfolio.id).filter(PortfolioEvidence.deleted_at.isnot(None))}
    for owner_id in owners:
        student = db.session.get(User, owner_id)
        records, evidence = listing(student)
        items = [item for item in records + evidence if not kept_reason(item)]
        count += purge([item for item in items if expires_at(item, start) <= now])[0]
        soon = [item for item in items if now < expires_at(item, start) <= now + timedelta(days=WARN_DAYS)]
        key = f"trash:{min(expires_at(item, start) for item in soon):%Y-%m-%d}" if soon else None
        recent = Notification.query.filter(Notification.recipient_id == owner_id, Notification.notify_key.like("trash:%"),
                                           Notification.created_at > now - timedelta(days=WARN_DAYS)).first()
        if soon and not recent and not Notification.query.filter_by(recipient_id=owner_id, notify_key=key).first():
            db.session.add(Notification(recipient_id=owner_id, notify_key=key, link="/student/trash",
                                        message=f"資源回收桶有 {len(soon)} 筆資料快到期，到期會永久刪除。要留著請先還原。"))
            db.session.commit()
    return count


# 功能 S-77｜共用程式
def start(app):
    """在背景定期清理（網站關掉就跟著結束，下次開站再補）；自動測試時不啟動。"""
    if app.config.get("TESTING"):
        return None

    def loop():
        time.sleep(180)
        while True:
            with app.app_context():
                try:
                    run_daily()
                except Exception:  # 背景執行沒有人接例外；記在網站紀錄，下次再試
                    db.session.rollback()
                    app.logger.exception("資源回收桶清理失敗")
                finally:
                    db.session.remove()
            time.sleep(CHECK_EVERY_SECONDS)

    thread = threading.Thread(target=loop, name="trash-cleanup", daemon=True)
    thread.start()
    return thread


# 讀寫的資料表：操作稽核紀錄、備審審查紀錄、學習歷程成果、成果佐證
# 功能 S-77｜共用程式
def restore(student, keys):
    """還原勾選的項目；keys 是 "record:編號" 或 "evidence:編號"。只認得自己回收桶裡的東西。

    回傳 (還原幾筆, 因為經歷已送審而不能還原的佐證名稱)。"""
    records, evidence = listing(student)
    wanted = set(keys)
    files, blocked, count = [], [], 0
    for record in records:
        if f"record:{record.id}" not in wanted:
            continue
        for item in together(record):
            item.deleted_at = None
            files.append(item.file_path)
        record.deleted_at = None
        audit_service.record(student, "portfolio.restore", "portfolio", record.id)
        count += 1
    for item in evidence:
        if f"evidence:{item.id}" not in wanted:
            continue
        if review_snapshot_service.is_submitted(item.portfolio):  # 送審後內容不能變，放回去等於改了送審過的經歷
            blocked.append(item.display_name)
            continue
        item.deleted_at = None
        if item.portfolio.category in PROJECT_LIKE and item.external_url:
            item.portfolio.status = "draft"  # 和移除連結一樣：作品內容變了，要學生重新確認
        audit_service.record(student, "evidence.restore", "portfolio_evidence", item.id)
        files.append(item.file_path)
        count += 1
    db.session.commit()
    for location in files:
        storage_service.unmark_deleted(location)
    return count, blocked
