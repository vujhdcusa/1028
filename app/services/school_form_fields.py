"""從學校的 PDF 空白表找出「學生可以打字的空格」，再把學生打的字寫回學校那一頁（2026-12-16）。

畫面直接拿學校那一頁當底圖，空格疊在上面；輸出也是寫在學校原檔上，所以版面一定和學校一樣，不用每張表重畫。
不認學校、只認版面，找五種空格：
- rows：一排等距的橫線（自傳、讀書計畫）　- box：大空白格　- line：一行的空格、底線、「1.」後面
- check：□ 勾選框

一律不收，留給學生印出來自己寫或由別人填：身分證字號、生日、電話、地址、報名編號、簽名、日期、照片與證件黏貼處、學校審查欄。
學校寫明要親筆書寫的表（例如臺南藝術大學自傳）整張不開放打字。
"""
import hashlib
import re
from functools import lru_cache
from pathlib import Path

from app.services.school_form_pdf import IDENTITY, MAX_PAGES, SECTIONS, _Grid, _inside, _plain

PRIVATE = re.compile(r"身分證|身份證|護照|出生|生日|電話|手機|地址|住址|居住|e-?mail|信箱|報考?名?編號|考生編號|報名?序號|證號|號碼|流水號|簽名|簽章|蓋章|^日期|(撰寫|填寫|填表)日期|黏貼|浮貼|"
                     r"^(正面|反面|縣|市|區|省|鄉|鎮|里|路|日)|得分|審查結果|滿分|意見|考生勿填|考生免填|請勿填|甄選生勿填|由本會|本欄|本表請|公司章", re.I)
HANDWRITE = re.compile(r"親自書寫|不得使用電腦|親筆書寫")
OTHERS_FILL = re.compile(r"推薦(函|信|書|證明)")
ONE_PAGE = re.compile(r"限[一1]頁")
BOXES = "□☐\uf063\uf06f\uf071\uf0a8"          # 後四個是 Word 用符號字型打的方框
UNITS = re.compile(r"(大學|學系|組|級|年|月|名|歲|分|次|張|個|人|個字)([(（/至起止)）].*)?")     # 格子裡「　　年　　月」這種：空白在字的左邊


def _name(label):
    """欄位名稱收乾淨：「一、個人簡歷」→「個人簡歷」、「姓　　名」被拆開時只剩「名」。"""
    label = re.sub(r"^必填", "", label or "")
    label = re.sub(r"^[一二三四五六七八九十](?=.{2})", "", label)
    return "姓名" if label == "名" else label[:30]


def _text(words):
    return "".join(_plain(w[4]) for w in sorted(words, key=lambda w: (round(w[1] / 4), w[0]))).strip("_＿")


def _cells(grid):
    xs, ys = sorted({round(v[0], 1) for v in grid.vertical}), sorted({round(h[0], 1) for h in grid.horizontal})
    found = {}
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            if x1 - x0 < 4 or y1 - y0 < 4:
                continue
            cell = grid.cell((x0 + x1) / 2, (y0 + y1) / 2)
            # 上下兩邊的線要和格子一樣寬；只有一小段的是格子裡的底線，不是格子的邊
            if cell and all(any(abs(h[0] - y) < 2 and h[1] <= cell[0] + 4 and h[2] >= cell[2] - 4 for h in grid.horizontal) for y in (cell[1], cell[3])):
                found[tuple(round(v) for v in cell)] = cell
    return sorted(found.values(), key=lambda c: (c[1], c[0]))


def _rows(grid, words):
    """等距、一樣長、中間沒有字的橫線（至少 6 條）。回傳 (x0, x1, [每一行的底線位置], 行高)。"""
    def blank(x0, x1, y0, y1):
        return not any(w[0] < x1 and w[2] > x0 and w[1] + 3 < y1 and w[3] - 3 > y0 for w in words)

    result, used = [], set()
    lines = sorted((h for h in grid.horizontal if h[2] - h[1] > 200), key=lambda h: h[0])
    for index, first in enumerate(lines):
        if index in used:
            continue
        chain = [index]
        for other in range(index + 1, len(lines)):
            last, line = lines[chain[-1]], lines[other]
            gap = line[0] - last[0]
            if abs(line[1] - first[1]) > 6 or abs(line[2] - first[2]) > 6 or gap < 3:
                continue
            if not 12 <= gap <= 48 or len(chain) > 1 and abs(gap - (last[0] - lines[chain[-2]][0])) > 5 or not blank(first[1], first[2], last[0], line[0]):
                break
            chain.append(other)
        if len(chain) < 6:
            continue
        used.update(chain)
        ys = [lines[i][0] for i in chain]
        gap = (ys[-1] - ys[0]) / (len(ys) - 1)
        if blank(first[1], first[2], ys[0] - gap, ys[0]) and grid.cell((first[1] + first[2]) / 2, ys[0] - 4) is None:
            ys.insert(0, ys[0] - gap)      # 第一條線上面也能寫一行
        result.append((first[1], first[2], ys[1:], gap))
    return result


