"""用本機免費 AI（Ollama）補「有簡章、但還沒有評分項目」的校系。

本機的模型小，整本簡章讀不完，所以程式先挑出寫著計分方式的一到三頁，AI 只抄原文的數字，
換算、核對、找頁碼都由程式做。對不上原文就留空白，不猜。
實測（2026-12-13）：萬能科大寫「學業最高 100 分、書面最高 200 分」，叫 AI 自己換算會編出 50／50，所以只讓它抄。
"""
import re
import unicodedata

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem
from app.services import admission_channel_agents as channels, agent_skills
from app.services import admission_forms_agent as forms
from app.services.gemini_client import AIUnavailable

UNSURE = "各項各佔幾分系統讀不準"       # channels._whole_review 留下的記號：讀到更準的就換掉
TOTAL = "total"        # highlights 裡「總成績怎麼算」那一筆的記號
MAX_TEXT = 9000
_EXTRA = re.compile(r"加分|特種|特殊身分|原住民|退伍")      # 加分優待不是評分項目
# 看文件就能評的項目。名稱對不上的（術科、主修、民法總則、總成績），不是考科就是 AI 看錯，不能算進書面審查。
_REVIEW = re.compile(r"審查|書審|備審|資料|歷年|成績單|學業|在校|自傳|讀書計|學習計|證照|經歷|專業能力|佐證|作品集|年資|修課|自行辦理")
_SHARE = re.compile(r"(?:書面|審查|備審|在校|學業|成績|面試|筆試)(?:(?!加分|增加|優待|特種)[^%]){0,20}?\d{1,3}%")
_KEYS = (("grades", r"學業|在校|歷年成績|成績單"), ("autobiography", r"自傳|讀書計[畫劃]|學習計[畫劃]"), ("credential", r"證照|技術士|檢定"),
         ("competition", r"競賽|獲獎"), ("project", r"專題|作品|成果報告"), ("activity", r"社團|活動"), ("leadership", r"幹部"))
SCHEMA = {"type": "OBJECT", "properties": {"groups": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
    "departments": {"type": "ARRAY", "items": {"type": "STRING"}},
    "items": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "name": {"type": "STRING"}, "number": {"type": "INTEGER"}, "unit": {"type": "STRING", "enum": ["%", "分", "倍"]}},
        "required": ["name", "number", "unit"]}}}, "required": ["departments", "items"]}}}, "required": ["groups"]}


# 加權倍數：微積分[2]、中國通史*1、術科×1、國文x1、英文1倍
_TIMES = re.compile(r"\[\d(?:\.\d+)?\]|(?<=[\u4e00-\u9fff)）])[*×xX]\d(?![\d%])|\d倍")


