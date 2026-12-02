"""公開首頁「資管科最新活動」（2026-11-29 使用者）。

學校官網的「最新活動訊息」要一直往下滑才載入（共 40 幾頁、沒有分類），所以這裡：
- 抓官網「最新活動訊息」前幾頁與「資管科新聞」，只留標題、連結、官網編號；
- 依標題關鍵字分成六類（實務專題、課程檢核、企業實習、競賽與榮譽、科內活動、學長姊與校友），
  不用 AI、不花額度；看不懂的放「其他」，不會漏；
- 依學年分組：今年的展開，往年收起來；同一門課檢核的「相關資訊 → 審查結果 → 複評結果」排在一起。

抓到的內容只存本機 instance/im_news.json（不提交：新聞標題可能有學生真名）。
首頁只讀快取；抓不到就沿用上一次的內容。

2026-11-30 使用者：管理員要能管這個 Agent，並做成排程——
- 排程：網站開著時每小時看一次，到期（預設每天，可改每週或關閉）就在背景抓一次；
  網站關著不會跑，下次開站到期就補抓。不改 Windows 工作排程器。
- 管理員頁「資管科最新活動 Agent」：看上次抓取結果（時間、幾則、失敗原因）、立即更新、改間隔、
  把單則設成不在首頁顯示（抓錯或不適合公開的消息）。設定都存在 system_settings，不加資料表。
"""
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from html import unescape

from flask import current_app

from app.services.form_source_agent import fetch as _school_fetch

BASE = "https://im.ukn.edu.tw/p/403-1028-{rcg}-{page}.php?Lang=zh-tw"
OFFICIAL_LIST = BASE.format(rcg=16, page=1)
# (來源代號, 官網列表編號, 抓幾頁)；最新活動訊息一頁 12 則，8 頁約是近兩個學年
SOURCES = (("activity", 16, 8), ("news", 337, 3))
STALE_AFTER = timedelta(hours=24)

CATEGORIES = (
    ("project", "實務專題"),
    ("course", "課程檢核"),
    ("intern", "企業實習"),
    ("award", "競賽與榮譽"),
    ("event", "科內活動"),
    ("alumni", "學長姊與校友"),
    ("other", "其他"),
)
LABELS = dict(CATEGORIES)
SHOW_PER_YEAR = 6  # 每個學年先列幾則，其餘收在「再看幾則」

_LINK = re.compile(r'<a[^>]+href="(https://im\.ukn\.edu\.tw/p/406-1028-(\d+)[^"]*)"[^>]*>(.*?)</a>', re.S)
_lock = threading.Lock()
_refreshing = False


# 功能 A-08、C-19｜共用程式
def parse_items(html):
    """官網列表頁 → [{title, url, id}]（照官網順序、去重複）。"""
    items, seen = [], set()
    for url, number, inner in _LINK.findall(html):
        title = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", inner))).strip()
        if not title or number in seen:
            continue
        seen.add(number)
        items.append({"title": title, "url": unescape(url), "id": int(number)})
    return items


# 功能 A-08、C-19、S-12、S-36｜共用程式
def classify(title, source="activity"):
    t = title
    if "專題" in t:
        return "project"
    if "實習" in t:
        return "intern"
    if re.search(r"課程|檢核|Java|程式語言審查", t):
        return "course"
    if re.search(r"比賽|競賽|會考|發明展|捷報|佳績|榮獲|奪|得獎|金牌|證照通過率", t):
        return "award"
    if source == "news":
        if re.search(r"謝師|師恩|參訪|活動|典禮|講座|營", t):
            return "event"
        return "alumni"  # 新聞其餘多是學長姊、校友的故事
    return "other"


# 功能 C-19、S-12、S-36｜共用程式
def academic_year(title):
    match = re.search(r"(?<!\d)(\d{3})\d?\s*學年", title)
    if match:
        return int(match.group(1))
    match = re.search(r"(?<!\d)(20\d\d)(?!\d)", title)
    if match:
        return int(match.group(1)) - 1911
    return None


