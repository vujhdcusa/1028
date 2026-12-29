"""修業科目表 PDF 解析與檢查（2026-11-09）。

資管科網頁公開的修業科目表是電子 PDF，文字可以直接取出，不用 OCR，也不讓 AI 讀數字：
- 每一列是「中文科目名 英文名 學分 時數 各學期學分時數… 備註」；備註常寫對應證照（例如「會計丙級」）。
- 第一頁以「小計」列切成必修區段。區段類別印在左欄直書，取出的文字對不上，所以改由區段裡的科目判斷：
  有全民國防教育＝校定必修、有實務專題＝院定必修、有國文＝一般科目必修、全是進階分類通識＝進階分類通識、
  通識選修＝通識選修（110 以前才有）、有程式設計等＝專業必修。認不出來就留空，檢查會失敗，不猜。
- 第二頁起是選修：名稱有「實習」＝校外實習、「微學分」開頭＝微學分，其餘＝專業選修。
- 總學分從「總畢業學分數需修滿 220 學分（必修 181 分，選修 39 學分）」取得。
- 每學期學分（2026-12-28）：科目列在總學分、總時數後面，依序是專一上到專五下各一組「學分、時數」，沒開課的學期是空格。
  取出的文字看不到空格，所以另外讀每個數字在頁面上的橫向位置（page_layout），和「小計」列（十個學期都有數字）的位置對齊，
  才知道那個數字屬於哪個學期。對不齊、或各學期加起來不等於總學分，這門課的 term_credits 就是 None（當作讀不到），不猜。

檢查（run_checks）任一項不過，就不能成為候選版本，只回報原因給管理員。
"""

import html as html_lib
import io
import re
from statistics import median
from urllib.parse import urljoin

ROW = re.compile(r"^(?P<head>.*?)\s+(?P<credit>\d+)\s+(?P<hours>\d+)(?P<rest>(?:\s+\d+)*)\s*(?P<note>\D.*)?$")
SUBTOTAL = re.compile(r"^\d+(\s+\d+){10,}$")
CJK = re.compile(r"[一-鿿]")
TOTALS = re.compile(r"總畢業學分數需修滿\s*(\d+)\s*學分\s*[（(]\s*必修\s*(\d+)\s*分\s*[，,]\s*選修\s*(\d+)\s*學分")
INDEX_LINK = re.compile(r'<a[^>]*href="([^"]+\.pdf)"[^>]*>(.*?)</a>', re.S | re.I)
INDEX_TEXT = re.compile(r"^(\d{2,3})年度入學五專修業科目表$")

REQUIRED_CATEGORIES = ("校定必修", "院定必修", "一般科目必修", "進階分類通識", "通識選修", "專業必修")
ELECTIVE_CATEGORIES = ("專業選修", "校外實習", "微學分")
SCHOOL_REQUIRED = {"全民國防教育", "康寧全人教育", "康寧勞作教育", "服務學習與實踐"}
PROFESSIONAL_MARKERS = {"程式設計", "會計概論", "網頁設計", "資料結構", "系統分析與設計"}
MIN_COURSES = 50
TERM_COUNT = 10  # 專一上到專五下


def _section_category(names):
    if not names:
        return None
    if SCHOOL_REQUIRED & set(names):
        return "校定必修"
    if "實務專題" in names:
        return "院定必修"
    if "國文" in names:
        return "一般科目必修"
    if all(name.startswith("進階分類通識") for name in names):
        return "進階分類通識"
    if all(name.startswith("通識選修") for name in names):
        return "通識選修"
    if PROFESSIONAL_MARKERS & set(names):
        return "專業必修"
    return None


def _elective_category(name):
    if "實習" in name:
        return "校外實習"
    if name.startswith("微學分"):
        return "微學分"
    return "專業選修"


def _split_head(head):
    """「JAVA程式語言 JAVA Programming Language」→ 中文名、英文名：中文名到最後一個含中文字的詞為止。"""
    tokens = head.split()
    last = max((i for i, token in enumerate(tokens) if CJK.search(token)), default=-1)
    if last < 0 or last == len(tokens) - 1:
        return None, None
    zh_tokens = tokens[: last + 1]
    zh = "".join(zh_tokens) if all(CJK.search(token) for token in zh_tokens) else " ".join(zh_tokens)
    return zh, " ".join(tokens[last + 1:])