def _nearest(chars, x, middle):
    """同一行裡，緊接在 x 左邊的那一段字（碰到底線、方框或大空白就停）。"""
    row = sorted((c for c in chars if c["bbox"][1] - 2 <= middle <= c["bbox"][3] + 2 and c["bbox"][0] < x - 1 and c["c"].strip()),
                 key=lambda c: -c["bbox"][0])
    text, edge = "", x
    for c in row:
        if c["c"] in BOXES or c["c"] in "_＿；;，" or edge - c["bbox"][2] > (16 if text else 24):
            break
        text, edge = c["c"] + text, c["bbox"][0]
    return _plain(text)


def _following(chars, x, middle):
    """方框後面的那幾個字（碰到下一個方框或大空白就停）。"""
    text, edge = "", x
    for c in sorted((c for c in chars if c["bbox"][1] - 2 <= middle <= c["bbox"][3] + 2 and c["bbox"][0] >= x - 2 and c["c"].strip()),
                    key=lambda c: c["bbox"][0]):
        if c["c"] in BOXES or c["c"] in "_＿" or c["bbox"][0] - edge > 14 or len(text) >= 16:
            break
        text, edge = text + c["c"], c["bbox"][2]
    return _plain(text)


def _cell_label(grid, words, cell):
    """這一格在問什麼：左邊第一個有字的格子＋欄標題（往上第一個有字的格子）。"""
    x0, y0, x1, y1 = cell
    found = []
    for dx, dy in ((-1, 0), (0, -1)):
        x, y = x0 - 4 if dx else (x0 + x1) / 2, y0 - 4 if dy else (y0 + y1) / 2
        for _ in range(12):
            near = grid.cell(x, y)
            if near is None:
                break
            text = _text(_inside(words, near))
            if text:
                if len(text) < 40:
                    found.append(text)
                break
            x, y = near[0] - 4 if dx else x, near[1] - 4 if dy else y
    return found


def _chars(page):
    return [c for block in page.get_text("rawdict")["blocks"] for line in block.get("lines", []) for span in line["spans"] for c in span["chars"]]


