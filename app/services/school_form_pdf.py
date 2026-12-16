"""把學生已確認的資料填進「印在簡章裡的 PDF 空白表」（2026-12-12 指導老師：學校有附件格式，就要用它的格式）。

不是重畫一張表，是在學校原始那一頁的空格裡寫字，學校印的線、標題、說明文字都不動。
不認學校、只認欄位：看空白表上印什麼欄位名稱，就填什麼資料，所以新學年度、新學校的表不用改程式。
目前認得三種空格：
1. 身分欄：姓名、原就讀學校、科系、報考系別（格子在右邊，或欄位名稱後面有底線）。
2. 分項欄：「社團參與」「語文能力」「工作經驗」「特殊表現」這類格子，裡面印好 1. 2. 3. 的，一行填一項。
3. 自傳表：把學生最新一版自傳寫進橫線格或大空白格；寫不下就照同一張表加頁。

不填的：身分證字號、出生日期、報名編號、名次、簽名、日期、勾選。這些要學生自己確認。
一個空格都沒填到時回傳 None，只給原始空白表。
"""
import re
import unicodedata
from pathlib import Path

FONT_SIZE = 11
MAX_PAGES = 4        # 自傳寫不下時，最多照原表加到幾頁
INK = (0.05, 0.15, 0.45)     # 深藍色：和學校印的黑字分得出來，學生核對時看得到哪些是系統帶入的

IDENTITY = (
    (re.compile(r"(考生|申請者|申請人|學生|中文)?姓名"), "name"),
    (re.compile(r"(原|現|目前)?(就讀|畢業|畢業或現就讀|畢\(?肄\)?業)?學校(名稱)?"), "school"),
    (re.compile(r"(原就讀|就讀|畢業|畢業或現就讀)(學校)?(科系|系科|科別|系別|系所)(名稱)?|科系"), "department"),
    (re.compile(r"(報考|報名|申請|志願)(系別|系所|學系|科系|系組|校系)"), "target"),
)
SECTIONS = (
    (re.compile(r"社團|幹部|課外活動"), "club"),
    (re.compile(r"語文|外語|英文能力"), "language"),
    (re.compile(r"工作經[驗歷]|實習|志工|服務學習"), "work"),
    (re.compile(r"特殊表現|特殊才能|競賽|證照|獲獎|得獎|優良表現"), "special"),
    (re.compile(r"專題|作品"), "project"),
)
LANGUAGE = re.compile(r"英檢|多益|TOEIC|TOEFL|托福|雅思|IELTS|GEPT|日檢|JLPT|日語|英語|英文|韓檢|TOPIK|語文|語言能力", re.I)


def _plain(text):
    return re.sub(r"[\s：:（）()、]", "", unicodedata.normalize("NFKC", text or ""))


def _font():
    """微軟正黑體；沒有的主機用內建中文字型。

    不用標楷體：它在字型檔裡標成「等寬」，寫進 PDF 時字距只剩一半，字會疊在一起。"""
    import pymupdf
    path = Path("C:/Windows/Fonts/msjh.ttc")
    if path.exists():
        return pymupdf.Font(fontfile=str(path))
    return pymupdf.Font("china-t")


class _Grid:
    """從頁面上的線條算出「某個位置在哪一格」。"""

    def __init__(self, page):
        self.horizontal, self.vertical = [], []
        for drawing in page.get_drawings():
            for item in drawing["items"]:
                if item[0] == "l":
                    self._add(min(item[1].x, item[2].x), min(item[1].y, item[2].y),
                              max(item[1].x, item[2].x), max(item[1].y, item[2].y))
                elif item[0] == "re":
                    r = item[1]
                    if r.width < 3 or r.height < 3:
                        self._add(r.x0, r.y0, r.x1, r.y1)
                    elif drawing.get("color"):     # 有框線的方框：四邊各算一條線
                        self._add(r.x0, r.y0, r.x1, r.y0)
                        self._add(r.x0, r.y1, r.x1, r.y1)
                        self._add(r.x0, r.y0, r.x0, r.y1)
                        self._add(r.x1, r.y0, r.x1, r.y1)
        for image in page.get_image_info():        # 有的簡章橫線是用很扁的小圖畫的（例如明新的自傳格）
            x0, y0, x1, y1 = image["bbox"]
            if y1 - y0 < 3:
                self._add(x0, y0, x1, y1)
        self.horizontal, self.vertical = self._join(self.horizontal), self._join(self.vertical)

    def _add(self, x0, y0, x1, y1):
        if y1 - y0 < 3 <= x1 - x0 or (y1 - y0 < 3 and x1 - x0 >= y1 - y0):
            self.horizontal.append([(y0 + y1) / 2, x0, x1])
        elif x1 - x0 < 3:
            self.vertical.append([(x0 + x1) / 2, y0, y1])

    @staticmethod
    def _join(lines):
        """虛線、分段畫的線接成一條。"""
        joined, rows = [], []
        for line in sorted(lines):      # 位置差不到 2 點的算同一條，再由左到右接
            if rows and line[0] - rows[-1][0][0] < 2:
                rows[-1].append(line)
            else:
                rows.append([line])
        for position, start, end in (line for row in rows for line in sorted(row, key=lambda line: line[1])):
            if joined and abs(joined[-1][0] - position) < 2.5 and start - joined[-1][2] < 4:
                joined[-1][2] = max(joined[-1][2], end)
            else:
                joined.append([position, start, end])
        return [line for line in joined if line[2] - line[1] > 8]

    def cell(self, x, y):
        """包住這一點的格子 (x0, y0, x1, y1)；四邊沒有都被線圍住就回傳 None。"""
        left = [p for p, a, b in self.vertical if p <= x and a - 2 <= y <= b + 2]
        right = [p for p, a, b in self.vertical if p > x and a - 2 <= y <= b + 2]
        top = [p for p, a, b in self.horizontal if p <= y and a - 2 <= x <= b + 2]
        bottom = [p for p, a, b in self.horizontal if p > y and a - 2 <= x <= b + 2]
        return (max(left), max(top), min(right), min(bottom)) if left and right and top and bottom else None


