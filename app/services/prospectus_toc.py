"""備審目錄照簡章排（2026-12-17 使用者看過四校樣品後決定，並要求不要把各校寫死）。

兩個來源：app/content/portfolio_toc_rules.md（管理員可以在「規則與年度資料」頁改）＋這個校系已核准的簡章資料。
- 一般校系：照評分項目排，每個百分比只出現一次。
- 簡章寫「請依序排列」的：照「繳交資料」的先後排，配分寫在那一項第一次出現的地方。
- 有評分項目排不出來、配分加起來不是 100：回傳 None，用原本的十章，畫面註明是建議目錄。
只決定「哪一章放在哪一項」，不判斷內容好壞，也不用 AI。
"""
import re
from functools import lru_cache

from app.services import upkeep_files

CODES = {"簡歷表": "resume", "求學歷程": "03", "自傳": "04", "讀書計畫": "05", "證照": "06", "競賽": "07", "專題": "08",
         "社團": "09", "幹部": "32", "實習": "31", "服務": "10"}
SPLIT_CHAPTERS = {"31": ("實習經歷", ["internship"]), "32": ("幹部經歷", ["leadership"])}
_SCORING = re.compile(r"(?:書面資料|備審資料|書審資料)?(?:審查|評審)?評(?:分|審)標準")
_FORM = re.compile(r"「[^」]*表|指定表格|推薦函")
SUGGESTED = "這是建議目錄：這所學校的簡章沒有可以直接照排的項目，請自己再對一次簡章。"


# ---------- 規則檔 ----------

@lru_cache(maxsize=4)
def parse_rules(content):
    """規則檔 → {"words": {代碼: (先找, 再找)}, "other": [...], "ordered": [...]}；不合格丟 ValueError。"""
    words = {}
    for name, first, second in re.findall(r"^\| *([^|\n]+?) *\| *([^|\n]*?) *\| *([^|\n]*?) *\|$", content, re.M):
        if name in CODES:
            split = [[word.strip() for word in cell.split("、") if word.strip()] for cell in (first, second)]
            if not split[0]:
                raise ValueError(f"「{name}」那一列的「先找這些字」不能空白")
            words[CODES[name]] = tuple(split)
    missing = [name for name, code in CODES.items() if code not in words]
    if missing:
        raise ValueError(f"「資料放到哪一項」的表少了：{'、'.join(missing)}")
    rules = {"words": words}
    for key, title in (("other", "其他項"), ("ordered", "要照繳交順序")):
        found = re.search(rf"^## {title}\n+[^\n]*：(.+)$", content, re.M)
        rules[key] = [word.strip() for word in found[1].split("、") if word.strip()] if found else []
        if not rules[key]:
            raise ValueError(f"「## {title}」那一段要用「：」接著寫出字詞")
    return rules


def rules():
    return parse_rules(upkeep_files.text("toc", "portfolio_toc_rules"))


# ---------- 讀這個校系的簡章 ----------

def _notes(program):
    return [str(note.get("text") or "") for note in (getattr(program, "highlights", None) or [])
            if isinstance(note, dict) and not note.get("pending")]


def _submit(program):
    """「繳交資料：…」那一行，去掉後面重複抄的評分標準；分成「必繳」「選繳」兩行的就接起來。"""
    notes = _notes(program)
    line = next((text for text in notes if text.startswith("繳交資料")), "")
    if not line:
        parts = [re.sub(r"^(?:必繳|選繳)[：:]", "", text) for text in notes if re.match(r"(?:必繳|選繳)[：:]", text)]
        line = re.sub(r"。\s*(?=\d{1,2}\.)", "；", "；".join(parts))      # 「…（1000字內）。3.讀書計畫」是兩項
    return _SCORING.split(re.sub(r"^繳交資料[：:]", "", line))[0]