def _page_fields(page, number):
    words = [w for w in page.get_text("words") if w[4].strip()]
    chars, grid, fields, taken = _chars(page), _Grid(page), [], []

    def add(kind, x0, y0, x1, y1, labels, private=True, **more):
        labels = [labels] if isinstance(labels, str) else labels
        if len(labels) > 1 and labels[0].isdigit():      # 左邊那格只有編號：加上欄標題才看得懂
            labels = [f"{labels[1]}{labels[0]}", *labels]
        if x1 - x0 < 8 or y1 < 50 or any(a < x1 - 2 and c > x0 + 2 and b < y1 - 2 and d > y0 + 2 for a, b, c, d in taken):
            return
        taken.append((x0, y0, x1, y1))
        if private and any(PRIVATE.search(label) for label in labels):
            return
        fields.append({"id": f"{number}-{round(x0)}-{round(y0)}", "page": number, "kind": kind, "x0": round(x0, 1), "y0": round(y0, 1),
                       "x1": round(x1, 1), "y1": round(y1, 1), "label": _name(labels[0]) if labels and not PRIVATE.search(labels[0]) else "", **more})

    for x0, x1, ys, gap in _rows(grid, words):
        top = ys[0] - gap
        labels = _cell_label(grid, words, (x0, top, x1, ys[0]))
        bars = [v[0] for v in grid.vertical if x0 - 3 <= v[0] <= x1 + 3 and v[1] <= top + 4 and v[2] >= ys[-1] - 4]
        more = {"cols": [round(v, 1) for v in bars]} if len(bars) > 8 else {}        # 直線也等距：稿紙，一格一個字
        add("rows", x0 + 4, top, x1 - 4, ys[-1], labels, private=False, lines=[round(y, 1) for y in ys], gap=round(gap, 2), **more)

    run = []
    for c in [*chars, None]:
        if c and c["c"] in BOXES:
            x0, y0, x1, y1 = c["bbox"]
            add("check", x0, y0, x1, y1, _following(chars, x1, (y0 + y1) / 2) or _nearest(chars, x0, (y0 + y1) / 2), private=False)
        if c and c["c"] in "_＿" and (not run or abs(c["bbox"][1] - run[-1]["bbox"][1]) < 2 and -2 < c["bbox"][0] - run[-1]["bbox"][2] < 3):
            run.append(c)
            continue
        if run and run[-1]["bbox"][2] - run[0]["bbox"][0] >= 18:
            x0, y0, x1, y1 = run[0]["bbox"][0], run[0]["bbox"][1], run[-1]["bbox"][2], run[0]["bbox"][3]
            add("line", x0, y0, x1, y1, [_nearest(chars, x0, (y0 + y1) / 2), _nearest_right(chars, x1, (y0 + y1) / 2)])
        run = [c] if c and c["c"] in "_＿" else []

    cells = _cells(grid)
    for y, x0, x1 in grid.horizontal:       # 畫出來的底線（不是格子的邊）
        if 24 <= x1 - x0 <= 420 and not _inside(words, (x0 + 1, y - 13, x1 - 1, y - 1)):
            cell = grid.cell((x0 + x1) / 2, y - 4)
            if cell and (cell[0] > x0 + 4 or cell[2] < x1 - 4 or cell[2] - cell[0] < x1 - x0 + 8):
                continue                    # 這是格子的邊，不是底線
            label = _nearest(chars, x0, y - 6)
            if label or cell and x1 - x0 > 60:
                add("line", x0, y - 15, x1, y, [label, _nearest_right(chars, x1, y - 6)] if label else _cell_label(grid, words, cell))

    edge = max((c[2] for c in cells), default=0)
    for cell in cells:
        x0, y0, x1, y1 = cell
        inside = _inside(words, cell)
        labels = _cell_label(grid, words, cell)
        if not inside:
            if x1 - x0 >= 28 and y1 - y0 >= 11 and (labels or y1 - y0 > 150):
                add("box" if y1 - y0 > 36 else "line", x0 + 3, y0 + 1, x1 - 3, y1 - 1, labels)
            continue
        own = _text(inside)
        if PRIVATE.search(own) or any(PRIVATE.search(label) for label in labels[:1]):
            continue
        if own == "/":
            middle = (inside[0][0] + inside[0][2]) / 2
            add("line", x0 + 1, y0 + 1, middle - 2, y1 - 1, labels)
            add("line", middle + 2, y0 + 1, x1 - 1, y1 - 1, labels)
            continue
        slots = [w for w in inside if re.fullmatch(r"\(?\d{1,2}[.．、)]", w[4].strip())
                 and not any(o is not w and w[0] < o[0] < w[2] + 120 and abs(o[1] - w[1]) < 5 for o in inside)]
        for n, w in enumerate(sorted(slots, key=lambda w: w[1]), 1):
            add("line", w[2] + 3, w[1] - 1, x1 - 4, w[3] + 1, labels, slot=n)
        for w in inside:                    # 「　　年　　月」「　　學系」：字的左邊留了空白
            if UNITS.fullmatch(w[4].strip()) and not (len(own) <= 6 and re.sub(r"民國|大學|學院|學系|聯招群|[年月歲名組級至起止]", "", own)):    # 「姓　名」是欄位名稱，不是空格
                left = max([o[2] for o in inside if o is not w and o[2] <= w[0] + 1 and abs(o[1] - w[1]) < 6], default=x0 + 2)
                if 14 <= w[0] - left and not any(abs(h[0] - w[3]) < 5 and h[1] < w[0] - 4 and h[2] > left + 4 and h[2] < w[0] + 4 for h in grid.horizontal if h[2] - h[1] < x1 - x0 - 8):
                    add("line", left + 2, w[1] - 1, w[0] - 1, w[3] + 1, [_plain(w[4]), *labels])
        bottom = max(w[3] for w in inside)
        if not slots and x1 - x0 > 150 and x1 > edge - 8 and y1 - bottom > 28 and (y1 - bottom > 45 or re.search(r"[：:]\s*$", inside[-1][4])):
            add("box", x0 + 3, bottom + 2, x1 - 3, y1 - 1, [labels[0] if labels and len(own) > 12 else own])
    if not any(f["kind"] == "rows" for f in fields) and not any((c[2] - c[0]) * (c[3] - c[1]) > 5000 for c in cells):
        _open_fields(page, words, chars, add)
    return sorted(fields, key=lambda f: (f["y0"], f["x0"]))