def _inside(words, cell):
    return [w for w in words if cell[0] <= (w[0] + w[2]) / 2 <= cell[2] and cell[1] <= (w[1] + w[3]) / 2 <= cell[3]]


def _wrap(text, font, size, width):
    """照寬度斷行；行首不放標點。"""
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for char in paragraph:
            if line and font.text_length(line + char, size) > width and char not in "，。、；：！？）」』":
                lines.append(line)
                line = ""
            line += char
        if line:
            lines.append(line)
    return lines


class _Writer:
    def __init__(self, page, font):
        import pymupdf
        self.page, self.font, self.count = page, font, 0
        self.writer = pymupdf.TextWriter(page.rect, color=INK)

    def line(self, text, x, baseline, width, size=FONT_SIZE, minimum=7.5):
        """寫一行；太長先縮小，縮到最小還放不下就截斷加「…」。"""
        while size > minimum and self.font.text_length(text, size) > width:
            size -= 0.5
        if self.font.text_length(text, size) > width:
            while text and self.font.text_length(text + "…", size) > width:
                text = text[:-1]
            text += "…"
        self.writer.append((x, baseline), text, font=self.font, fontsize=size)
        self.count += 1

    def save(self):
        if self.count:
            self.writer.write_text(self.page)


def _fill_identity(writer, grid, words, values):
    for word in words:
        label = _plain(word[4])
        key = next((key for pattern, key in IDENTITY if pattern.fullmatch(label)), None)
        if not key or not values.get(key):
            continue
        middle = (word[1] + word[3]) / 2
        cell = grid.cell((word[0] + word[2]) / 2, middle)
        if cell and cell[2] - cell[0] < writer.page.rect.width * 0.6:    # 欄位名稱在格子裡：填右邊那一格
            target = grid.cell(cell[2] + 4, middle)
            if target and target[2] - target[0] > 30 and not _inside(words, target):
                writer.line(values[key], target[0] + 5, (target[1] + target[3]) / 2 + FONT_SIZE * 0.35, target[2] - target[0] - 10)
            continue
        # 欄位名稱後面是底線：寫在底線上方
        rule = next((line for line in sorted(grid.horizontal, key=lambda line: line[1])
                     if -4 <= line[0] - word[3] <= 6 and -4 <= line[1] - word[2] <= 12), None)
        if rule and not any(rule[1] - 2 <= w[0] < rule[2] and abs((w[1] + w[3]) / 2 - middle) < 6 for w in words if w is not word):
            start = max(rule[1], word[2]) + 2
            writer.line(values[key], start, rule[0] - 2.5, rule[2] - start - 1)


def _fill_sections(writer, grid, words, values):
    done = set()
    for word in words:
        cell = grid.cell((word[0] + word[2]) / 2, (word[1] + word[3]) / 2)
        if cell is None or cell in done:
            continue
        done.add(cell)
        title = "".join(_plain(w[4]) for w in sorted(_inside(words, cell), key=lambda w: (round(w[1]), w[0])))
        key = next((key for pattern, key in SECTIONS if pattern.search(title)), None)
        if not key or len(title) > 14 or not values.get(key):
            continue
        body = grid.cell(cell[2] + 4, (cell[1] + cell[3]) / 2)
        if body is None:
            continue
        slots = sorted((w for w in _inside(words, body) if re.fullmatch(r"\d{1,2}[.．、]", w[4].strip())), key=lambda w: w[1])
        for slot, text in zip(slots, values[key]):
            writer.line(text, slot[2] + 4, slot[3] - 2.5, body[2] - slot[2] - 10)