def _segments(submit):
    """用「；」「。」切開，括號裡的不切。"""
    parts, depth, current = [], 0, ""
    for char in submit:
        depth += (char in "（(「") - (char in "）)」")
        if char in "；。" and depth <= 0:
            parts.append(current)
            current = ""
        else:
            current += char
    merged = []
    for part in (text.strip() for text in [*parts, current]):
        if part[:1] in "（(" and merged:      # 「專題成果。（資訊專題為主）」的括號是前一項的說明
            merged[-1] += part
        elif part:
            merged.append(part)
    return merged


def _short(text):
    text = re.sub(r"^(?:\d{1,2}\.)?(?:經學校核章之)?", "", text.strip())
    return re.split(r"[：:（(〔，,]", text)[0].strip()[:40] or text[:40]


def _segment_of(name, segments):
    """繳交資料裡說明這個評分項目的那一段。"""
    for part in segments:
        label = _short(part)
        if part.startswith(name) or len(label) >= 3 and label in name:
            return part
    return ""


def _find(words, text):
    """最早出現的位置；沒有就 None。"""
    places = [text.find(word) for word in words if word in text]
    return min(places) if places else None


# ---------- 排 ----------

def _assign(rows, words, submit, is_other):
    """每一種資料放到哪一項：{代碼: (第幾項, 項內順序)}。rows：[{"texts": (名稱, 要求說明, 繳交說明), "weight", "keys"}]。"""
    from app.services.gap_service import CHAPTERS
    keys = {code: set(names) for code, _title, names in CHAPTERS}
    keys.update({code: set(names) for code, (_title, names) in SPLIT_CHAPTERS.items()}, **{"09": {"activity"}})
    placed = {}
    for code in words:
        if code == "resume":
            continue
        choices = []
        for index, row in enumerate(rows):
            mapped = bool(keys[code] & row["keys"])      # 人工對過的分類：同樣寫到這種資料時，優先放這一項
            for level, source in ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)):
                place = _find(words[code][level], row["texts"][source])
                if place is not None:
                    choices.append(((level, not mapped, source), -row["weight"], index, (source, place)))
                    break
            else:
                if code not in ("04", "05") and mapped:       # 沒寫到字，但人工對好了分類
                    choices.append(((2, False, 0), -row["weight"], index, (3, 0)))
        if choices:
            best = min(choices)
            placed[code] = (best[2], best[3])
    for code, partner in (("05", "04"), ("32", "09"), ("09", "32")):          # 讀書計畫跟著自傳、幹部跟著社團
        if code not in placed and partner in placed and (code != "05" or _find(words["05"][0], submit) is not None):
            placed[code] = (placed[partner][0], (*placed[partner][1], 1))
    others = [index for index in range(len(rows)) if is_other(index)]
    # 簡章要繳、但沒寫算在哪一項：放配分最高的一項（純成績、純自傳的項目不算）
    plain = {index for index in range(len(rows))
             if {code for code, (where, _place) in placed.items() if where == index} <= {"03", "04", "05"}} - set(others)
    heavy = sorted(set(range(len(rows))) - plain, key=lambda index: (-rows[index]["weight"], index not in others))
    for order, code in enumerate(words):
        if code in placed or code in ("resume", "03", "04", "05"):
            continue
        if heavy and _find(words[code][0], submit) is not None:
            placed[code] = (heavy[0], (4, order))
        elif others:
            placed[code] = (others[-1], (5, order))
    return placed


def _codes_in(index, placed):
    codes = sorted((code for code, (where, _place) in placed.items() if where == index), key=lambda code: placed[code][1])
    if "04" in codes and "05" in codes:
        codes.remove("05")
        codes.insert(codes.index("04") + 1, "05")
    if "09" in codes and "10" in codes and codes.index("10") < codes.index("09"):      # 都是從「活動」找到的：社團在前
        codes.remove("10")
        codes.insert(codes.index("09") + 1, "10")
    if "09" in codes and "32" in codes:       # 同一項就合成「社團與幹部經歷」一章
        codes.remove("32")
    return codes