def _nearest_right(chars, x, middle):
    near = [c for c in chars if c["bbox"][1] - 2 <= middle <= c["bbox"][3] + 2 and x - 2 <= c["bbox"][0] < x + 14 and c["c"].strip()]
    return _plain(min(near, key=lambda c: c["bbox"][0])["c"]) if near else ""


def _open_fields(page, words, chars, add):
    """整頁沒有畫格子的表：「姓名：」後面、編號後面、「五、報考動機：」下面的空白。"""
    if "填表說明" in _plain("".join(w[4] for w in words[:12])):
        return
    rows = {}
    for w in sorted(words, key=lambda w: w[1]):
        rows.setdefault(next((k for k in rows if abs(k - w[1]) < 5), w[1]), []).append(w)
    lines = sorted(rows.items())
    right = page.rect.width - 60
    for index, (_y, line) in enumerate(lines[:-1]):
        line.sort(key=lambda w: w[0])
        for at, w in enumerate(line):
            end = line[at + 1][0] - 6 if at + 1 < len(line) else right
            if (re.search(r"[：:]$", w[4]) and not re.match(r"[一二三四五六七八九十]、", w[4]) or re.fullmatch(r"\d[.．、]", w[4])) and end - w[2] >= 50:
                add("line", w[2] + 3, w[1], end, w[3], _nearest(chars, w[2] + 1, (w[1] + w[3]) / 2))
        bottom, top = max(w[3] for w in line), min(w[1] for w in lines[index + 1][1])
        if top - bottom > 36 and re.match(r"[（(]?[一二三四五六七八九十][、)）]", line[0][4]):
            add("box", line[0][0] + 12, bottom + 2, right, top - 4, _text(line))


@lru_cache(maxsize=256)
def detect(content, label=""):
    """回傳 {"pages": [(寬, 高)], "fields": [...], "sig": 版面代號, "reason": 不能線上填的原因}。"""
    import pymupdf
    with pymupdf.open(stream=content, filetype="pdf") as document:
        text = re.sub(r"\s", "", "".join(page.get_text() for page in document))
        pages = [(page.rect.width, page.rect.height) for page in document]
        reason = ("學校規定這張要親筆書寫，不能用電腦打字" if HANDWRITE.search(text) else
                  "這張要由推薦人或服務單位填寫" if OTHERS_FILL.search(label) or "推薦證明書" in text else
                  "學校給的是範例文字，不是空白表" if "本文為範例" in text else None)
        fields = [] if reason else [f for number, page in enumerate(document) for f in _page_fields(page, number)]
    if not fields and not reason:
        reason = "系統在這張表上找不到可以打字的空格"
    sig = hashlib.md5((text + "|".join(f["id"] for f in fields)).encode()).hexdigest()[:24]
    size = re.search(r"(1[0-6])(點|號|級)(大小|字)", text)           # 學校有寫字級就照學校的
    return {"pages": pages, "fields": fields, "sig": sig, "reason": reason, "one_page": bool(ONE_PAGE.search(text)),
            "size": int(size.group(1)) if size else 12}


# ── 字怎麼排：畫面上的 school-form-pdf.js 用同一套規則（字級、行高、放不下就縮小） ──
MIN_SIZE, LEADING, LONG = 7, 1.4, 150
NO_LINE_START = "，。、；：！？）」』》】,.;:!?)]%"


