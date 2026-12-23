"""管理員可以在網頁上改的規則檔與年度資料（2026-12-17 使用者）。

- 程式附的原版留在 app/ 底下，永遠不改；管理員改的每一版另外存在 instance/upkeep/，更新系統不會蓋掉，也隨時能還原。
- 存檔前先檢查（必要段落、帶入欄位、年度、格式），不合格就不存。
- 讀檔一律走 text(kind, name)：有採用中的版本就用它，沒有就用原版。
"""
import json
import os
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from flask import current_app, has_app_context

APP = Path(__file__).resolve().parents[1]
KINDS = {
    "skill": ("Agent 怎麼讀簡章", APP / "agent_skills", "*/SKILL.md"),
    "toc": ("備審目錄怎麼排", APP / "content", "portfolio_toc_rules.md"),
    "doc": ("小助手回答規定用的文件", APP / "content" / "knowledge", "*.md"),
    "links": ("康寧官網表單連結", APP / "content", "school_form_links.txt"),
    "data": ("年度資料檔", APP / "content", None),
}
# 檔名後面接學年度，例如 technical_bonus_116.json；要多一年就多放一個檔
DATA_FILES = {"technical-bonus": "technical_bonus", "bonus-relevance": "technical_bonus_relevance", "tcte-2y": "tcte_2y"}
DATA_TITLES = {"technical-bonus": "技優優待加分表", "bonus-relevance": "證照職類與招生類別對照表", "tcte-2y": "二技統測重點"}
DEFINITION_ROWS = ("負責什麼", "輸入", "用到的工具", "輸出", "什麼情況留空")
MAX_TEXT = 60_000
MAX_DATA = 3_000_000
_lock = threading.Lock()
_draft = ContextVar("upkeep_draft", default={})


class UpkeepError(ValueError):
    """內容不合格，不能存；訊息直接給管理員看。"""


# ---------- 有哪些檔 ----------

@lru_cache(maxsize=1)      # 程式附的檔在執行中不會增減
def _paths():
    found = {}
    for kind, (_label, folder, pattern) in KINDS.items():
        if kind == "data":
            for name, stem in DATA_FILES.items():
                years = {int(path.stem.rsplit("_", 1)[1]): path for path in folder.glob(f"{stem}_[0-9][0-9][0-9].json")}
                found[(kind, name)] = years
        else:
            for path in sorted(folder.glob(pattern)):
                found[(kind, path.parent.name if kind == "skill" else path.stem)] = path
    return found


def original(kind, name):
    path = _paths().get((kind, name))
    if path is None:
        raise LookupError(f"{kind}/{name}")
    if kind == "data":                      # 每年一份：用管理員指定的學年度，那一年沒有就用比它舊的
        from app.services import admission_year
        path = path[admission_year.pick(path)]
    return _read(path)


def _read(path):
    """同一頁會讀很多次：檔案沒變就用記住的內容。"""
    stat = path.stat()
    return _cached(path, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=64)
def _cached(path, _changed_at, _size):
    return path.read_text(encoding="utf-8")


def title_of(kind, name, content):
    if kind == "data":
        return DATA_TITLES[name]
    if kind == "links":
        return "表單名稱與網址"
    found = re.search(r"^title: ?(.+)$", content, re.M) if kind == "doc" else re.search(r"^# (.+)$", content, re.M)
    return found.group(1).strip() if found else name


# ---------- 版本 ----------

def base_folder():
    if not has_app_context():
        return None
    folder = current_app.config.get("UPKEEP_FOLDER")
    if not folder and current_app.testing:
        return None                         # 測試不碰真的 instance 資料夾
    return Path(folder) if folder else Path(current_app.instance_path) / "upkeep"


def _slot(kind, name):
    base = base_folder()
    return base / f"{kind}-{name}" if base else None


def _index(kind, name):
    slot = _slot(kind, name)
    try:
        return json.loads(_read(slot / "index.json")) if slot else {"active": 0, "versions": []}
    except (OSError, ValueError):
        return {"active": 0, "versions": []}