def _subject(title):
    """同一件事的比對鍵：拿掉學年與階段字樣（相關資訊、審查結果、複評…）。"""
    t = re.sub(r"^\d{3,4}\s*學年度?|\(\d+級\)|（\d+級）", "", title)
    t = re.sub(r"[\(（]?(二次)?複評[\)）]?|相關資訊|審查|結果|公告|時程|檢核|課程", "", t)
    return re.sub(r"\s+", "", t)


# 功能 A-08、C-19、S-12、S-36｜共用程式
def cache_path():
    return os.path.join(current_app.instance_path, "im_news.json")


def _load():
    try:
        with open(cache_path(), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


INTERVAL_KEY = "im_news_interval_hours"
ATTEMPT_KEY = "im_news_last_attempt"
HIDDEN_KEY = "im_news_hidden"
INTERVALS = ((24, "每天"), (168, "每週"), (0, "關閉"))
DEFAULT_HOURS = 24
CHECK_EVERY_SECONDS = 3600
MAX_HIDDEN = 35  # system_settings.value 只有 255 字


def _setting(key):
    from app.models import SystemSetting
    row = SystemSetting.query.filter_by(key=key).first()
    return row.value if row else None


def _save_setting(key, value, actor=None):
    from app.extensions import db
    from app.models import SystemSetting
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
# 功能 A-08、C-19｜共用程式
def interval_hours():
    try:
        return int(_setting(INTERVAL_KEY) or DEFAULT_HOURS)
    except ValueError:
        return DEFAULT_HOURS


# 設定資管新聞自動更新的間隔
# 讀寫的資料表：系統設定
# 功能 A-08｜共用程式
def set_interval(hours, actor):
    if hours not in {value for value, _label in INTERVALS}:
        raise ValueError("間隔只能選每天、每週或關閉。")
    _save_setting(INTERVAL_KEY, str(hours), actor)


# 讀寫的資料表：系統設定
# 功能 A-08｜共用程式
def last_attempt():
    """最近一次抓取：{at, ok, count, error}；從沒抓過回傳 None。"""
    value = _setting(ATTEMPT_KEY)
    try:
        return json.loads(value) if value else None
    except ValueError:
        return None


def _record_attempt(ok, count=0, error=""):
    try:
        _save_setting(ATTEMPT_KEY, json.dumps({
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ok": ok, "count": count, "error": error[:80]}, ensure_ascii=False))
    except Exception:  # 記不了狀態也不影響抓取結果（例如還沒建資料表）
        from app.extensions import db
        db.session.rollback()


def _parse_time(value):
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# 讀寫的資料表：系統設定
# 功能 A-08｜共用程式
def schedule_status(now=None):
    """給管理員頁看：{hours, label, last, next, choices}；關閉時 next 是 None。"""
    now = now or datetime.now(timezone.utc)
    hours = interval_hours()
    attempt = last_attempt() or {}
    last = _parse_time(attempt.get("at"))
    following = (last + timedelta(hours=hours)) if (last and hours) else (now if hours else None)
    return {"hours": hours, "label": dict(INTERVALS).get(hours, f"每 {hours} 小時"), "last": last,
            "next": following, "choices": INTERVALS}


# 讀寫的資料表：系統設定
def run_if_due(now=None, runner=None):
    """到期就抓一次。回傳 "ran"、"not_due" 或 "off"。從沒抓過算到期。"""
    now = now or datetime.now(timezone.utc)
    hours = interval_hours()
    if not hours:
        return "off"
    last = _parse_time((last_attempt() or {}).get("at"))
    if last is not None and now - last < timedelta(hours=hours):
        return "not_due"
    (runner or refresh)()
    if runner is not None:  # 測試用的 runner 不會自己記時間
        _save_setting(ATTEMPT_KEY, json.dumps({"at": now.isoformat(timespec="seconds"), "ok": True,
                                               "count": 0, "error": ""}))
    return "ran"


# 讀寫的資料表：系統設定
# 功能 A-08、C-19、S-12、S-36｜共用程式
def hidden_ids():
    value = _setting(HIDDEN_KEY) or ""
    return {int(part) for part in value.split(",") if part.strip().isdigit()}


# 隱藏或顯示某一則資管新聞
# 讀寫的資料表：系統設定
# 功能 A-08｜共用程式
def set_hidden(item_id, hidden, actor):
    ids = hidden_ids()
    # 12-02 第二輪防呆（N5）：不存在的消息編號也會存進隱藏清單並顯示「已設成不在首頁顯示」
    if hidden and int(item_id) not in {item.get("id") for item in (_load() or {}).get("items", [])}:
        raise ValueError("找不到這則消息，可能已經被新的消息取代，請重新整理頁面。")
    if hidden:
        ids.add(int(item_id))
    else:
        ids.discard(int(item_id))
    if len(ids) > MAX_HIDDEN:
        raise ValueError(f"最多只能隱藏 {MAX_HIDDEN} 則，請先取消幾則舊的。")
    _save_setting(HIDDEN_KEY, ",".join(str(i) for i in sorted(ids)), actor)


# 讀寫的資料表：系統設定
# 功能 A-08｜共用程式
def admin_items():
    """管理員頁的清單：最新的在前，標出分類與是否隱藏。"""
    data = _load() or {}
    hidden = hidden_ids()
    rows = [{**item, "category": LABELS[classify(item["title"], item.get("source", "activity"))],
             "hidden": item["id"] in hidden} for item in data.get("items", [])]
    return sorted(rows, key=lambda r: -r["id"])


# 讀寫的資料表：系統設定
def start(app):
    """在背景啟動排程檢查（daemon 執行緒，網站關掉就跟著結束）。"""
    if app.config.get("TESTING") or not app.config.get("IM_NEWS_AUTO_REFRESH", True):
        return None

    def loop():
        time.sleep(120)  # 開站後等一下再抓，展示當下不會一開站就連外網
        while True:
            with app.app_context():
                try:
                    run_if_due()
                except Exception:  # 背景執行沒有人接例外；記在網站紀錄，下次再試
                    app.logger.exception("資管科最新活動排程抓取失敗")
                finally:
                    from app.extensions import db
                    db.session.remove()
            time.sleep(CHECK_EVERY_SECONDS)

    thread = threading.Thread(target=loop, name="im-news-schedule", daemon=True)
    thread.start()
    return thread


# 讀寫的資料表：系統設定
# 功能 A-08、C-19｜共用程式
def refresh(fetcher=None, pause=0.5):
    """抓官網、寫快取。成功回傳 True；一則都抓不到時不覆蓋舊快取，回傳 False。每次結果都記下來給管理員看。"""
    fetcher = fetcher or _school_fetch
    items = []
    error = ""
    for source, rcg, pages in SOURCES:
        for page in range(1, pages + 1):
            try:
                html = fetcher(BASE.format(rcg=rcg, page=page))
            except OSError as exc:
                error = error or str(exc)
                break
            found = parse_items(html.decode("utf-8", "replace") if isinstance(html, bytes) else html)
            if not found:
                break
            items.extend({**item, "source": source} for item in found)
            if pause:
                time.sleep(pause)  # 對學校網站客氣一點
    if not items:
        _record_attempt(False, error=f"沒有抓到任何消息，首頁沿用上一次的內容。{error}".strip())
        return False
    os.makedirs(current_app.instance_path, exist_ok=True)
    data = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items}
    tmp = cache_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, cache_path())
    _record_attempt(True, count=len(items))
    return True


def _refresh_in_background(app):
    global _refreshing
    with _lock:
        if _refreshing:
            return
        _refreshing = True

    def run():
        global _refreshing
        try:
            with app.app_context():
                refresh()
        except Exception:  # 背景抓取失敗不影響首頁
            pass
        finally:
            _refreshing = False

    threading.Thread(target=run, daemon=True).start()


def _stale(data):
    try:
        fetched = datetime.fromisoformat(data["fetched_at"])
    except (KeyError, TypeError, ValueError):
        return True
    return datetime.now(timezone.utc) - fetched > STALE_AFTER


def _group(items):
    years = {}
    for item in items:
        years.setdefault(academic_year(item["title"]), []).append(item)
    ordered = sorted(years, key=lambda y: (y is None, -(y or 0)))
    groups, opened = [], 0
    for index, year in enumerate(ordered):
        rows = years[year]
        if rows and rows[0]["category"] == "course":
            # 同一門課排在一起；每門課裡官網編號小（先公告）的在前；課與課之間照最新公告排
            newest = {}
            for row in rows:
                key = _subject(row["title"])
                newest[key] = max(newest.get(key, 0), row["id"])
            rows = sorted(rows, key=lambda r: (-newest[_subject(r["title"])], r["id"]))
        # 今年先展開；今年太少（例如學年剛開始只有 1 則）就連前一年一起展開
        is_open = year is not None and (index == 0 or (index == 1 and opened < 3))
        opened += len(rows) if is_open else 0
        groups.append({"label": f"{year} 學年度" if year else "其他年度", "items": rows,
                       "shown": rows[:SHOW_PER_YEAR], "more": rows[SHOW_PER_YEAR:], "open": is_open})
    return groups


# 2026-12-01 使用者：「實務專題」頁整合專題關卡與課程檢核。專題每人只做一份，但學校分好幾關公告；
# 課程檢核是另外幾門課各自的審查。只讀本機快取、不連官網。
PROJECT_STAGES = (
    ("專題審查申請、初審", r"審查申請|初審"),
    ("期中審查", r"期中審查(?![\(（]寒修)"),
    ("期中複評", r"期中複評"),
    ("寒修", r"寒修"),
    ("專題競賽暨成果發表會", r"競賽|成果發表"),
    ("畢業專題書面資料繳交", r"書面"),
    ("複評", r"(?<!期中)(?<!二次)複評"),
    ("二次複評", r"二次複評"),
    ("暑（搶）修", r"暑"),
)


# 企業實習頁（2026-12-01 使用者：「實習也可以用這種方式介紹」）；None 表示這關沒有官網公告，只放說明
INTERNSHIP_STAGES = (
    ("專四上：交實習申請（志願序、實習履歷）", None),
    ("實習單位錄取名單", r"錄取名單"),
    ("第一次返校座談", r"第一次返校"),
    ("第二次返校座談", r"第二次返校"),
    ("第三次返校座談", r"第三次返校"),
    ("第四次返校座談", r"第四次返校"),
    ("實習成果報告書規格", r"報告書規格"),
    ("實習成果發表會", r"成果發表"),
)


def _by_category():
    data = _load() or {}
    try:
        hidden = hidden_ids()
    except Exception:
        hidden = set()
    buckets = {}
    for item in data.get("items", []):
        if item.get("id") in hidden:
            continue
        buckets.setdefault(classify(item["title"], item.get("source", "activity")), []).append(item)
    fetched = data.get("fetched_at")
    try:
        fetched = (datetime.fromisoformat(fetched) + timedelta(hours=8)).strftime("%Y/%m/%d")
    except (TypeError, ValueError):
        fetched = None
    return buckets, fetched


def _stages(items, stage_rules):
    stages = []
    for label, pattern in stage_rules:
        hits = [item for item in items if pattern and re.search(pattern, item["title"])]
        stages.append({"label": label, "item": max(hits, key=lambda i: i["id"]) if hits else None, "has_notice": bool(pattern)})
    return stages


# 讀寫的資料表：系統設定
# 功能 S-12、S-36｜共用程式
def internship_page_data():
    """企業實習頁的實習流程：每一關連到官網最新公告；只讀本機快取。
    12-01 使用者：「再增加有哪些實習公司？最新的名單每年 11 月底～12 月初依序公告」——列出各年的「實習單位錄取名單」公告
    （同一年會有更新、二次更新，全部列出、新的在前）。名單裡有學生姓名，只放連結，不把內容抓進系統。"""
    buckets, fetched = _by_category()
    intern = buckets.get("intern", [])
    placements = sorted((item for item in intern if "錄取名單" in item["title"]), key=lambda i: -i["id"])
    return {"stages": _stages(intern, INTERNSHIP_STAGES), "placements": placements[:8],
            "fetched_at": fetched, "official": OFFICIAL_LIST}


# 讀寫的資料表：系統設定
# 功能 S-12、S-36｜共用程式
def project_page_data():
    """回傳 {"stages": [{label, item}], "courses": [{name, year, items}], "fetched_at", "official"}；沒有快取時 stages 的 item 都是 None。"""
    buckets, fetched = _by_category()
    course = buckets.get("course", [])
    stages = _stages(buckets.get("project", []), PROJECT_STAGES)
    subjects = {}
    for item in course:
        # 「行動APP開發與上架(寒修)」「…上架課(寒修)」「…上架」是同一門課
        name = re.sub(r"課$", "", re.sub(r"[\(（](寒修|暑修|搶修)[\)）]", "", _subject(item["title"])))
        if name:
            subjects.setdefault(name, []).append(item)
    courses = []
    for name, rows in subjects.items():
        latest_year = max((academic_year(r["title"]) or 0) for r in rows)
        rows = sorted((r for r in rows if (academic_year(r["title"]) or 0) == latest_year), key=lambda r: r["id"])
        courses.append({"name": name, "year": latest_year or None, "items": rows, "newest": rows[-1]["id"]})
    courses.sort(key=lambda c: -c["newest"])
    return {"stages": stages, "courses": courses, "fetched_at": fetched, "official": OFFICIAL_LIST}


def _plain(text):
    return re.sub(r"[\s()（）]", "", text or "").lower()


# 讀寫的資料表：系統設定
# 功能 S-12｜共用程式
def year_details(year_plan):
    """首頁五年路線的規劃卡點開（2026-12-01 使用者：「每一個細項你都知道要怎麼改了」）：
    每一年的課程對到課程檢核公告；專四放實習流程、專五放專題審查流程。year_plan 是 SCHOOL_YEAR_PLAN。"""
    project = project_page_data()
    intern = internship_page_data()
    details = {}
    for grade, plan in year_plan.items():
        names = [_plain(c) for c in plan.get("courses", [])]
        checks = [c for c in project["courses"]
                  if any(part and any(part in n or n in part for n in names) for part in _plain(c["name"]).split("/"))]
        details[grade] = {
            "checks": checks,
            "stages": intern["stages"] if grade == 4 else (project["stages"] if grade == 5 else []),
            "stage_title": "實習流程" if grade == 4 else ("專題審查流程" if grade == 5 else ""),
        }
    return details


# 首頁資管新聞區塊的資料
# 讀寫的資料表：系統設定
# 功能 C-19｜共用程式
def home_data(background=True):
    data = _load()
    auto = (background and not current_app.config.get("TESTING") and not os.environ.get("PYTEST_CURRENT_TEST")
            and current_app.config.get("IM_NEWS_AUTO_REFRESH", True))  # 跑測試時絕不連官網
    if auto and data is None and interval_hours():
        # 平常由排程抓（start）；只有完全沒快取時，首頁才順手在背景抓第一次
        _refresh_in_background(current_app._get_current_object())
    if not data:
        return {"categories": [], "fetched_at": None, "official": OFFICIAL_LIST}
    buckets = {key: [] for key, _ in CATEGORIES}
    try:
        hidden = hidden_ids()
    except Exception:  # 還沒建資料表時照常顯示
        hidden = set()
    for item in data.get("items", []):
        if item.get("id") in hidden:
            continue
        category = classify(item["title"], item.get("source", "activity"))
        buckets[category].append({**item, "category": category})
    categories = [{"key": key, "label": label, "count": len(buckets[key]), "years": _group(buckets[key])}
                  for key, label in CATEGORIES if buckets[key] or key != "other"]
    fetched = data.get("fetched_at")
    try:
        fetched = (datetime.fromisoformat(fetched) + timedelta(hours=8)).strftime("%m/%d")
    except (TypeError, ValueError):
        pass
    return {"categories": categories, "fetched_at": fetched, "official": OFFICIAL_LIST}