class _Ink:
    """標楷體＋Times New Roman。一個字一個字放：標楷體在字型檔裡標成等寬，整串寫進 PDF 字會疊在一起。"""

    def __init__(self):
        import pymupdf
        self.files, self.fonts = {}, {}
        for key, name, spare in (("kai", "kaiu.ttf", "china-t"), ("latin", "times.ttf", "tiro"), ("spare", "msjh.ttc", "china-t")):
            path = Path("C:/Windows/Fonts") / name
            self.files[key] = {"fontname": f"sf{key}", "fontfile": str(path)} if path.exists() else {"fontname": spare}
            self.fonts[key] = pymupdf.Font(fontfile=str(path)) if path.exists() else pymupdf.Font(spare)
        self.latin = self.fonts["latin"]

    def key(self, char):
        if ord(char) < 0x250:
            return "latin"
        return "kai" if self.fonts["kai"].has_glyph(ord(char)) else "spare"

    def width(self, text, size):
        return sum(self.latin.text_length(c, size) if ord(c) < 0x250 else size for c in text)

    def wrap(self, text, size, width):
        lines = []
        for paragraph in text.split("\n"):
            line = []
            for token in re.findall(r"[A-Za-z0-9'’_.%/@#+-]+|.", paragraph):
                if line and self.width("".join(line) + token, size) > width:
                    carry = [line.pop()] if token in NO_LINE_START and len(line) > 1 else []     # 標點不放行首
                    lines.append("".join(line))
                    line = carry
                while self.width(token, size) > width and len(token) > 1:      # 一長串英文或網址
                    cut = next(n for n in range(len(token), 0, -1) if n == 1 or self.width(token[:n], size) <= width)
                    lines.append(token[:cut])
                    token = token[cut:]
                line.append(token)
            lines.append("".join(line))
        return lines

    def put(self, page, text, x, baseline, size):
        for char in text:
            if char.strip():
                page.insert_text((x, baseline), char, fontsize=size, color=(0, 0, 0), **self.files[self.key(char)])
            x += self.width(char, size)


def _layout(field, text, detected, ink):
    """回傳 (字級, 行高, [每一頁要寫的行], 放得下嗎)。長文放不下就照學校原表加頁；短格子先縮小字。"""
    text, base = text.strip("\n"), detected["size"]
    width, height = field["x1"] - field["x0"] - 4, field["y1"] - field["y0"]
    if field["kind"] == "rows":
        size, room = min(base, field["gap"] * 0.72), len(field["lines"])
        if field.get("cols"):
            across = len(field["cols"]) - 1
            lines = [part[n:n + across] for part in text.split("\n") for n in range(0, max(len(part), 1), across)]
        else:
            lines = ink.wrap(text, size, width)
        leading = field["gap"]
    else:
        size = base
        while True:
            lines, leading = ink.wrap(text, size, width), size * LEADING
            room = max(1, int((height - 4) / leading))
            if len(lines) <= room or height > LONG or size <= MIN_SIZE:
                break
            size -= 0.5
    pages = [lines[n:n + room] for n in range(0, len(lines), room)] or [[]]
    more = field["kind"] == "rows" or height > LONG
    return size, leading, pages, len(pages) <= (MAX_PAGES if more and not detected["one_page"] else 1)


def overflow(detected, values):
    """寫不下的格子名稱。"""
    ink = _Ink()
    return [field["label"] or "長文" for field in detected["fields"] if field["kind"] != "check" and values.get(field["id"])
            and not _layout(field, values[field["id"]], detected, ink)[3]]


def write(content, detected, values):
    """把學生填的字寫回學校原始的 PDF；學校印的東西都不動。"""
    import pymupdf
    ink = _Ink()
    with pymupdf.open(stream=content, filetype="pdf") as document:
        for number in range(len(document) - 1, -1, -1):        # 從後面做起，加頁不會影響前面的頁碼
            fields = [f for f in detected["fields"] if f["page"] == number and values.get(f["id"])]
            plans = {f["id"]: _layout(f, values[f["id"]], detected, ink) for f in fields if f["kind"] != "check"}
            count = min(MAX_PAGES, max((len(plan[2]) for plan in plans.values()), default=1))
            for _ in range(count - 1):
                document.fullcopy_page(number)
                if number + 1 < len(document) - 1:
                    document.move_page(len(document) - 1, number + 1)
            for part in range(count):
                page = document[number + part]
                page.wrap_contents()        # 有的學校檔案畫完沒有把座標和顏色還原，不隔開字會跑位或變紅
                for field in fields:
                    if field["kind"] == "check":
                        x, y = (field["x0"] + field["x1"]) / 2, (field["y0"] + field["y1"]) / 2
                        half = min(field["x1"] - field["x0"], field["y1"] - field["y0"]) * 0.3
                        page.draw_rect(pymupdf.Rect(x - half, y - half, x + half, y + half), color=(0, 0, 0), fill=(0, 0, 0), width=0)
                        continue
                    size, leading, pages, _fits = plans[field["id"]]
                    # 加的頁也要寫姓名這類一行的格子，老師才知道是誰的
                    lines = pages[part] if part < len(pages) else pages[0] if field["kind"] == "line" else []
                    _write_lines(page, ink, field, lines, size, leading)
        document.subset_fonts()
        return document.tobytes(garbage=3, deflate=True)


