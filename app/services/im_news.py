"""公開首頁「資管科最新活動」（2026-11-29 使用者）。

學校官網的「最新活動訊息」要一直往下滑才載入（共 40 幾頁、沒有分類），所以這裡：
- 抓官網「最新活動訊息」前幾頁與「資管科新聞」，只留標題、連結、官網編號；
- 依標題關鍵字分成六類（實務專題、課程檢核、企業實習、競賽與榮譽、科內活動、學長姊與校友），
  不用 AI、不花額度；看不懂的放「其他」，不會漏；
- 依學年分組：今年的展開，往年收起來；同一門課檢核的「相關資訊 → 審查結果 → 複評結果」排在一起。

抓到的內容只存本機 instance/im_news.json（不提交：新聞標題可能有學生真名）。
首頁只讀快取；超過一天會在背景重抓，抓不到就沿用上一次的內容。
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


def cache_path():
    return os.path.join(current_app.instance_path, "im_news.json")


def _load():
    try:
        with open(cache_path(), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def refresh(fetcher=None, pause=0.5):
    """抓官網、寫快取。成功回傳 True；一則都抓不到時不覆蓋舊快取，回傳 False。"""
    fetcher = fetcher or _school_fetch
    items = []
    for source, rcg, pages in SOURCES:
        for page in range(1, pages + 1):
            try:
                html = fetcher(BASE.format(rcg=rcg, page=page))
            except OSError:
                break
            found = parse_items(html.decode("utf-8", "replace") if isinstance(html, bytes) else html)
            if not found:
                break
            items.extend({**item, "source": source} for item in found)
            if pause:
                time.sleep(pause)  # 對學校網站客氣一點
    if not items:
        return False
    os.makedirs(current_app.instance_path, exist_ok=True)
    data = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items}
    tmp = cache_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, cache_path())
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


def home_data(background=True):
    data = _load()
    auto = (background and not current_app.config.get("TESTING") and not os.environ.get("PYTEST_CURRENT_TEST")
            and current_app.config.get("IM_NEWS_AUTO_REFRESH", True))  # 跑測試時絕不連官網
    if auto and (data is None or _stale(data)):
        _refresh_in_background(current_app._get_current_object())
    if not data:
        return {"categories": [], "fetched_at": None, "official": OFFICIAL_LIST}
    buckets = {key: [] for key, _ in CATEGORIES}
    for item in data.get("items", []):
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