def _flat(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def _score(page):
    text = _flat(page)
    return (3 * len(_SHARE.findall(text)) + 2 * bool(re.search(r"成績計算|計分方式|評分項目|評分標準|甄試項目|總成績", text))
            + 2 * len(re.findall(r"占總成績|佔總成績|配分", text)))


def pick_pages(pages, name):
    """寫著這個科系又有計分方式的頁（最多兩頁）；沒有的話用全校共用的計分頁（最多三頁）。"""
    own = channels._core_name(name)
    scores = {number: _score(page) for number, page in enumerate(pages, 1)}
    mine = [n for n, page in enumerate(pages, 1) if own in forms._norm(page) and (_SHARE.search(_flat(page)) or len(_TIMES.findall(_flat(page))) > 1)]
    chosen = sorted(mine, key=lambda n: -scores[n])[:2] or sorted((n for n in scores if scores[n] > 1), key=lambda n: -scores[n])[:3]
    return tuple(sorted(chosen))


def prompt(school, label, names, pages, numbers):
    text = "\n".join(f"【第 {n} 頁】{' '.join(pages[n - 1].split())}" for n in numbers)[:MAX_TEXT]
    return (f"以下是{school} {label}招生簡章的幾頁。要查的科系：{'、'.join(names)}。\n"
            f"請列出每個科系的「總成績」由哪幾項組成、各佔多少。只照{label}的規定，不要拿別的學制的。"
            "數字照抄，不要自己換算。科系名稱照我給的寫，算法相同的放同一組。\n"
            + agent_skills.instructions("read-total-scoring") + "\n\n簡章內容：\n" + text)


def _spread(numbers):
    """換成加起來剛好 100 的整數。"""
    total = sum(numbers)
    shares = [number * 100 // total for number in numbers]
    for index in sorted(range(len(numbers)), key=lambda n: -(numbers[n] * 100 % total))[:100 - sum(shares)]:
        shares[index] += 1
    return shares


def _scope(name, others, text):
    """這一頁要用哪個名稱找這個系的段落。回傳 (名稱, 別的系, 是否一定要在自己那段)；None＝這頁寫的是同系的別組。

    同一個系分 A 組、B 組時，主幹名稱一樣，要用完整名稱分段。
    實測（2026-12-14）：輔英護理系 B 組（自傳 70%、其他 30%）被 AI 答成 A 組的「統測 100%」，舊規則沒擋住。
    """
    own = channels._core_name(name)
    rivals = {channels._core_name(other) for other in others} - {own}
    exact = _flat(re.sub(r"[()（）\-－]", "", name))
    groups = {_flat(re.sub(r"[()（）\-－]", "", other)) for other in others if channels._core_name(other) == own} - {exact}
    if not groups:
        return own, rivals, False
    if exact in text:
        return exact, rivals | groups, True
    if any(group in text for group in groups):
        return None
    return own, rivals, False


def _verified(raw_items, pages, numbers, name, others, school=None, home=None):
    """回原文核對：每一項和它的數字都要寫在同一頁。回傳 (項目, 在頁面上的位置, 頁碼, 那一頁的文字)；對不上回傳 None。

    school：聯合簡章才給，那一頁要寫著這所學校。
    """
    rows = [{"name": str(row.get("name") or "").strip()[:100], "number": row.get("number"), "unit": row.get("unit")}
            for row in raw_items or [] if isinstance(row, dict) and not _EXTRA.search(str(row.get("name") or ""))]
    if not rows or any(not row["name"] or not isinstance(row["number"], int) or row["number"] < 1 for row in rows):
        return None
    units = {row["unit"] for row in rows}
    if len(units) != 1 or len({forms._norm(row["name"]) for row in rows}) != len(rows):
        return None
    points, times = units == {"分"}, units == {"倍"}
    # 「資料審查 200 分」底下再分「歷年成績 100、其他資料 100」：上一層是合計，不是另一項（實測：中臺視光系）
    parent = next((row for row in rows if points and len(rows) >= 3 and row["number"] * 2 == sum(other["number"] for other in rows)), None)
    rows = [row for row in rows if row is not parent]
    if units == {"%"} and sum(row["number"] for row in rows) != 100 or points and len(rows) < 2:
        return None
    if units == {"%"} and len(rows) == 1 and not re.search(r"統一入學測驗|統測|筆試|面試|口試|術科|審查|書審|備審|甄試|實作", rows[0]["name"]):
        return None     # 只有一項 100% 時，那一項要是大項。實測：龍華電機「書面審查資料 100%」被答成底下的小項「自傳 100%」
    own = channels._core_name(name)
    rivals = {channels._core_name(other) for other in others} - {own}
    for number in numbers:
        text, norm = _flat(pages[number - 1]), forms._norm(pages[number - 1])
        scope = _scope(name, others, re.sub(r"[()（）\-－]", "", text))
        if not scope:
            continue
        own, rivals, strict = scope
        text = re.sub(r"[()（）\-－]", "", text) if strict else text
        named = set(re.findall(r"([\u4e00-\u9fff]{2}大學)" + re.escape(own), text))
        if home and named and not any(found in home for found in named):
            continue        # 聯合簡章：這一頁寫的是別校同名的系（實測：中正歷史系對到中興歷史系）
        if times:       # 倍數都是 1、2，整頁比對等於沒比，一定要在這個科系自己的段落裡
            spots = _times_spots(text, own, rivals, rows)
            if spots:
                return rows, spots, number, text
            continue
        alone = norm
        for longer in (rival for rival in rivals if own in rival):      # 「音樂學系」不能對到「應用音樂學系」那一頁（實測：南藝大）
            alone = alone.replace(longer, "\n")
        if not strict and own not in alone and any(rival in norm for rival in rivals) or school and forms._norm(school) not in norm:
            continue
        if points and _SHARE.search(text):      # 這一頁有寫百分比，就不能拿滿分幾分來換算
            continue
        total = sum(row["number"] for row in rows)
        if points and not parent and len({row["number"] for row in rows}) == 1 and not re.search(rf"(?:總分|總成績|滿分)\D{{0,8}}{total}分", text):
            continue        # 每項都只寫「滿分 100 分」，不代表各佔一半
        spots = [_spot(text, row, points) for row in rows]
        if strict or any(_several(pages, row) for row in rows):      # 有好幾種算法、或同系分組：要緊接在這個科系後面寫的才算
            spots = _spots_after(text, own, rivals, rows, points)
        elif units == {"%"} and _own_shares(text, own, rivals):     # 這一系自己那一段就寫了百分比，數字要在那一段裡
            spots = _spots_after(text, own, rivals, rows, points)
        if any(spot is None for spot in spots):
            spots = _leading_shares(text, name, own, rivals, rows) if units == {"%"} else None
        if not spots or any(spot is None for spot in spots):
            continue
        return rows, spots, number, text
    return None


def total_note(raw_items, pages, numbers, name, others, school=None, home=None):
    """總成績怎麼算，照抄簡章：筆試、面試、書面審查各佔多少都列，不換算（2026-12-14 使用者）。回傳要存進 highlights 的一筆。"""
    found = _verified(raw_items, pages, numbers, name, others, school, home)
    if not found:
        return None
    rows, spots, number, _ = found
    parts = [{"name": row["name"], "share": f"{row['number']}{' 分' if row['unit'] == '分' else '%'}" if row["unit"] != "倍" else f"×{row['number']}"}
             for _, row in sorted(zip(spots, rows), key=lambda pair: pair[0])]
    return {"kind": TOTAL, "text": "總成績：" + "、".join(f"{part['name']} {part['share']}" for part in parts),
            "page": f"第{number}頁", "parts": parts, "pending": True}


_EXAM = re.compile(channels._NOT_PAPER.pattern + r"|主修|視奏|實作|考科|考試科目|演奏|演唱|甄試當天")


def paper_only_note(pages, numbers, name, others):
    """這個科系自己的那一頁沒有筆試、面試，百分比加起來剛好 100：總成績就是書面審查，程式就能確定，不用問 AI。

    實測彰化師大數學系：成績單 50%、自傳和讀書計畫 50%，AI 卻回「資料審查 100 分」，對不上而留空。
    """
    own = channels._core_name(name)
    rivals = {channels._core_name(other) for other in others} - {own}
    for number in numbers:
        text, norm = _flat(pages[number - 1]), forms._norm(pages[number - 1])
        if own not in norm or any(rival in norm for rival in rivals) or _EXAM.search(text) or not re.search(r"審查|書審|備審", text):
            continue
        if (_scope(name, others, re.sub(r"[()（）\-－]", "", text)) or (0, 0, True))[2] and re.search(r"統一入學測驗|統測", text):
            continue        # 同系分組又提到統測：有的組用統測、有的組用書審，不猜（實測：輔英護理 A、B 組）
        if _EXTRA.search(text) and re.search(r"加分", text):
            continue
        shares = [int(figure) for figure in re.findall(r"(?<!\d)(\d{1,3})%", text)]
        if shares and sum(share for share in shares if share != 100) in (0, 100):
            return {"kind": TOTAL, "text": "總成績：書面審查 100%（沒有筆試、面試）", "page": f"第{number}頁",
                    "parts": [{"name": "書面審查", "share": "100%"}], "pending": True}
    return None


def total_of(program, approved_only=True):
    """校系的「總成績怎麼算」；還沒核准的不給學生看。"""
    note = next((h for h in program.highlights or [] if isinstance(h, dict) and h.get("kind") == TOTAL), None)
    return note if note and not (approved_only and note.get("pending")) else None


def approve_total(program):
    """管理員核准校系時，總成績算法一起生效。"""
    note = total_of(program, False)
    if note and note.get("pending"):
        keep_total(program, {key: value for key, value in note.items() if key != "pending"})


def keep_total(program, note):
    """存一筆總成績算法，換掉舊的；其他重點不動。"""
    program.highlights = [h for h in program.highlights or [] if h.get("kind") != TOTAL] + ([note] if note else []) or None


def check(raw_items, pages, numbers, name, others, school=None, home=None):
    """書面審查裡面各項佔多少。回傳 (評分項目, 真正的頁碼)；對不上、或只考試不看書審的回傳 ([], None)。"""
    found = _verified(raw_items, pages, numbers, name, others, school, home)
    if not found:
        return [], None
    rows, spots, number, text = found
    own = channels._core_name(name)
    rivals = {channels._core_name(other) for other in others} - {own}
    paper = [(row, spot) for row, spot in zip(rows, spots) if not channels._NOT_PAPER.search(row["name"])]
    if any("審查" in row["name"] for row, _ in paper):
        paper = [(row, spot) for row, spot in paper if _REVIEW.search(_flat(row["name"]))]
    if not paper or not all(_REVIEW.search(_flat(row["name"])) for row, _ in paper):
        return [], None
    if rows[0]["unit"] == "倍" and len(paper) > 1:
        return [], None
    ends = sorted(spots)
    items = []
    for (row, spot), share in zip(paper, _spread([row["number"] for row, _ in paper])):
        after = next((end for end in ends if end > spot), len(text))
        quote = text[spot:min(after, spot + 180)]
        others_at = [found.start() for rival in rivals if rival not in own for found in [re.search(re.escape(rival), quote)] if found]
        if others_at:       # 後面接著別的科系，那一段不是這一系的規定（實測：北商轉學考的表格）
            quote = quote[:min(others_at)] if min(others_at) >= 40 else "要繳的資料請看簡章這一頁的表"
        if len(paper) == 1 and re.search(r"(?<!\d)2[.、]", quote) and "審查" not in row["name"]:
            row["name"] = "書面審查"       # 好幾種文件合起來算 100%，不是只看第一項
        keys = [key for key, words in _KEYS if re.search(words, quote)]
        items.append({"name": row["name"], "weight": share, "requirement": quote, "categories": keys})
    return items, number


def _spot(text, row, points):
    """這一項和它的數字要寫在一起（數字在名稱後面 60 個字內，或緊接在前面）；回傳位置。"""
    name = _flat(row["name"])
    figure = rf"(?<!\d)(?<!\d\.){row['number']}" + (r"(?!\d|%)" if points else "%")
    for size in (len(name), 4):
        for found in re.finditer(re.escape(name[:size]), text):
            if re.search(figure, text[found.end():found.end() + 60]) or re.search(figure + r".{0,3}$", text[max(0, found.start() - 12):found.start()]):
                return found.start()
    return None


def _several(pages, row):
    """同一個項目在整本簡章裡寫了不只一種比例。實測臺中科大進修部：A、B、C 三類算法不同，AI 會把 A 類的套到 C 類。"""
    name = re.escape(_flat(row["name"]))
    found = set()
    for page in pages:
        found |= set(re.findall(name + r"[^%\d]{0,8}(\d{1,3})%", _flat(page)))
    return len(found) > 1


def _spots_after(text, own, rivals, rows, points):
    """從這個科系的名稱往後，到下一個別的科系之前，這一段要寫齊全部項目和數字。"""
    for start in re.finditer(re.escape(own), text):
        ends = [found.start() for rival in rivals if rival not in own for found in [re.search(re.escape(rival), text[start.end():])] if found]
        part = text[start.start():start.end() + min(ends)] if ends else text[start.start():]
        spots = [_spot(part, row, points) for row in rows]
        if all(spot is not None for spot in spots) and not any(
                len(set(re.findall(re.escape(_flat(row["name"])) + r"[^%\d]{0,8}(\d{1,3})%", part))) > 1 for row in rows):
            return [start.start() + spot for spot in spots]
    return [None]


def _sections(text, own, rivals):
    """這個科系的名稱後面、下一個別的科系之前的每一段；回傳 [(起點, 文字)]。"""
    others = [rival for rival in rivals if rival not in own]
    longer = [rival for rival in others if own in rival]
    for start in re.finditer(re.escape(own), text):
        if any(text[max(0, start.start() - len(rival)):start.end() + len(rival)].find(rival) >= 0 for rival in longer):
            continue
        rest = text[start.end():]
        yield start.start(), own + rest[:min([rest.find(rival) for rival in others if rival in rest] + [700])]


_KINDS = (r"統一入學測驗|統測", r"筆試", r"面試|口試", r"術科", r"審查|書審|備審|書面")


def _leading_shares(text, name, own, rivals, rows):
    """公式：這個系自己那一段，最前面的幾個百分比就是總成績的組成（後面的是小項）。

    AI 的答案要和這幾個數字完全一樣，每一項的種類（統測、面試、書審…）也要在這一段裡，才算對。
    實測（2026-12-14 考 26 題）：AI 把「護理類統測」抄成「護理統測」、或表格把比例寫在項目前面，逐字比對會擋掉對的答案。
    """
    exact = _flat(re.sub(r"[()（）]", "", name))       # 「護理系(B組)」要對到「護理系B組」那一段，不能用 A 組的
    anchor = exact if exact != own and exact in text else own
    rivals = rivals - {anchor}
    for start, part in _sections(text, anchor, rivals):
        shares = [(found.start(), int(found.group(1))) for found in re.finditer(r"(?<![\d.])(\d{1,3})%", part)][:len(rows)]
        if len(rows) == 1 and rows[0]["number"] == 100 and re.search(r"審查|書審", rows[0]["name"]) and re.search(
                r"總成績=書面(?:資料)?審查成績", part) and not re.search(channels._NOT_PAPER.pattern, part):
            return [start]      # 小項寫配分（40 分、40 分、20 分），總成績就是書面審查（實測：亞東）
        if len(rows) < 2 or sorted(number for _, number in shares) != sorted(row["number"] for row in rows):
            continue
        spots = []
        for row in rows:
            kind = next((words for words in _KINDS if re.search(words, row["name"])), re.escape(_flat(row["name"])[:2]))
            where = [spot for spot, number in shares if number == row["number"] and spot not in spots]
            spots.append(where[0] if where and re.search(kind, part) else None)
        if None not in spots:
            return [start + spot for spot in spots]
    return None


_PARTS = (("統測", r"統一入學測驗|統測"), ("筆試", r"筆試"), ("面試", r"面試|口試"), ("術科", r"術科"),
          ("書面審查", r"書面審查|書面資料審查|資料審查|書審|備審資料|審查資料|書面資料"))
_PART = re.compile("|".join(f"(?P<k{index}>{words})" for index, (_, words) in enumerate(_PARTS)))


def shares_note(pages, name, others):
    """公式，不問 AI：這個系自己那一段裡，「統測、筆試、面試、術科、書面審查」後面緊跟著的百分比，加起來剛好 100 才算。

    同一種寫了兩個不同的數字、或這個系有兩段寫得不一樣，就不猜，交給 AI 和人。
    實測（2026-12-14）：2,240 個校系讀到 366 個，76 秒；和 AI 已讀到的 27 個全部一樣；
    隨機抽 18 所學校對原文，16 個完全確認、2 個只看到一部分依據、沒有發現錯的。
    """
    found = []
    for number, page in enumerate(pages, 1):
        text = re.sub(r"[()（）\-－]", "", _flat(page))
        scope = _scope(name, others, text)
        if not scope or scope[0] not in text or "%" not in text:
            continue
        own, rivals, _ = scope
        for _, part in _sections(text, own, rivals):
            got, seen = {}, set()
            for word in _PART.finditer(part):
                kind = _PARTS[int(word.lastgroup[1:])][0]
                seen.add(kind)
                share = re.match(r"[^%\d]{0,14}?(\d{1,3})%", part[word.end():])
                if share and not _PART.search(part[word.end():word.end() + share.start(1)]):
                    got.setdefault(kind, set()).add(int(share.group(1)))
            if not got or any(len(values) > 1 for values in got.values()):
                continue
            shares = {kind: next(iter(values)) for kind, values in got.items()}
            if sum(shares.values()) == 100 and (len(shares) > 1 or seen == set(shares)):
                found.append((number, shares))
    if not found or any(shares != found[0][1] for _, shares in found):
        return None
    number, shares = found[0]
    parts = [{"name": kind, "share": f"{share}%"} for kind, share in shares.items()]
    return {"kind": TOTAL, "text": "總成績：" + "、".join(f"{part['name']} {part['share']}" for part in parts),
            "page": f"第{number}頁", "parts": parts, "pending": True, "by": "formula"}


def _times_spots(text, own, rivals, rows):
    for start, part in _sections(text, own, rivals):
        spots = []
        for row in rows:
            found = re.search(re.escape(_flat(row["name"])) + rf"(?:\([^)]{{0,12}}\))?(?:(?:\[|[*×xX]){row['number']}(?![\d.]\d|\d)|(?<![\d.]){row['number']}倍)", part)
            spots.append(found.start() if found else None)
        if None not in spots:
            return [start + spot for spot in spots]
    return None


def times_note(pages, numbers, name, school=""):
    """聯合轉學考把每個系寫成「微積分[2] 普通物理[2] 英文[1]」，格式固定，程式直接抄，不用問 AI（實測台聯大、台綜大）。

    同一個系的二、三年級寫得不一樣時，兩個年級都列出來。
    """
    plain, seen, page = re.sub(r"[（(].*?[）)]", "", unicodedata.normalize("NFKC", name)).replace(" ", ""), [], None
    for number in numbers:
        text = _flat(pages[number - 1])
        here = "" if "大學" in plain else re.sub(r"^(?:國立|私立)", "", _flat(school))      # 好幾所學校都有「經濟學系」，要對到這一所
        for found in re.finditer(re.escape(here + plain) + r"(?![\u4e00-\u9fff])(?:\(([二三四])年級\))?", text):
            part = re.split(r"\d{3}[\u4e00-\u9fff]{2,4}大學", text[found.end():found.end() + 260])[0]
            rows = re.findall(r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z]{1,13})\[(\d(?:\.\d+)?)\]\(\w{3,5}\)", re.sub(r"^.*?(?:選填|\d{2,})(?=[\u4e00-\u9fff=])", "", part))
            if rows and (found.group(1), rows) not in seen:
                seen.append((found.group(1), rows))
                page = page or number
    if not seen:
        return None
    same = len({tuple(rows) for _, rows in seen}) == 1
    parts = [{"name": ("" if same or not grade else f"{grade}年級 ") + subject, "share": f"×{times}"}
             for grade, rows in (seen[:1] if same else seen) for subject, times in rows]
    if len(parts) == 1:
        parts = [{**parts[0], "share": "只看這一項"}]
    return {"kind": TOTAL, "text": "總成績（加權倍數）：" + "、".join(f"{part['name']} {part['share']}" for part in parts),
            "page": f"第{page}頁", "parts": parts, "pending": True}


def _own_shares(text, own, rivals):
    """同一頁有好幾個系，而且這一系的名稱後面、下一個系之前就寫著百分比。

    實測樹德：藝術管理系（面試 20、書審 80）被 AI 抄成隔壁表演藝術系的 40、60，那兩個數字同一頁都有，整頁比對擋不住。
    """
    others = [rival for rival in rivals if rival not in own and rival in text]
    for start in re.finditer(re.escape(own), text) if others else ():
        rest = text[start.end():]
        part = rest[:min((rest.find(rival) for rival in others if rival in rest), default=len(rest))]
        if re.search(r"\d%", part):
            return True
    return False


def waiting(year, school=None):
    """要補的校系：Agent 找到、還沒核准、有簡章 PDF，沒有評分項目、上次讀不準，或還沒有「總成績怎麼算」。"""
    rows = AdmissionProgram.query.filter_by(admission_year=year, data_origin="agent", status="candidate").order_by(AdmissionProgram.id)
    return [row for row in rows if row.source_url and (not school or school in row.school_name)
            and (not row.items or (row.items[0].requirement or "").startswith(UNSURE) or not total_of(row, False))]


def fill(year, generate, fetch=None, school=None, report=lambda line: None):
    """補評分，每讀完一組就存一次。回傳 {"done", "kept_blank", "unreadable"}。"""
    fetch = fetch or channels._fetch
    groups, totals = {}, {"done": 0, "kept_blank": 0, "unreadable": 0}
    everyone = {}
    for row in AdmissionProgram.query.filter_by(admission_year=year, data_origin="agent"):
        everyone.setdefault((row.school_name, forms.channel_of(row)), []).append(row.department_name)
    for row in waiting(year, school):
        groups.setdefault((row.source_url, row.school_name, forms.channel_of(row)), []).append(row)
    for count, ((url, name, channel), programs) in enumerate(groups.items(), 1):
        try:
            content = fetch(forms._drive_download(url))[0]
            pages = forms._pdf_pages(content) if content.startswith(b"%PDF") else None
        except Exception:
            pages = None
        if not pages or len("".join(pages).split()) < 20:
            totals["unreadable"] += len(programs)
            report(f"{count}/{len(groups)} {name} {channel}：簡章讀不到文字，{len(programs)} 個科系留空")
            continue
        batches, filled = {}, 0
        for program in programs:
            numbers = pick_pages(pages, program.department_name)
            note = paper_only_note(pages, numbers, program.department_name, everyone[(name, channel)]) if program.items else None
            note = note or times_note(pages, numbers, program.department_name, name)
            if not note and channel != "skill":     # 技優是聯合簡章，同名的系很多，公式不碰
                note = shares_note(pages, program.department_name, everyone[(name, channel)])
            if note:
                keep_total(program, note)
                filled += 1
            elif total_of(program, False) and program.items and not (program.items[0].requirement or "").startswith(UNSURE):
                continue
            else:
                batches.setdefault(numbers, []).append(program)
        db.session.commit()
        for numbers, batch in batches.items():
            for start in range(0, len(batch) if numbers else 0, 12):
                filled += _ask(name, channel, pages, numbers, batch[start:start + 12], everyone[(name, channel)], generate)
        totals["done"] += filled
        totals["kept_blank"] += len(programs) - filled
        report(f"{count}/{len(groups)} {name} {channel}：補了 {filled}／{len(programs)}")
    return totals


def _ask(school, channel, pages, numbers, batch, everyone, generate):
    names = [program.department_name for program in batch]
    try:
        answer = generate(prompt(school, channels.CHANNELS[channel]["label"], names, pages, numbers), SCHEMA) or {}
    except (AIUnavailable, ValueError, TypeError):
        return 0
    done = set()
    listed = [{"name": name} for name in names]
    for group in answer.get("groups") or []:
        for said in group.get("departments") or []:
            index = channels.match_program({"name": said}, listed, list(range(len(names))))
            if index is None or index in done:
                continue
            told = (group.get("items"), pages, numbers, names[index], everyone, school if channel == "skill" else None)
            program, note = batch[index], total_note(*told, home=school)
            if not note:
                continue
            done.add(index)
            keep_total(program, note)
            items, page = check(*told, home=school)
            if not items or program.items and not (program.items[0].requirement or "").startswith(UNSURE):
                continue        # 只考試不看書審，或書審各項已經有了
            program.items = [AdmissionRequirementItem(
                source_item_name=item["name"], weight_percent=item["weight"], mapped_categories=",".join(item["categories"]),
                mapping_status="pending", requirement=f"簡章第 {page} 頁：{item['requirement']}"[:500], sort_order=order)
                for order, item in enumerate(items)]
    db.session.commit()
    return len(done)