def _write_lines(page, ink, field, lines, size, leading):
    if field["kind"] == "rows":
        for line, y in zip(lines, field["lines"]):
            baseline = y - (field["gap"] - size) / 2 - size * 0.12
            if field.get("cols"):
                for char, left, right in zip(line, field["cols"], field["cols"][1:]):
                    ink.put(page, char, (left + right - ink.width(char, size)) / 2, baseline, size)
            else:
                ink.put(page, line, field["x0"] + 2, baseline, size)
        return
    height = field["y1"] - field["y0"]
    top = field["y0"] + (2 if height > 60 else max(0, (height - leading * len(lines)) / 2) - (1 if height < 20 else 0))      # 小格子置中，大格子從上面寫
    for index, line in enumerate(lines):
        ink.put(page, line, field["x0"] + 2, top + leading * index + (leading - size) / 2 + size * 0.86, size)


def prefill(detected, label, student, program):
    """系統認得、而且學生已確認的資料先帶好；其他留空白給學生寫。不呼叫 AI、不送到外面。"""
    from app.services.school_form_pdf import latest_essay, student_values
    known, values, used = student_values(student, program), {}, set()
    extra = ((re.compile(r"原學校/科系"), f"{known['school']} {known['department']}"), (re.compile(r"科系名|科名|原就讀學系|.*現就讀學校系別"), known["department"]),
             (re.compile(r"(報考|報名|申請)(系組|學系組|系別|學系).*"), known["target"]), (re.compile(r"畢業學校|原就讀學校"), known["school"]))
    long_fields = [f for f in detected["fields"] if f["kind"] == "rows" or f["kind"] == "box" and f["y1"] - f["y0"] > LONG]
    essay = next((f for f in long_fields if "自傳" in f["label"]), long_fields[0] if "自傳" in label and len(long_fields) == 1 else None)
    if essay:
        values[essay["id"]] = latest_essay(student, program)
    for field in detected["fields"]:
        name = field["label"]
        if field["kind"] == "check" or not name or field is essay:
            continue
        if field.get("slot"):
            key = next((key for pattern, key in SECTIONS if pattern.search(name)), None)
            values[field["id"]] = next(iter((known.get(key) or [])[field["slot"] - 1:]), "")
            continue
        value = next((text for pattern, text in extra if pattern.fullmatch(name)), None) or next(
            (known[key] for pattern, key in IDENTITY if pattern.fullmatch(name)), "")
        if value and (field["page"], name) not in used:         # 同一頁同一個欄位名稱只帶第一格
            used.add((field["page"], name))
            values[field["id"]] = value
    return {key: value for key, value in values.items() if value}


TEXT_MAX = 6000          # 不是學校規定，只是避免貼進整本書


def read(detected, form):
    """只收這張表上有的格子；其他欄位名稱一律不理。"""
    values = {}
    for field in detected["fields"]:
        value = str(form.get(field["id"]) or "").replace("\r\n", "\n").replace("\r", "\n")
        value = "".join(c for c in value if c == "\n" or c.isprintable() or c == "　")
        if field["kind"] == "check":
            value = "1" if value else ""
        elif field["kind"] == "line" and field["y1"] - field["y0"] < 30:
            value = re.sub(r"\s*\n\s*", " ", value).strip()
        if value.strip():
            values[field["id"]] = value[:TEXT_MAX]
    return values


def page_image(content, page):
    """學校那一頁的圖，當填寫畫面的底圖。"""
    import pymupdf
    with pymupdf.open(stream=content, filetype="pdf") as document:
        return document[page].get_pixmap(dpi=160).tobytes("png") if 0 <= page < len(document) else None
