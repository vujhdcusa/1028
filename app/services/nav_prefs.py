"""鉛筆功能（2026-11-29）：自己排側欄（全體使用者）、手機底部列與「我的檔案」泡泡（學生），排法存在 user_nav_preferences。

- load(user)：讀出排法（壞掉或沒有就回空字典，畫面照預設）
- save(user, raw)：檢查後存起來；只收認得的大類、網址、代號，數量有上限
- apply_sidebar(groups, prefs)：照排法重排側欄大類與項目、拿掉收起來的項目
- tab_keys(prefs)／bubble_order(labels, prefs)：底部列四格、泡泡順序
畫面上一定要留著「首頁」「我的檔案」（不能收起來），免得學生把自己鎖在外面。
"""

import json

from app.extensions import db
from app.models import UserNavPreference

# 手機底部列可以選的功能（中間的資料夾鈕固定不動）；預設四格
TAB_CHOICES = ("home", "plan", "review", "grad", "awards", "autobio", "mydata")
DEFAULT_TABS = ("home", "plan", "review", "grad")
NEVER_HIDE = ("/student/dashboard", "/student/my-data")


# 功能 S-15｜共用程式
def never_hide(groups):
    """不能收起來的項目：學生的首頁、我的檔案，以及每個角色側欄最上面那一項（老師、科助的「工作台」）。"""
    first = groups[0][2][0][1] if groups and groups[0][2] else None
    return set(NEVER_HIDE) | ({first} if first else set())
# 「我的檔案」泡泡的名稱（和 partials/student_tabbar_v3.html 的 bubbles 一致；「打開我的檔案」固定在最後）
BUBBLE_LABELS = ("成績單", "檢定證照", "課程學習成果", "企業實習", "實務專題", "競賽／獎狀", "幹部、社團、志工", "作品集")
LIMIT = 60  # 每一種清單最多幾項，避免亂塞
NAME_MAX = 20  # 自訂名稱最多幾個字（11-29 使用者：側欄名稱可以自己改，例如「我要升學！」改成「目標校系」）


def _identity(user):
    """排法分身分存：合併「身分組」後同一個帳號可以切換老師／科助／主任，各身分的側欄不一樣（11-29）。"""
    title = (getattr(user, "job_title", None) or "") if user.role == "staff" else ""
    return f"{user.role}/{title}" if title else user.role


def _all(row):
    try:
        data = json.loads(row.data or "{}") if row else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        return {}
    if "by_identity" not in data:  # 早期存的格式（沒分身分）：當成目前這個身分的
        return {"by_identity": {}, "legacy": data} if data else {"by_identity": {}}
    return data


# 讀出使用者自訂的選單排列
# 讀寫的資料表：學生選單排列
def load(user):
    if user is None:
        return {}
    data = _all(UserNavPreference.query.filter_by(user_id=user.id).first())
    mine = data["by_identity"].get(_identity(user))
    if mine is None:
        mine = data.get("legacy") or {}
    return mine if isinstance(mine, dict) else {}


def _strings(value, allowed=None):
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:LIMIT]:
        if isinstance(item, str) and item and item not in out and len(item) <= 200 and (allowed is None or item in allowed):
            out.append(item)
    return out


# 功能 S-15｜共用程式
def clean(raw, groups, bubble_labels):
    """只留下認得的東西：大類名稱、各大類的網址、底部列代號、泡泡名稱。"""
    raw = raw if isinstance(raw, dict) else {}
    group_names = [name for name, _icon, _items in groups]
    hrefs = {name: [href for _label, href, _i in items] for name, _icon, items in groups}
    all_hrefs = {href for items in hrefs.values() for href in items}
    data = {"sidebar_groups": _strings(raw.get("sidebar_groups"), set(group_names))}
    items = raw.get("sidebar_items") if isinstance(raw.get("sidebar_items"), dict) else {}
    data["sidebar_items"] = {name: _strings(items.get(name), set(hrefs[name])) for name in group_names if items.get(name)}
    locked = never_hide(groups)
    data["sidebar_hidden"] = [h for h in _strings(raw.get("sidebar_hidden"), all_hrefs) if h not in locked]
    tabs = _strings(raw.get("tabs"), set(TAB_CHOICES))[:4]
    data["tabs"] = tabs if len(tabs) == 4 else list(DEFAULT_TABS)
    data["bubbles"] = _strings(raw.get("bubbles"), set(bubble_labels))
    # 自訂名稱：key 是大類名稱或項目網址；空白就是改回預設（不存）
    labels = raw.get("sidebar_labels") if isinstance(raw.get("sidebar_labels"), dict) else {}
    known = set(group_names) | all_hrefs
    data["sidebar_labels"] = {}
    for key, value in list(labels.items())[:LIMIT]:
        if key in known and isinstance(value, str):
            name = " ".join(value.split())[:NAME_MAX]
            if name:
                data["sidebar_labels"][key] = name
    return data