# 功能 A-09｜共用程式
def page_texts(content):
    """PDF 每一頁的文字（pypdfium2，已在 requirements）。"""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(io.BytesIO(content))
    try:
        return [document[index].get_textpage().get_text_bounded() for index in range(len(document))]
    finally:
        document.close()


# 功能 A-09｜共用程式
def page_layout(content):
    """回傳（每頁文字, 每頁每行的詞位置）。文字和 page_texts() 完全一樣；
    位置是和 text.splitlines() 一行對一行的清單，每行是 [(詞, 橫向中心點)]，只有純數字的詞有位置，其他是 None。
    某一頁的字數和文字長度對不上（少見的 PDF）時，那一頁的位置是 None，之後就不讀每學期學分。"""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(io.BytesIO(content))
    try:
        pages, positions = [], []
        for index in range(len(document)):
            textpage = document[index].get_textpage()
            text = textpage.get_text_bounded()
            pages.append(text)
            if textpage.count_chars() != len(text):
                positions.append(None)
                continue
            lines, offset = [], 0
            for line in text.splitlines(keepends=True):
                words = []
                for found in re.finditer(r"\S+", line):
                    center = None
                    if found[0].isdigit():
                        left = textpage.get_charbox(offset + found.start())[0]
                        right = textpage.get_charbox(offset + found.end() - 1)[2]
                        center = (left + right) / 2
                    words.append((found[0], center))
                lines.append(words)
                offset += len(line)
            positions.append(lines)
        return pages, positions
    finally:
        document.close()


def _words(marks, line_numbers, line):
    """把幾行的詞位置接起來；和文字對不上就回傳 None（寧可讀不到，不要對錯欄）。"""
    if marks is None:
        return None
    words = [word for number in line_numbers if number < len(marks) for word in marks[number]]
    return words if [word for word, _ in words] == line.split() else None