def active(kind, name):
    """採用中的版本編號；0 是程式附的原版。"""
    return _index(kind, name)["active"]


def history(kind, name):
    return list(reversed(_index(kind, name)["versions"]))


def version_text(kind, name, number):
    if number == 0:
        return original(kind, name)
    if number not in {row["no"] for row in _index(kind, name)["versions"]}:
        raise LookupError(number)
    return _read(_slot(kind, name) / f"{number}.txt")


def data_year(content):
    """年度資料檔是哪一學年度的；讀不出來回傳 None。"""
    return _data_year(content)


@lru_cache(maxsize=32)
def _data_year(content):
    try:
        return json.loads(content)["source"]["school_year"]
    except (ValueError, KeyError, TypeError):
        return None


def _version_for_year(name, number):
    """管理員指定學年度時，上傳過的各版與程式附的一起挑：同一年以採用中的那一版優先，其次是最新上傳的。"""
    from app.services import admission_year
    year = admission_year.active()
    if not year or not number:              # 沒有指定年度：照採用中的版本；按過「還原」就用程式附的
        return number
    by_year = {data_year(original("data", name)): 0}
    for candidate in [*sorted(row["no"] for row in _index("data", name)["versions"]), number]:
        try:
            by_year[data_year(version_text("data", name, candidate))] = candidate
        except (OSError, LookupError):
            continue
    by_year.pop(None, None)
    return by_year[admission_year.pick(by_year, year)]


# 很多功能都會用到，改這裡會影響全站
def text(kind, name):
    draft = _draft.get().get((kind, name))
    if draft is not None:
        return draft
    number = active(kind, name)
    if kind == "data":
        number = _version_for_year(name, number)
    if number:
        try:
            return version_text(kind, name, number)
        except (OSError, LookupError):      # 版本檔不見了：用原版，功能不能因此停掉
            pass
    return original(kind, name)


@contextmanager
def draft(kind, name, content):
    """這個區塊裡先用還沒存的內容（試讀用），離開就恢復；不影響其他人。"""
    token = _draft.set({**_draft.get(), (kind, name): content})
    try:
        yield
    finally:
        _draft.reset(token)


def _write(path, content):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
    _cached.cache_clear()   # Windows 的檔案時間只準到約 16 毫秒：連續兩次寫入、大小又一樣時，快取會認不出檔案變了（12-24 完整測試抓到）