# 儲存使用者自訂的選單排列
# 讀寫的資料表：學生選單排列
# 功能 S-15｜共用程式
def save(user, raw, groups, bubble_labels):
    data = clean(raw, groups, bubble_labels)
    row = UserNavPreference.query.filter_by(user_id=user.id).first()
    if row is None:
        row = UserNavPreference(user_id=user.id)
        db.session.add(row)
    stored = _all(row)
    stored.pop("legacy", None)
    stored["by_identity"][_identity(user)] = data
    row.data = json.dumps(stored, ensure_ascii=False)
    db.session.commit()
    return data


# 讀寫的資料表：學生選單排列
# 功能 S-15｜共用程式
def reset(user):
    """只恢復目前這個身分的排法；其他身分的不動。"""
    row = UserNavPreference.query.filter_by(user_id=user.id).first()
    if row is None:
        return
    stored = _all(row)
    stored.pop("legacy", None)
    stored["by_identity"].pop(_identity(user), None)
    if stored["by_identity"]:
        row.data = json.dumps(stored, ensure_ascii=False)
    else:
        db.session.delete(row)
    db.session.commit()


def _ordered(items, order, key):
    """照 order 排，order 裡沒有的照原本順序接在後面（之後系統新增的項目也不會不見）。"""
    rank = {value: index for index, value in enumerate(order or [])}
    return sorted(items, key=lambda item: (rank.get(key(item), len(rank)), items.index(item)))


def apply_sidebar(groups, prefs):
    if not prefs:
        return groups
    hidden = set(prefs.get("sidebar_hidden") or [])
    out = []
    for name, icon, items in _ordered(list(groups), prefs.get("sidebar_groups"), lambda g: g[0]):
        kept = [item for item in items if item[1] not in hidden]
        if not kept:
            continue
        kept = _ordered(kept, (prefs.get("sidebar_items") or {}).get(name), lambda i: i[1])
        out.append((name, icon, kept))
    return out


def label(prefs, key, default):
    """側欄顯示的名稱：學生改過就用學生的，否則用預設。"""
    custom = ((prefs or {}).get("sidebar_labels") or {}).get(key)
    return custom if isinstance(custom, str) and custom.strip() else default


def tab_keys(prefs):
    tabs = (prefs or {}).get("tabs") or []
    return list(tabs) if len(tabs) == 4 and all(t in TAB_CHOICES for t in tabs) else list(DEFAULT_TABS)


def bubble_order(bubbles, prefs):
    return _ordered(list(bubbles), (prefs or {}).get("bubbles"), lambda b: b[0])


TAB_LABELS = {"home": ("首頁（我的五年）", "route"), "plan": ("我要升學", "target"), "review": ("備審資料", "file"),
              "grad": ("畢業門檻", "grad"), "awards": ("競賽／獎狀", "award"), "autobio": ("自傳", "book"),
              "mydata": ("我的檔案", "folder")}


def edit_model(groups, prefs):
    """鉛筆視窗用的資料：目前排法（含收起來的項目，用勾選表示）、底部列選了哪四個、泡泡順序。"""
    prefs = prefs or {}
    hidden = set(prefs.get("sidebar_hidden") or [])
    locked = never_hide(groups)
    model_groups = []
    for name, icon, items in _ordered(list(groups), prefs.get("sidebar_groups"), lambda g: g[0]):
        ordered = _ordered(list(items), (prefs.get("sidebar_items") or {}).get(name), lambda i: i[1])
        model_groups.append({"name": name, "shown_name": label(prefs, name, name), "icon": icon, "items": [
            {"label": text, "shown_label": label(prefs, href, text), "href": href, "icon": ic,
             "shown": href not in hidden, "locked": href in locked}
            for text, href, ic in ordered]})
    chosen = tab_keys(prefs)
    tabs = [{"key": k, "label": TAB_LABELS[k][0], "icon": TAB_LABELS[k][1], "on": k in chosen}
            for k in chosen + [k for k in TAB_CHOICES if k not in chosen]]
    bubbles = [b for b in _ordered(list(BUBBLE_LABELS), prefs.get("bubbles"), lambda b: b)]
    return {"groups": model_groups, "tabs": tabs, "bubbles": bubbles}