def _term_credits(numbers, grid, credits):
    """numbers：這門課各學期的 [(數字, 橫向位置)]，一組是「學分、時數」；grid：20 個欄位的位置。
    回傳長度 10 的各學期學分；任何一個數字對不到欄位、不成對、或加起來不等於總學分，就回傳 None。"""
    if numbers is None or not grid or len(numbers) % 2:
        return None
    reach = median(right - left for left, right in zip(grid, grid[1:])) * 0.4
    terms = [0] * TERM_COUNT
    for index in range(0, len(numbers), 2):
        (credit, credit_x), (_, hours_x) = numbers[index], numbers[index + 1]
        column = min(range(len(grid)), key=lambda i: abs(grid[i] - credit_x))
        if column % 2 or abs(grid[column] - credit_x) > reach or abs(grid[column + 1] - hours_x) > reach or terms[column // 2]:
            return None
        terms[column // 2] = credit
    return terms if sum(terms) == credits else None


def _attach_terms(courses, sections, grids):
    """每門課換算出各學期學分；必修區段各學期加起來和「小計」列對不上時，整個區段當作讀不到。"""
    fallback = next(iter(grids.values()), None)
    for course in courses:
        numbers, page_no = course.pop("_numbers"), course.pop("_page")
        course["term_credits"] = _term_credits(numbers, grids.get(page_no) or fallback, course["credits"])
    for section in sections:
        expected = section.get("term_subtotal")
        members = [course for course in courses if course["category"] and course["category"] == section["category"]]
        if not expected or any(course["term_credits"] is None for course in members):
            continue
        if [sum(course["term_credits"][term] for course in members) for term in range(TERM_COUNT)] != expected:
            for course in members:
                course["term_credits"] = None


# 功能 A-09｜共用程式
def parse_text(pages, positions=None):
    """pages：每頁文字。回傳 {courses, sections, totals, notes}。
    positions：page_layout() 的第二個結果；有給才讀得到每學期學分（course["term_credits"]），沒給一律是 None。"""
    courses, sections = [], []
    pending = []  # 第一頁目前區段的科目
    grids = {}  # 頁碼 → 20 個欄位（十個學期各一組學分、時數）的橫向位置，取自那一頁的小計列
    for page_no, text in enumerate(pages, 1):
        marks = positions[page_no - 1] if positions and page_no <= len(positions) else None
        buffer, span = "", []  # span：buffer 是由哪幾行接起來的
        for line_no, raw in enumerate(line.strip() for line in text.splitlines()):
            if not raw:
                continue
            if SUBTOTAL.match(raw):
                words = _words(marks, [line_no], raw)
                if words and len(words) in (2 * TERM_COUNT, 2 * TERM_COUNT + 2):
                    grids.setdefault(page_no, [x for _, x in words[-2 * TERM_COUNT:]])
                if page_no == 1:
                    names = [course["name"] for course in pending]
                    category = _section_category(names)
                    for course in pending:
                        course["category"] = category
                    sections.append({"category": category, "subtotal": int(raw.split()[0]),
                                     "first": names[0] if names else "",
                                     "term_subtotal": ([int(word) for word, _ in words[2::2]]
                                                       if words and len(words) == 2 * TERM_COUNT + 2 else None)})
                    pending = []
                buffer, span = "", []
                continue
            line = f"{buffer} {raw}".strip() if buffer else raw
            match = ROW.match(line)
            if match and CJK.search(match["head"]):
                zh, english = _split_head(match["head"])
                if zh:
                    words = _words(marks, span + [line_no], line)
                    start = len(match["head"].split()) + 2
                    course = {"name": zh, "english": english, "credits": int(match["credit"]),
                              "hours": int(match["hours"]), "note": (match["note"] or "").strip(),
                              "category": None if page_no == 1 else _elective_category(zh),
                              "_page": page_no,
                              "_numbers": ([(int(word), x) for word, x in words[start:start + len(match["rest"].split())]]
                                           if words else None)}
                    courses.append(course)
                    if page_no == 1:
                        pending.append(course)
                    buffer, span = "", []
                    continue
            # 科目列被換行切開（英文名太長）：先暫存，和下一行接起來再試
            if not buffer and CJK.search(raw) and re.search(r"[A-Za-z]", raw) and len(raw) < 80:
                buffer, span = raw, [line_no]
            elif buffer and re.match(r"^[A-Za-z(0-9]", raw):
                buffer, span = line, span + [line_no]
            else:
                buffer, span = "", []
    if pending:  # 第一頁最後一段沒有小計
        sections.append({"category": None, "subtotal": None, "first": pending[0]["name"]})
    _attach_terms(courses, sections, grids)
    flat = re.sub(r"\s+", " ", " ".join(pages))
    found = TOTALS.search(flat)
    totals = ({"total": int(found[1]), "required": int(found[2]), "elective": int(found[3])} if found else None)
    notes = [re.sub(r"\s+", " ", note).strip() for note in re.findall(r"\d\.\s*([^※\n]{6,60}?學分[^※\n]{0,20})", "\n".join(pages))]
    return {"courses": courses, "sections": sections, "totals": totals, "notes": notes}


# 功能 A-09｜共用程式
def parse_pdf(content):
    return parse_text(*page_layout(content))


# 功能 A-09｜共用程式
def required_sum(result):
    return sum(course["credits"] for course in result["courses"] if course["category"] in REQUIRED_CATEGORIES)


# 功能 A-09｜共用程式
def run_checks(result):
    """回傳 [{name, ok, detail}]。全部 ok 才能成為候選版本。"""
    checks = []
    unknown = [section["first"] for section in result["sections"] if not section["category"]]
    checks.append({"name": "必修區段類別都認得", "ok": not unknown,
                   "detail": "全部認得" if not unknown else f"認不出這些區段（第一個科目）：{'、'.join(unknown)}"})
    wrong = []
    for section in result["sections"]:
        if not section["category"] or section["subtotal"] is None:
            continue
        got = sum(course["credits"] for course in result["courses"]
                  if course["category"] == section["category"])
        if got != section["subtotal"]:
            wrong.append(f"{section['category']} 加總 {got}，小計 {section['subtotal']}")
    checks.append({"name": "各區段學分加總等於小計", "ok": not wrong, "detail": "；".join(wrong) or "全部相符"})
    totals = result.get("totals")
    checks.append({"name": "讀到總畢業學分說明", "ok": bool(totals),
                   "detail": (f"總 {totals['total']}、必修 {totals['required']}、選修 {totals['elective']}"
                              if totals else "找不到「總畢業學分數需修滿…」這句")})
    if totals:
        got = required_sum(result)
        checks.append({"name": "必修科目加總等於必修學分", "ok": got == totals["required"],
                       "detail": f"科目加總 {got}，規定 {totals['required']}"})
        checks.append({"name": "必修加選修等於總畢業學分",
                       "ok": totals["required"] + totals["elective"] == totals["total"],
                       "detail": f"{totals['required']} + {totals['elective']} = {totals['total']}"})
    count = len(result["courses"])
    checks.append({"name": "科目數量合理", "ok": count >= MIN_COURSES, "detail": f"共 {count} 門"})
    checks.append(term_check(result))
    return checks


# 功能 A-09｜共用程式
def term_check(result):
    """每學期學分讀得怎樣（2026-12-28）。只是說明，永遠 ok：讀不到不擋這一版，只是學生頁不照年級看進度。"""
    required = [course for course in result["courses"] if course["category"] in REQUIRED_CATEGORIES]
    missing = [course["name"] for course in required if not course.get("term_credits")]
    if not missing:
        detail = f"必修 {len(required)} 門都讀到各學期學分，學生頁可以照年級看進度。"
    elif len(missing) == len(required):
        detail = "這一版沒有各學期學分的資料，學生頁先不照年級看進度；其他判斷不受影響。"
    else:
        names = "、".join(missing[:8]) + ("等" if len(missing) > 8 else "")
        detail = (f"必修有 {len(missing)} 門讀不到各學期學分，或各學期加起來和總學分對不上：{names}。"
                  "學生頁先不照年級看進度；其他判斷不受影響。")
    return {"name": "各學期學分（照年級看進度用）", "ok": True, "detail": detail}


# 功能 A-09｜共用程式
def diff_courses(old, new):
    """以（類別, 科目名）比對。回傳 {added, removed, changed}，changed 是學分或備註不同。"""
    def key(course):
        return (course["category"], course["name"])
    before = {key(course): course for course in old}
    after = {key(course): course for course in new}
    added = [after[k] for k in after if k not in before]
    removed = [before[k] for k in before if k not in after]
    changed = [{"category": k[0], "name": k[1], "before": before[k]["credits"], "after": after[k]["credits"]}
               for k in after if k in before and before[k]["credits"] != after[k]["credits"]]
    return {"added": added, "removed": removed, "changed": changed}


# 功能 A-09｜共用程式
def summarize_diff(diff, previous_label="前一版"):
    """把差異寫成給管理員看的白話重點（數字全部來自解析結果，不經 AI）。"""
    def names(items):
        return "、".join(f"{item['name']}（{item['category']}）" for item in items[:8]) + ("等" if len(items) > 8 else "")
    parts = [f"和{previous_label}相比：新增 {len(diff['added'])} 門、刪除 {len(diff['removed'])} 門、"
             f"學分變動 {len(diff['changed'])} 門。"]
    if diff["added"]:
        parts.append(f"新增：{names(diff['added'])}。")
    if diff["removed"]:
        parts.append(f"刪除：{names(diff['removed'])}。")
    if diff["changed"]:
        parts.append("學分變動：" + "、".join(f"{item['name']} {item['before']}→{item['after']}"
                                         for item in diff["changed"][:8]) + "。")
    return "".join(parts)


# 功能 A-09｜共用程式
def parse_index(page_html, base_url):
    """資管科「修業科目表」頁面 → {入學年度: PDF 網址}；替代課程對照表等其他連結不收。"""
    links = {}
    for href, inner in INDEX_LINK.findall(page_html):
        text = html_lib.unescape(re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", inner)))
        matched = INDEX_TEXT.match(text)
        if matched:
            links.setdefault(int(matched[1]), urljoin(base_url, href))
    return links