def save(kind, name, content, actor, note, based_on):
    """存成新的一版並採用。based_on 是打開編輯時的版本，別人先改過就擋下。"""
    content = clean(content)
    problems = check(kind, name, content)
    if problems:
        raise UpkeepError("；".join(problems))
    slot = _slot(kind, name)
    if slot is None:
        raise UpkeepError("這個環境沒有設定存放資料夾，不能存")
    with _lock:
        index = _index(kind, name)
        if index["active"] != based_on:
            raise UpkeepError("這份內容剛剛被別人改過，請重新打開再改")
        if content == text(kind, name):
            raise UpkeepError("內容和現在用的一樣，沒有東西要存")
        number = max([row["no"] for row in index["versions"]], default=0) + 1
        slot.mkdir(parents=True, exist_ok=True)
        _write(slot / f"{number}.txt", content)
        index["versions"].append({"no": number, "by": actor.id, "note": (note or "").strip()[:100],
                                  "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        index["active"] = number
        _write(slot / "index.json", json.dumps(index, ensure_ascii=False, indent=1))
    return number


def restore(kind, name, number):
    """改回某一版（0 是原版）。不刪任何版本。"""
    version_text(kind, name, number)        # 沒有這一版就丟 LookupError
    with _lock:
        index = _index(kind, name)
        if index["active"] == number:
            return
        index["active"] = number
        _write(_slot(kind, name) / "index.json", json.dumps(index, ensure_ascii=False, indent=1))


# ---------- 檢查 ----------

def clean(content):
    return (content or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").rstrip() + "\n"


def _sections(content):
    return dict(re.findall(r"^## (.+?)\n(.*?)(?=^## |\Z)", content, re.M | re.S))


def skill_instructions(content):
    """技能檔裡「## 給 AI 的指示」那一段；沒有或是空的回傳空字串。
    存檔檢查和執行時（agent_skills.instructions）都用這一個，兩邊才不會一個說可以、一個讀不到。"""
    body = content.split("---", 2)[2] if content.startswith("---") and content.count("---") >= 2 else content
    found = re.search(r"^## 給 AI 的指示\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    return found.group(1).strip() if found else ""


def _fields(content):
    return set(re.findall(r"\{\{(.+?)\}\}", skill_instructions(content)))


def _check_skill(name, content):
    problems = []
    if not re.match(r"---\nname: " + re.escape(name) + r"\ndescription: .+\n(?:.+\n)*?---\n", content):
        problems.append(f"最上面的 name（{name}）和 description 不能刪改格式")
        return problems
    if re.search(r"^search: .+$", original("skill", name), re.M) and not re.search(r"^search: .+$", content.split("---", 2)[1], re.M):
        problems.append("最上面的 search（搜尋關鍵字）不能刪")
    sections = _sections(content)
    headings = re.findall(r"^## (.+?)\n", content, re.M)
    repeated = sorted({heading for heading in headings if headings.count(heading) > 1})
    if repeated:
        problems.append("同一個「## 標題」不能出現兩次：" + "、".join(repeated))
    rows = re.findall(r"^\| (\S+) \| .+ \|$", sections.get("定義", ""), re.M)
    missing = [row for row in DEFINITION_ROWS if row not in rows]
    if missing:
        problems.append(f"「定義」表少了：{'、'.join(missing)}")
    if not skill_instructions(content):
        problems.append("少了「## 給 AI 的指示」這一段，或裡面是空的")
    needed, given = _fields(original("skill", name)), _fields(content)
    if needed - given:
        problems.append("系統要帶入的欄位不能刪：" + "、".join("{{" + f + "}}" for f in sorted(needed - given)))
    if given - needed:
        problems.append("系統不認得這些欄位：" + "、".join("{{" + f + "}}" for f in sorted(given - needed)))
    return problems


def _check_doc(name, content):
    if not re.match(r"---\n(?:.*\n)*?title: ?\S.*\n(?:.*\n)*?---\n", content):
        return ["最上面的 --- 和 title（文件名稱）不能刪"]
    body = content.split("---", 2)[2]
    return [] if any(len(part.strip()) >= 20 for part in re.split(r"\n(?=## )", body)) else ["內容太少，小助手會查不到"]


def parse_links(content):
    """「## 分類」底下一行一個「名稱 | 網址」→ ((分類, ((名稱, 網址), ...)), ...)。"""
    groups = []
    for number, line in enumerate(content.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#") and not line.startswith("## "):
            continue
        if line.startswith("## "):
            groups.append((line[3:].strip(), []))
            continue
        name, _, url = (part.strip() for part in line.partition("|"))
        if not groups or not name or not re.fullmatch(r"https://(?:[\w-]+\.)*ukn\.edu\.tw/\S*", url):
            raise UpkeepError(f"第 {number} 行要寫成「名稱 | https://…ukn.edu.tw/…」，而且上面要先有「## 分類」")
        groups[-1][1].append((name, url))
    if not groups or any(not rows for _group, rows in groups):
        raise UpkeepError("每個分類底下至少要有一個連結")
    return tuple((group, tuple(rows)) for group, rows in groups)


def _same_shape(sample, value, where, problems):
    """新資料的欄位要和原版一樣，畫面才讀得到。清單只比第一筆原版有的欄位。"""
    if len(problems) >= 5:
        return
    if isinstance(sample, dict):
        if not isinstance(value, dict):
            problems.append(f"{where} 格式不對")
            return
        for key, inner in sample.items():
            if key not in value:
                problems.append(f"{where} 少了「{key}」")
            elif isinstance(inner, (dict, list)) and inner:
                _same_shape(inner, value[key], f"{where}／{key}", problems)
    elif isinstance(sample, list):
        if not isinstance(value, list) or not value:
            problems.append(f"{where} 是空的")
        elif isinstance(sample[0], dict):
            always = set.intersection(*(set(row) for row in sample if isinstance(row, dict)))
            for number, row in enumerate(value, start=1):
                _same_shape({key: None for key in always}, row, f"{where} 第 {number} 筆", problems)


def _check_data(name, content):
    try:
        data = json.loads(content)
    except ValueError as exc:
        return [f"檔案格式不對，第 {getattr(exc, 'lineno', '?')} 行附近讀不出來"]
    problems = []
    _same_shape(json.loads(original("data", name)), data, "檔案", problems)
    source = data.get("source") if isinstance(data, dict) else None
    if isinstance(source, dict):
        year = source.get("school_year")
        if isinstance(year, bool) or not isinstance(year, int) or not 110 <= year <= 199:
            problems.append("source 裡的 school_year 要填民國學年度，例如 117")
        if not str(source.get("pdf_url", "")).startswith("https://"):
            problems.append("source 裡的 pdf_url 要填官方簡章網址")
    return problems or _try_data(name, content)


def _try_data(name, content):
    """用新檔實際算一次畫面與小助手要用的東西；會出錯的檔不給存，不然學生頁會打不開。"""
    from app.services import tcte_2y, technical_bonus, technical_bonus_calc
    try:
        with draft("data", name, content):
            if name == "technical-bonus":
                technical_bonus.row_groups(), technical_bonus.discrepancy_by_row(), technical_bonus.committee_contact_text()
                technical_bonus.answer("乙級證照、全國技能競賽、國際技能競賽可以加幾分")
            elif name == "bonus-relevance":
                for category in technical_bonus_calc.seed()["categories"]:
                    technical_bonus_calc._pages_text(category)
                    if not any(row["category_key"] == category["key"] for row in technical_bonus_calc.seed()["rows"]):
                        return [f"「{category['name']}」底下沒有任何職類"]
            else:
                tcte_2y.source_label(), tcte_2y.quote("school_decides"), tcte_2y.answer("統測什麼時候考")
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, StopIteration) as exc:
        return [f"系統照這個檔算的時候出錯，少了或寫錯：{str(exc)[:80]}"]
    return []


def check(kind, name, content):
    """回傳問題清單，空的就是可以存。"""
    if (kind, name) not in _paths():
        raise LookupError(f"{kind}/{name}")
    limit = MAX_DATA if kind == "data" else MAX_TEXT
    if len(content) > limit:
        return [f"內容太長，上限 {limit:,} 個字"]
    if kind == "skill":
        return _check_skill(name, content)
    if kind == "doc":
        return _check_doc(name, content)
    if kind == "data":
        return _check_data(name, content)
    try:
        if kind == "links":
            parse_links(content)
        else:
            from app.services import prospectus_toc
            prospectus_toc.parse_rules(content)
    except ValueError as exc:
        return [str(exc)]
    return []


def difference(kind, name, content):
    """和現在用的比：[(" " | "-" | "+", 文字)]，只留有改的地方前後兩行。"""
    return _difference(text(kind, name), clean(content))


def compare(kind, name, older, newer):
    """兩個版本互相比（0 是原版）；沒有那一版丟 LookupError。"""
    return _difference(version_text(kind, name, older), version_text(kind, name, newer))


def _difference(before, after):
    import difflib
    rows = []
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=2):
        if line.startswith(("---", "+++")):
            continue
        rows.append(("@", "…") if line.startswith("@@") else (line[:1], line[1:]))
    return rows[1:] if rows and rows[0][0] == "@" else rows


def entries():
    """管理頁的清單：[(分類, [{kind, name, title, active, changed_at}])]。"""
    groups = {kind: [] for kind in KINDS}
    for kind, name in _paths():
        index = _index(kind, name)
        row = next((r for r in index["versions"] if r["no"] == index["active"]), None)
        groups[kind].append({"kind": kind, "name": name, "title": title_of(kind, name, text(kind, name)),
                             "active": index["active"], "at": datetime.fromisoformat(row["at"]) if row else None})
    return [(kind, KINDS[kind][0], rows) for kind, rows in groups.items() if rows]
