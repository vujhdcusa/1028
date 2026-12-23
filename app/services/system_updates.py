"""系統更新公告（2026-12-24 使用者：公告系統修好哪些功能，讓大家與負責測試的 AI 知道要去測什麼）。

- 誰看得到：學生、導師、科辦、管理員都看得到 /updates；管理員在 /admin/updates 發布、修改、下架。
- 存哪裡：沿用公告資料表（announcements），kind="system"，內容欄位放 JSON，不新增資料表、不用資料庫遷移。
  二技公告、校內公告的清單都不會列出這一種（見 announcement_service）。
- 每一項寫：修了什麼、怎麼確認、在哪一頁、回報編號、和哪些身分有關。
- 通知：發布時選「全部使用者」或「只有管理員」收到站內通知（F-428），預設沿用上次的選擇；不管選哪個，
  四種身分都能自己到 /updates 看。之後修改不重複通知。公告不能刪，只能下架。
"""
import json
from datetime import datetime, timezone

from app.extensions import db
from app.models import Announcement, AuditLog, Notification, User

KIND = "system"
ROLES = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "管理員"}
URL = "/updates"
MAX_ITEMS = 40
NOTIFY = {"all": "全部使用者", "admin": "只有管理員"}


# 系統更新公告內容不合格的錯誤
# 功能 A-45｜共用程式
class UpdateError(ValueError):
    pass


def link_for(row):
    return f"{URL}#update-{row.id}"


# 功能 C-40、A-45｜共用程式
def content_of(row):
    """公告存的內容：{"note": 說明, "items": [...]}；讀不懂就當成沒有項目。"""
    try:
        data = json.loads(row.body or "{}")
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"note": data.get("note") or "", "notify": data.get("notify") if data.get("notify") in NOTIFY else "all", "items": [item for item in data.get("items") or [] if isinstance(item, dict)]}


# 功能 A-45｜共用程式
def read_form(form):
    """把發布表單整理成 (標題, 內容)；每一列的欄位名稱是 what-0、how-0…。不合格丟 UpdateError。"""
    title = (form.get("title") or "").strip()
    if not title:
        raise UpdateError("請填標題，例如「12 月 24 日更新」。")
    if len(title) > 100:
        raise UpdateError("標題最多 100 個字。")
    items = []
    for n in range(MAX_ITEMS):
        what, how = ((form.get(f"{key}-{n}") or "").strip() for key in ("what", "how"))
        page, ref = ((form.get(f"{key}-{n}") or "").strip() for key in ("page", "ref"))
        if not (what or how or page or ref):
            continue
        if not what or not how:
            raise UpdateError(f"第 {len(items) + 1} 項要同時填「修了什麼」和「怎麼確認」。")
        if page and (not page.startswith("/") or page.startswith("//") or "\\" in page):
            raise UpdateError(f"第 {len(items) + 1} 項的頁面要用 / 開頭的站內網址，例如 /student/files。")
        if len(what) > 200 or len(how) > 500 or len(page) > 200 or len(ref) > 60:
            raise UpdateError(f"第 {len(items) + 1} 項太長：修了什麼最多 200 字、怎麼確認最多 500 字。")
        roles = [role for role in ROLES if role in form.getlist(f"roles-{n}")]
        items.append({"what": what, "how": how, "page": page, "ref": ref, "roles": roles or list(ROLES)})
    if not items:
        raise UpdateError("至少要寫一項修好的功能。")
    notify = form.get("notify") if form.get("notify") in NOTIFY else "all"
    return title, {"note": (form.get("note") or "").strip()[:500], "notify": notify, "items": items}


def _log(actor, action, row):
    db.session.add(AuditLog(user_id=actor.id, action=action, target_type="announcement", target_id=row.id,
                            detail_json={"title": row.title, "items": len(content_of(row)["items"])}))


# 讀寫的資料表：公告、操作稽核紀錄、通知、使用者帳號
# 功能 A-45｜共用程式
def publish(title, content, actor):
    """發布並通知選定的對象（全部使用者或只有管理員）；回傳 (公告, 通知幾人)。"""
    now = datetime.now(timezone.utc)
    row = Announcement(kind=KIND, title=title, body=json.dumps(content, ensure_ascii=False), audience=",".join(ROLES),
                       status="published", created_by=actor.id, published_by=actor.id, published_at=now)
    db.session.add(row)
    db.session.flush()
    people = User.query.filter(User.role.in_(("admin",) if content["notify"] == "admin" else tuple(ROLES)), User.is_active.is_(True)).all()
    for person in people:
        db.session.add(Notification(recipient_id=person.id, message=f"系統更新：{title}"[:255], link=link_for(row)))
    _log(actor, "system_update.publish", row)
    db.session.commit()
    return row, len(people)


# 讀寫的資料表：公告、操作稽核紀錄
# 功能 A-45｜共用程式
def update(row, title, content, actor):
    row.title, row.body = title, json.dumps(content, ensure_ascii=False)
    _log(actor, "system_update.edit", row)
    db.session.commit()


# 讀寫的資料表：公告、操作稽核紀錄、通知
# 功能 A-45｜共用程式
def withdraw(row, actor):
    """下架：大家看不到了，紀錄保留；原本的通知拿掉連結。"""
    if row.status != "published":
        raise UpdateError("這則已經下架了。")
    row.status, row.withdrawn_by, row.withdrawn_at = "withdrawn", actor.id, datetime.now(timezone.utc)
    for note in Notification.query.filter_by(link=link_for(row)).all():
        note.link, note.message = None, f"（已下架）{note.message}"[:255]
        note.read_at = note.read_at or row.withdrawn_at
    _log(actor, "system_update.withdraw", row)
    db.session.commit()


# 讀寫的資料表：公告
# 功能 C-40、A-45｜共用程式
def published():
    return Announcement.query.filter_by(kind=KIND, status="published").order_by(
        Announcement.published_at.desc(), Announcement.id.desc()).all()


# 讀寫的資料表：公告
# 功能 A-45｜共用程式
def all_rows():
    return Announcement.query.filter_by(kind=KIND).order_by(Announcement.id.desc()).all()


# 讀寫的資料表：公告
# 功能 A-45｜共用程式
def last_notify():
    """上次發布選了通知誰；還沒發布過就是全部使用者。"""
    row = Announcement.query.filter_by(kind=KIND).order_by(Announcement.id.desc()).first()
    return content_of(row)["notify"] if row else "all"


# 功能 C-40｜共用程式
def view(rows, role=""):
    """畫面用：每則公告與它的項目（保留原本的編號 no）；role 有給就只留和這個身分有關的，沒有項目的公告不列。"""
    result = []
    for row in rows:
        content = content_of(row)
        items = [{**item, "no": no} for no, item in enumerate(content["items"], 1) if not role or role in (item.get("roles") or [])]
        if items:
            result.append({"row": row, "note": content["note"], "items": items})
    return result


# 讀寫的資料表：公告
# 功能 C-12｜共用程式
def report_start(update_id, number):
    """從公告按「回報這一項」時，回報表單先填好的開頭；對不到就回空字串。"""
    row = db.session.get(Announcement, update_id) if update_id else None
    if row is None or row.kind != KIND or row.status != "published":
        return ""
    items = content_of(row)["items"]
    if not number or not 1 <= number <= len(items):
        return ""
    item = items[number - 1]
    return f"【系統更新「{row.title}」第 {number} 項：{item['what'][:80]}】\n我做了什麼：\n結果看到什麼：\n"
