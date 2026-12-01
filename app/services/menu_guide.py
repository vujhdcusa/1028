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


def role_key(user):
    """科辦帳號分成科主任與科助（選單不一樣）；其他角色照帳號角色。"""
    if user is None:
        return None
    if user.role == "staff":
        from app.services import staff_roles
        return "chief" if staff_roles.is_chief(user) else "staff"
    return user.role


def items(role):
    return [row for row in _load() if row["role"] == role]


def groups(role):
    """依左側選單的分組排好：[(分組名稱, [動畫…]), …]。"""
    result = []
    for row in items(role):
        name = row.get("group") or "其他"
        if not result or result[-1][0] != name:
            result.append((name, []))
        result[-1][1].append(row)
    return result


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