def _essay_area(page, grid, words):
    """自傳要寫在哪裡：("rows", [每一橫格]) 或 ("box", 大空白格)；找不到回傳 None。"""
    middle, cells = page.rect.width / 2, []
    edges = sorted(p for p, a, b in grid.horizontal if a <= middle <= b)
    for y in edges:
        cell = grid.cell(middle, y + 4)
        if cell and cell not in cells and cell[3] - cell[1] > 12 and not _inside(words, cell):
            cells.append(cell)
    rows = [cell for cell in cells if cell[3] - cell[1] < 45]
    if len(rows) >= 8:
        return "rows", rows
    boxes = [cell for cell in cells if cell[3] - cell[1] > 120]
    return ("box", max(boxes, key=lambda cell: cell[3] - cell[1])) if boxes else None


def _write_essay(writer, area, text):
    """把自傳寫進一頁，回傳寫不下的部分。"""
    kind, place = area
    if kind == "rows":
        slots = [(row[0] + 6, row[3] - (row[3] - row[1] - FONT_SIZE) / 2 - 2) for row in place]
        width = place[0][2] - place[0][0] - 12
    else:
        step = FONT_SIZE * 1.6
        slots = [(place[0] + 8, place[1] + 8 + FONT_SIZE + index * step)
                 for index in range(int((place[3] - place[1] - 20) / step))]
        width = place[2] - place[0] - 16
    lines = _wrap(text, writer.font, FONT_SIZE, width - FONT_SIZE)     # 留一個字給行尾標點
    for (x, baseline), line in zip(slots, lines):
        writer.writer.append((x, baseline), line, font=writer.font, fontsize=FONT_SIZE)
        writer.count += 1
    return lines[len(slots):]


def fill_pdf(content, values, essay=""):
    """content：空白表 PDF；values：{"name", "school", "department", "target"} 與各分項的文字清單；essay：自傳全文。"""
    import pymupdf
    font = _font()
    with pymupdf.open(stream=content, filetype="pdf") as document:
        filled, number = 0, 0
        while number < len(document):
            page = document[number]
            words, grid = page.get_text("words"), _Grid(page)
            area = _essay_area(page, grid, words) if essay else None
            if area:
                document.fullcopy_page(number)      # 先留一張還沒寫的，寫不下時當下一頁
            page = document[number]
            writer = _Writer(page, font)
            _fill_identity(writer, grid, words, values)
            _fill_sections(writer, grid, words, values)
            rest = _write_essay(writer, area, essay) if area else []
            writer.save()                           # 要先寫進去再調整頁序，頁面一動這一頁的參照就失效
            filled += writer.count
            if area:
                essay = "\n".join(rest) if number + 1 < MAX_PAGES else ""
                if essay:
                    document.move_page(len(document) - 1, number + 1)
                else:
                    document.delete_page(len(document) - 1)
            number += 1
        if not filled:
            return None
        document.subset_fonts()
        return document.tobytes(garbage=3, deflate=True)


def student_values(student, program):
    """學生已確認、而且願意放進備審的資料，整理成空白表認得的欄位。不呼叫 AI、不送到外面。"""
    from app.services import package_exclusion
    from app.services.package_service import _confirmed_credentials, _confirmed_records
    from app.services.school_form_fill import DEPARTMENT_NAME, SCHOOL_NAME
    required = package_exclusion.required_keys(program)

    def record_line(record):
        detail = re.sub(r"\s+", " ", record.achievement or record.role or "").strip()
        return f"{record.title}{'：' + detail if detail else ''}"

    records = _confirmed_records(student, None, required)[::-1]       # 最近的排前面
    by = lambda *names: [record_line(r) for r in records if r.category in names]     # noqa: E731
    credentials = _confirmed_credentials(student, required)[::-1]
    line = lambda c: f"{c.credential_name}{'（' + str(c.issue_date.year - 1911) + ' 年取得）' if c.issue_date else ''}"   # noqa: E731
    return {
        "name": student.display_name, "school": SCHOOL_NAME, "department": DEPARTMENT_NAME, "target": program.department_name,
        "club": by("leadership", "activity"),
        "language": [line(c) for c in credentials if LANGUAGE.search(c.credential_name)],
        "work": by("internship") + by("service"),
        "special": by("competition", "award") + [line(c) for c in credentials if not LANGUAGE.search(c.credential_name)],
        "project": by("project", "coursework"),
    }


def latest_essay(student, program):
    from app.services import autobiography_service
    draft = autobiography_service.latest_draft(student, program)
    if not draft:
        return ""
    texts = (paragraph.get("text", "") for paragraph in draft.content_json.get("paragraphs", []))
    return "\n".join("　　" + re.sub(r"\s*\n\s*", "", text.strip()) for text in texts if text.strip())
