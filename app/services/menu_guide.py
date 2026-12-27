"""每個選單的操作動畫（2026-12-01 使用者：用滑鼠操作給他們看每一個選單怎麼用）。

動畫是用測試站錄的（假資料），放在 `app/static/guide/角色/編號.gif`；最後一格的靜態圖（手冊用）放在
`docs/05_交接與專案管理/操作手冊/選單關鍵畫面/角色/編號.jpg`。
`manifest.json` 記每段動畫對應哪個選單、網址、這頁的重點說明。重錄：開測試站後執行 `scripts/record_menu_guide.py`
（輸出的 .png 要另存成上面資料夾的 .jpg，manifest 的 png 欄改名 keyframe）。
"""
import json
from pathlib import Path

GUIDE_DIR = Path(__file__).resolve().parent.parent / "static" / "guide"
ROLE_NAMES = {"student": "學生", "teacher": "導師", "chief": "科主任", "staff": "科助", "admin": "系統管理員"}
_cache = {}


def _load():
    path = GUIDE_DIR / "manifest.json"
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return []
    if _cache.get("stamp") != stamp:
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        _cache.update(stamp=stamp, rows=[row for row in rows if row.get("gif") and not row.get("error")])
    return _cache["rows"]


# 功能 C-30｜共用程式
def role_key(user):
    """科辦帳號分成科主任與科助（選單不一樣）；其他角色照帳號角色。"""
    if user is None:
        return None
    if user.role == "staff":
        from app.services import staff_roles
        return "chief" if staff_roles.is_chief(user) else "staff"
    return user.role


# 這個身分的選單說明清單
# 功能 C-30｜共用程式
def items(role):
    return [row for row in _load() if row["role"] == role]


# 12-02 走查第 41 項：導師版「帶多班時先選班級…」同一句出現 6 次、「行事曆」只寫「主要功能在這裡」。
# 教職員的操作說明：同一句出現 3 次以上就收到頁首說一次；沒有內容的提示不列。學生版（F3 負責）不動。
COMMON_MIN = 3
STAFF_ROLES = ("teacher", "chief", "staff", "admin")


def _empty_hint(hint):
    return hint.endswith("的主要功能在這裡")


# 功能 C-30｜共用程式
def common_hints(role):
    """這個角色每頁都重複的提示（頁首只說一次）。"""
    if role not in STAFF_ROLES:
        return []
    counts = {}
    for row in items(role):
        for hint in row.get("hints") or []:
            counts[hint] = counts.get(hint, 0) + 1
    return [hint for hint, count in counts.items() if count >= COMMON_MIN]


# 功能 C-30｜共用程式
def groups(role):
    """依左側選單的分組排好：[(分組名稱, [動畫…]), …]。"""
    result = []
    common = set(common_hints(role))
    rows = items(role)
    if role in STAFF_ROLES:
        rows = [dict(row, hints=[h for h in (row.get("hints") or []) if h not in common and not _empty_hint(h)])
                for row in rows]
    for row in rows:
        name = row.get("group") or "其他"
        if not result or result[-1][0] != name:
            result.append((name, []))
        result[-1][1].append(row)
    return result


def mark_closed(groups, user):
    """科辦帳號：左側選單現在沒有的項目（主任把科助權限關掉）標成 closed，說明頁不給連結。"""
    from app.services import staff_nav
    open_paths = {href.split("?", 1)[0] for _, _, rows in staff_nav.staff_nav_groups(user) for _, href, _ in rows}
    return [(name, [dict(row, closed=row["href"].split("?", 1)[0] not in open_paths) for row in rows])
            for name, rows in groups]


def for_page(user, full_path):
    """這一頁有沒有對應的操作動畫：先比完整網址（含 ?category=…），再比只有路徑的。"""
    role = role_key(user)
    if not role:
        return None
    full_path = (full_path or "").rstrip("?")
    rows = items(role)
    for row in rows:
        if row["href"] == full_path:
            return row
    path = full_path.split("?", 1)[0]
    same_path = [row for row in rows if row["href"].split("?", 1)[0] == path]
    return same_path[0] if len(same_path) == 1 else None