def plan(program):
    """[{"no", "title", "share", "codes", "form"}]；排不出來回 None。"""
    items = [item for item in program.items if item.weight_percent]
    if sum(item.weight_percent for item in items) != 100:
        return None
    rule = rules()
    words, submit = rule["words"], _submit(program)
    segments = _segments(submit)
    rows = []
    for item in items:
        name = re.sub(r"\s", "", item.source_item_name or "")
        rows.append({"title": _short(name), "weight": item.weight_percent, "keys": set(item.category_keys or ()),
                     "texts": (name, getattr(item, "requirement", None) or "", _segment_of(_short(name), segments))})
    placed = _assign(rows, words, submit, lambda index: _find(rule["other"], rows[index]["title"]) is not None)
    by_item = [_codes_in(index, placed) for index in range(len(rows))]
    if not all(by_item):
        return None
    if len(segments) > 1 and _find(rule["ordered"], "　".join(_notes(program))) is not None:
        ordered = _by_submission(rows, by_item, placed, segments, words, rule["other"])
        if ordered:
            return ordered
    return [{"no": index + 1, "title": row["title"], "share": f"{row['weight']}%", "codes": by_item[index], "form": False,
             "item": index} for index, row in enumerate(rows)]


def _by_submission(rows, by_item, placed, segments, words, other_words):
    """照繳交資料的先後。每一種資料放在第一個提到它的那一段；配分跟著資料原本的評分項目。"""
    groups, left = [], [code for codes in by_item for code in codes]
    item_of = {code: index for index, codes in enumerate(by_item) for code in codes}
    if "09" in left and "32" not in left and any(      # 簡章把社團、幹部分開列：各自一章（北商會計資訊）
            _find(words["32"][0], part) is not None and _find(words["09"][0], part) is None for part in segments):
        left.append("32")
        item_of["32"] = item_of["09"]
    for part in segments:
        form = _FORM.search(part) is not None
        found = [] if form else sorted((place, code) for code in left if (place := _find(words[code][0], part)) is not None)
        codes = [code for _place, code in found]
        if "resume" not in {code for group in groups for code in group["codes"]} and not form and _find(words["resume"][0], part) is not None:
            codes.insert(0, "resume")
        if "04" in codes and "05" in left and "05" not in codes and not any(_find(words["05"][0], text) is not None for text in segments):
            left.remove("05")                  # 簡章沒要求讀書計畫：變成選放
        left = [code for code in left if code not in codes]
        groups.append({"title": "學校指定表件" if form else _short(part), "codes": codes, "form": form})
    others = [group for group in groups if not group["form"] and _find(other_words, group["title"]) is not None]
    if left:
        if not others:
            return None
        others[-1]["codes"] += left
    for number, group in enumerate(groups, start=1):
        group["no"] = number
        known = [item_of[code] for code in group["codes"] if code in item_of]
        named = [index for index, row in enumerate(rows) if _find(other_words, row["title"]) is not None]
        group["item"] = named[-1] if group in others and named else known[0] if known else None
        if group["item"] is None and not group["form"]:      # 系統沒有這種資料（例：在校歷年獎懲紀錄）：留位置，提醒學生自己附
            group["item"] = next((index for index, row in enumerate(rows) if group["title"] in row["texts"][1]), None)
    if any(group["item"] is None and not group["form"] for group in groups) or {g["item"] for g in groups} - {None} != set(range(len(rows))):
        return None
    for group in groups:
        same = [other["no"] for other in groups if other["item"] == group["item"] and other is not group]
        if group["item"] is None:
            group["share"] = ""
        elif same and min(same) < group["no"]:
            group["share"] = f"和第 {min(same)} 項合計"
        else:
            row = rows[group["item"]]
            group["share"] = (f"{row['weight']}%" if row["title"] == group["title"] else f"{row['title']} {row['weight']}%") + (
                f"，和第 {'、'.join(map(str, same))} 項合計" if same else "")
    return groups


# ---------- 給目錄、預覽、Word 用 ----------

