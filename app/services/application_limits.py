"""各校報名限制：同一所學校最多能報幾個系、要不要有當年度的二技統測成績（2026-12-20）。

- 規定內容在 app/content/application_limits.json，每一條都有簡章原文、頁碼、截圖；由 scripts/build_application_limits.py
  從簡章抄出來，不是手打的。要加一條：到那支程式的 RULES 加一行再執行。
- 管理員按「一鍵更新」時，scan() 用固定句型在新簡章裡找同樣的句子，不用 AI。自動找到的只給學生看原文，
  標明還沒有人核對，也不拿來判斷有沒有超過。
- notes 是簡章沒有寫最多幾系、但寫了怎麼報的規定（例如北商進修部：2 系以上要分開報名繳費），只顯示、不算超過。
- 只提醒、不擋：志願序是學生的規劃，不等於報名（指導老師：不能限制學生的選擇）。
"""
import json
import re
import unicodedata
from pathlib import Path

LIMITS_FILE = Path(__file__).resolve().parents[1] / "content" / "application_limits.json"
CHANNEL_NAMES = {"day": "二技日間部", "night": "二技進修部", "transfer": "轉學考"}
_cache = {"key": None, "data": {}}


def _load():
    try:
        stat = LIMITS_FILE.stat()
        key = (str(LIMITS_FILE), stat.st_mtime_ns, stat.st_size)
        if _cache["key"] != key:
            _cache.update(key=key, data=json.loads(LIMITS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return _cache["data"]


def channel(program):
    from app.services.admission_forms_agent import channel_of
    name = channel_of(program)
    return "transfer" if name.endswith("transfer") else name


# ---------- 查一個校系的規定 ----------

def _matches(rule, program):
    if rule["year"] != program.admission_year or rule["school"] != program.school_name or channel(program) not in rule["channels"]:
        return False
    if "transfer" in rule["channels"]:
        # 同一所學校寒假、暑假、進修學士班的轉學簡章規定不一定相同，要同一本簡章才算
        from app.services.admission_forms_agent import brochure_url
        if (brochure_url(program) or "").split("#")[0] not in rule["urls"]:
            return False
    name = unicodedata.normalize("NFKC", program.department_name or "")
    if rule.get("only"):
        return any(name.startswith(word) for word in rule["only"])
    return not any(name.startswith(word) for word in rule.get("except") or ())


def _source(rule):
    """給畫面用的出處：第幾頁、原文、截圖。"""
    return {"quote": rule["quote"], "page": rule["page"], "link": f"{rule['urls'][0]}#page={rule['page']}" if rule.get("urls") else "",
            "image": rule.get("image"), "generated": bool(rule.get("generated"))}


def _limit_text(rule):
    where = rule.get("scope") or f"這所學校的{'、'.join(CHANNEL_NAMES[name] for name in rule['channels'])}"
    return f"{where}，一個人最多{'填' if rule['unit'] == '志願' else '報'} {rule['max']} 個{rule['unit']}。"


# 功能 S-45、S-57｜共用程式
def checked(program):
    """這個校系有沒有人工核對過的規定；有的話一鍵更新不用再找。"""
    return any(row["checked"] for row in for_program(program))


# 功能 S-45、S-57｜共用程式
def for_program(program):
    """這個校系的報名限制：[{"kind", "text", "quote", "page", "link", "image", "checked"}]；沒有資料回傳空串列。

    沒有資料不代表沒有限制，畫面不可以寫成「沒有限制」。"""
    if program is None:
        return []
    data, found = _load(), []
    if channel(program) == "skill":
        rule = (data.get("skill") or {}).get(str(program.admission_year))
        if rule:
            found.append({"kind": "limit", "checked": True, **_source(rule),
                          "text": f"技優甄審全部學校合計，一個人最多報 {rule['max']} 個校系。"})
            if program.school_name in rule["one_only"]["schools"]:
                found.append({"kind": "limit", "checked": True, **_source({**rule["one_only"], "urls": rule["urls"]}),
                              "text": "這所學校的技優甄審，一個人只能報 1 個校系。"})
        return found or _generated(program)
    for rule in data.get("exams") or ():
        if _matches(rule, program):
            found.append({"kind": "exam", "checked": True, "text": rule["text"], **_source(rule)})
    for rule in data.get("limits") or ():
        if _matches(rule, program):
            found.append({"kind": "limit", "checked": True, "text": _limit_text(rule), **_source(rule)})
    # 沒有上限、但規定了怎麼報（例如每系分開報名繳費）；只給學生看，over_limit() 不算
    for rule in data.get("notes") or ():
        if _matches(rule, program):
            found.append({"kind": "limit", "checked": True, "text": rule["text"], **_source(rule)})
    return found or _generated(program)


# 功能 C-06｜共用程式
def for_school(school, channels, year):
    """小助手用：不看校系有沒有匯進來，直接查這所學校這幾個管道的規定。格式同 for_program()。"""
    data, found = _load(), []
    for kind in ("limits", "notes"):
        for rule in data.get(kind) or ():
            if rule["school"] == school and rule["year"] == year and set(rule["channels"]) & set(channels):
                found.append({"kind": "limit", "checked": True, "text": rule["text"] if kind == "notes" else _limit_text(rule), **_source(rule)})
    rule = (data.get("skill") or {}).get(str(year))
    if rule and "skill" in channels:
        found.append({"kind": "limit", "checked": True, **_source(rule), "text": f"技優甄審全部學校合計，一個人最多報 {rule['max']} 個校系。"})
        if school in rule["one_only"]["schools"]:
            found.append({"kind": "limit", "checked": True, **_source({**rule["one_only"], "urls": rule["urls"]}),
                          "text": "這所學校的技優甄審，一個人只能報 1 個校系。"})
    return found


def _generated(program):
    """一鍵更新自動找到的原文。"""
    from app.services import prospectus_pages
    from app.services.admission_forms_agent import brochure_url
    entry = prospectus_pages.limits(program.admission_year).get(brochure_url(program) or "") or {}
    texts = {"limit": "簡章有寫最多能報幾個系，請看原文。", "exam": "簡章提到要參加二技統測，請看原文是哪些系要。"}
    return [{"kind": row["kind"], "checked": False, "text": texts[row["kind"]],
             **_source({**row, "urls": [entry.get("pdf_url") or ""], "generated": True})} for row in entry.get("found") or ()]


def already_read(url, year):
    """這本簡章已經讀過、核對過，一鍵更新不用再做。"""
    return f"{url}|{year}" in (_load().get("read") or ())


# ---------- 志願序有沒有超過 ----------

def over_limit(programs):
    """志願序裡同一所學校選太多系：[{"school", "max", "count", "unit", "names", "text"}]。"""
    data, groups = _load(), {}
    for program in programs:
        if channel(program) == "skill":
            rule = (data.get("skill") or {}).get(str(program.admission_year))
            if rule and program.school_name in rule["one_only"]["schools"]:
                key = ("skill", program.admission_year, program.school_name)
                groups.setdefault(key, ({"max": 1, "unit": "系", "scope": "技優甄審"}, []))[1].append(program)
            continue
        for index, rule in enumerate(data.get("limits") or ()):
            if _matches(rule, program):
                groups.setdefault(("rule", index), (rule, []))[1].append(program)
    result = []
    for rule, chosen in groups.values():
        if len(chosen) > rule["max"]:
            school = chosen[0].school_name
            where = rule.get("scope") or "、".join(CHANNEL_NAMES[name] for name in rule["channels"])
            result.append({"school": school, "max": rule["max"], "unit": rule["unit"], "count": len(chosen),
                           "names": [program.department_name for program in chosen],
                           "text": f"{school}（{where}）簡章規定最多{'填' if rule['unit'] == '志願' else '報'} {rule['max']} 個{rule['unit']}，"
                                   f"你的志願序放了 {len(chosen)} 個。真正報名前要先選好留下哪{'一個' if rule['max'] == 1 else '幾個'}。"})
    return result


# ---------- 在新簡章裡找（不用 AI） ----------

_NUMBER = "[1-6一二兩三四五六]"
_UNIT = r"(?:個)?(?:招生)?(?:系|校系|學系|系所|系組|科系|志願|學程|班別)"
_WHO = r"(?:考生|甄選生|本校|報名|報考|選填|可填|每人|學生)"
_LIMIT = re.compile(rf"[^。;]{{0,30}}{_WHO}[^。;]{{0,22}}?(?:最多|至多|上限為|限|僅能|只能|僅可|擇)[^。;]{{0,14}}?{_NUMBER}{_UNIT}[^。;]{{0,24}}"
                    rf"|[^。;]{{0,20}}(?:報考|報名|志願)[^。;]{{0,16}}以[^。;]{{0,10}}?{_NUMBER}{_UNIT}(?:組|\(組\))?為限")
_EXAM = re.compile(r"[^。;]{0,40}(?:須|應|需|已)(?:先)?參加[「『(]?[0-9]{3}學年度[^。;]{0,24}(?:統一入學測驗|統測)[^。;]{0,50}")
# 這些句子也有「限一系」的字，但講的是繳費、寄件、報到、加分，不是最多能報幾個系
_NOT_LIMIT = re.compile(r"減免|優待|免繳|免報名費|報到|分發錄取|帳號|封袋|資料袋|報名表僅|郵寄|同等學力|轉入|加分|補發|複查|正取|備取|錄取一|應試|應考|放棄")


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def scan(pages):
    """pages 是每頁文字。回傳 [{"kind", "page", "quote"}]，每種最多一條；找不到就是空的。"""
    found = {}
    for number, page in enumerate(pages, start=1):
        text = norm(page)
        for kind, pattern in (("limit", _LIMIT), ("exam", _EXAM)):
            if kind in found:
                continue
            for match in pattern.finditer(text):
                quote = match.group().strip(",:()")
                if kind == "limit" and _NOT_LIMIT.search(quote) or "未參加" in quote:
                    continue
                found[kind] = {"kind": kind, "page": number, "quote": quote}
                break
    return [found[kind] for kind in ("exam", "limit") if kind in found]