def arrange(program, chapters):
    """把原本的章節換成照簡章排的；排不出來就原樣回傳。每章多 no（2-1）與 group（第幾項）。"""
    groups = plan(program)
    if groups is None:
        return chapters
    by_code, other_words = {chapter["code"]: chapter for chapter in chapters}, rules()["other"]
    items = [item for item in program.items if item.weight_percent]
    used, result, everything = set(), [], {code for group in groups for code in group["codes"]}
    for group in groups:
        item = items[group["item"]] if group["item"] is not None else None
        # 準備度頁的目錄沒有簡歷表
        for position, code in enumerate([c for c in group["codes"] if c in by_code or c in SPLIT_CHAPTERS], start=1):
            if code in SPLIT_CHAPTERS:
                title, names = SPLIT_CHAPTERS[code]
                chapter = {"code": code, "title": title, "keys": names}
            else:
                chapter = dict(by_code[code])
                if code == "08" and "31" in everything:
                    chapter["keys"] = ["project"]
                if code == "09" and "32" in everything:
                    chapter.update(title="社團經歷", keys=["activity"])
                if code == "10" and _find(other_words, group["title"]) is None:
                    chapter["title"] = "志工服務經歷"      # 放在「活動參與」底下時，不叫「其他有利審查資料」
            used.add(code)
            result.append({**chapter, "weight": item.weight_percent if item else 0, "listed": True,
                           "weight_item": _short(item.source_item_name) if item else "",
                           "no": f"{group['no']}-{position}", "group": group["no"]})
    extra = [{**chapter, "weight": 0, "weight_item": "", "listed": False, "no": "", "group": None}
             for chapter in chapters if chapter["code"] not in used]
    front = [chapter for chapter in extra if chapter["code"] in ("resume", "01", "02")]
    return front + result + [chapter for chapter in extra if chapter not in front]


NUMBERS = "零一二三四五六七八九十"


def renumber(chapters):
    """拿掉沒有資料的章節後，同一項底下重新從 1 編號（2-1、2-3 → 2-1、2-2），印出來才不會像少了一章。"""
    count, result = {}, []
    for chapter in chapters:
        group = chapter.get("group")
        if group is None:
            result.append(chapter)
            continue
        count[group] = count.get(group, 0) + 1
        result.append({**chapter, "no": f"{group}-{count[group]}"})
    return result


def group_text(group):
    """「二、活動參與　40%」"""
    number = NUMBERS[group["no"]] if group["no"] <= 10 else str(group["no"])
    return f"{number}、{group['title']}" + (f"　{group['share']}" if group["share"] else "")


def outline(program, chapters):
    """目錄要印的樣子：[{"no", "title", "share", "form", "chapters"}]；沒有 no 的是簡歷表和選放。排不出來回 None。"""
    groups = plan(program)
    if groups is None:
        return None
    front = [c for c in chapters if c.get("group") is None and c["code"] in ("resume", "01", "02")]
    back = [c for c in chapters if c.get("group") is None and c not in front]
    rows = [{"no": None, "title": "", "share": "", "form": False, "chapters": front}] if front else []
    rows += [{**group, "chapters": [c for c in chapters if c.get("group") == group["no"]]} for group in groups]
    return rows + ([{"no": None, "title": "", "share": "", "form": False, "chapters": back}] if back else [])


def limits(program):
    """簡章的頁數、字數限制：[(說明, 頁數或 None)]。"""
    text, found = "　".join(_notes(program)), []
    pages = re.search(r"(\d{1,3})\s*頁為限", text)
    if pages:
        found.append((f"簡章規定整份以 {pages[1]} 頁為限，印出前請看最後一頁的頁碼。", int(pages[1])))
    words = re.search(r"(讀書計畫|自傳)[：:（(][^；。]{0,12}?([\d,]{3,6})\s*個?字(?:之|以)?內", text)
    if words:
        found.append((f"簡章寫{words[1]}以 {words[2]} 字以內為原則。", None))
    return found
