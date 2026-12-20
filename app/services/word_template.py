"""學校的 Word 表變成範本（2026-12-20）：管理員上傳學校的 .docx → 系統在空格放 {{ 姓名 }} 這類標記 → 管理員核准
→ 學生在網頁上填 → 用學校原檔輸出 Word。填寫用 docxtpl。

- 找空格只看版面，不用 AI：畫底線的空白、＿＿＿、□、「限N字」下面的空行、表格裡有欄位標題的空格、寫著「照片」的格子。
- 簽名、日期、身分證字號、電話、地址這些不放標記，印出來自己寫。
- 標記放錯：下載有標記的 Word，用 Word 改好再上傳，就照改好的標記用。
- 沒填的格子輸出時放回學校原本的空白，所以版面不變。
- 範本檔存在上傳資料夾的 word_templates，每次上傳是新的一版，舊的留著；裡面只有學校的空白表，沒有學生資料。
- 上傳的 Word 只認「{{ 名稱 }}」這一種標記，其他寫法（{% %}、運算、點）一律退回，避免有人在檔案裡藏程式。
"""
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from flask import current_app

from app.services.school_form_fields import BOXES, PRIVATE

MAX_FILE = 5 * 1024 * 1024
MAX_UNZIPPED = 50 * 1024 * 1024
MAX_PHOTO = 8 * 1024 * 1024
TEXT_MAX = 1000                     # 不是學校規定，只是避免貼進整篇文章
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CHECKED = "■"
TAG = re.compile(r"\{\{(.*?)\}\}")
HEADING = re.compile(r"^[一二三四五六七八九十]+\s*、")
LIMIT = re.compile(r"限\s*(\d+)\s*字")
PHOTO = re.compile(r"照片|相片|大頭照")
DATE_PART = re.compile(r"\s*[年月日](?!級)")


# ---------- 讀 Word 的版面 ----------

def _blocks(parent, element):
    for child in element.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def _cells(table):
    """每一列的格子：(tc, 從第幾欄開始, 佔幾欄, 是不是上面那格往下合併的)。"""
    rows = []
    for row in table._tbl.tr_lst:
        column, cells = 0, []
        for tc in row.tc_lst:
            merge = tc.tcPr.find(qn("w:vMerge")) if tc.tcPr is not None else None
            cells.append((tc, column, tc.grid_span, merge is not None and merge.get(qn("w:val")) != "restart"))
            column += tc.grid_span
        rows.append(cells)
    return rows


def _text(tc, parent):
    return "\n".join(block.text for block in _blocks(parent, tc) if isinstance(block, Paragraph))


def _clean_label(text):
    text = re.sub(r"[<＜(（【].*?[>＞)）】]", "", text)
    text = re.sub(r"^\s*(?:[一二三四五六七八九十]+\s*、|[(（]?\d+[)）.、．])", "", text)
    return re.sub(r"\s+", "", text).strip("：:；;，,。、※*")


# ---------- 找空格、放標記 ----------

class _Marker:
    def __init__(self):
        self.fields = {}
        self.heading, self.limit = "", None

    def add(self, label, kind, blank, limit=None):
        base = re.sub(r"\W", "", label)[:40] or "空格"
        if base[0].isdigit():
            base = "第" + base
        if kind == "check":
            base = "勾選_" + base
        name, number = base, 2
        while name in self.fields:
            name, number = f"{base}_{number}", number + 1
        self.fields[name] = {"label": label, "kind": kind, "blank": blank, "max": limit}
        return "{{ " + name + " }}"

    def container(self, parent, element, cell=None):
        """一個格子或整份文件；cell 是這一格的欄位標題 {"row", "header", "limit"}。"""
        before = ""
        for block in _blocks(parent, element):
            if isinstance(block, Table):
                self.table(block)
                before = ""
                continue
            text = block.text
            if HEADING.match(text.strip()):
                self.heading = _clean_label(text)
                found = LIMIT.search(text)
                self.limit = int(found.group(1)) if found else None
            if not text.strip() and LIMIT.search(before):      # 「限100字以內」下面的空行
                label = _clean_label(before)
                _put(block, self.add(label, "text", text, int(LIMIT.search(before).group(1))))
            else:
                self.paragraph(block, before, cell)
            before = text

    def table(self, table):
        rows = _cells(table)
        texts = {id(tc): _text(tc, table) for row in rows for tc, *_ in row}
        first = [texts[id(tc)] for tc, *_ in rows[0]] if rows else []
        # 第一列每格都有字（最左上可以空著）才當欄位標題
        headers = ({column: texts[id(tc)] for tc, column, *_ in rows[0]}
                   if len(first) > 1 and all(text.strip() for text in first[1:]) and not any("＿＿" in t or "__" in t for t in first) else {})
        for index, row in enumerate(rows):
            number = texts[id(row[0][0])].strip() if row else ""
            prefix = f"第{number}列" if number.isdigit() else ""
            left = ""
            for tc, column, _span, merged in row:
                text = texts[id(tc)]
                if merged:
                    left = text
                    continue
                header = headers.get(column, "") if index else ""
                title = _clean_label(header)
                limit = LIMIT.search(header)
                cell = {"row": prefix, "header": title, "limit": int(limit.group(1)) if limit else None}
                compact = re.sub(r"\s+", "", text)
                if PHOTO.search(compact) and len(compact) <= 40 and not self.has_photo():
                    paragraphs = [block for block in _blocks(table, tc) if isinstance(block, Paragraph)]
                    tag = self.add("照片", "photo", text)
                    _put(paragraphs[0], tag)
                    for paragraph in paragraphs[1:]:
                        for run in paragraph.runs:
                            run.text = ""
                elif not compact and not tc.findall(".//" + qn("w:drawing")) and not tc.findall(".//" + qn("w:tbl")):
                    beside = _clean_label(left)
                    label = prefix + title if title else beside if 1 < len(beside) <= 20 else ""
                    if label and not PRIVATE.search(label):
                        paragraph = next(block for block in _blocks(table, tc) if isinstance(block, Paragraph))
                        _put(paragraph, self.add(label, "text", paragraph.text, cell["limit"]))
                else:
                    self.container(table, tc, cell)
                left = text

    def has_photo(self):
        return any(field["kind"] == "photo" for field in self.fields.values())

    def paragraph(self, paragraph, before, cell):
        runs = paragraph.runs
        chars = [(char, number, bool(run.underline)) for number, run in enumerate(runs) for char in run.text]
        text = "".join(char for char, *_ in chars)
        spans = _blanks(text, [underlined for *_, underlined in chars])
        if not spans:
            return
        tags, previous = {}, 0
        for start, end, kind in spans:
            blank, after = text[start:end], text[end:]
            if kind == "check":
                label = _clean_label(re.split(rf"[{BOXES}]|\s{{2,}}|[；;]", after.strip())[0])[:30]
                if label and not PRIVATE.search(label):
                    tags[start] = (end, self.add(label, "check", blank))
                continue            # 方框後面的字可能是下一個空格的標題，previous 不動
            label = _clean_label(re.split(rf"[；;{BOXES}]|\s{{2,}}", text[previous:start].rstrip())[-1])
            number = re.match(r"\s*[(（]?(\d+)[)）.、．]", text[previous:start])
            previous = end
            if DATE_PART.match(after) or PRIVATE.search(label):
                continue
            if not label or label == "%":
                if cell and cell["header"]:
                    beside = _clean_label(before)
                    label = cell["row"] + (beside if 0 < len(beside) <= 10 else "") + cell["header"]
                else:
                    beside = _clean_label(before)
                    label = (self.heading or (beside if len(beside) <= 20 else "") or "空格") + (number.group(1) if number else "")
            if PRIVATE.search(label):
                continue
            own_line = not text[:start].strip()
            tag = self.add(label, "text", blank, self.limit if own_line and not cell_header(cell) else None)
            tags[start] = (end, tag)
            hint = next((runs[chars[place][1]] for place in range(start, end) if not text[place].isspace() and text[place] not in "_＿"), None)
            if hint is not None and hint.font.color.rgb is not None:        # 「(無者免填)」在學校的表上是灰字
                self.fields[TAG.match(tag).group(1).strip()]["color"] = str(hint.font.color.rgb)
        for number, run in enumerate(runs):
            new, touched = [], False
            for place, (char, owner, _underlined) in enumerate(chars):
                if owner != number:
                    continue
                inside = next(((start, tag) for start, (end, tag) in tags.items() if start <= place < end), None)
                if inside:
                    touched = True
                    if place == inside[0]:
                        new.append(inside[1])
                else:
                    new.append(char)
            if touched:
                run.text = "".join(new)
                _keep_spaces(run)


def cell_header(cell):
    return bool(cell and cell["header"])


def _keep_spaces(run):
    for node in run._r.findall(qn("w:t")):      # 沒填時要放回一長串空白，Word 預設會吃掉
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _put(paragraph, tag):
    runs = paragraph.runs
    run = runs[0] if runs else paragraph.add_run()
    run.text = tag
    _keep_spaces(run)
    for other in runs[1:]:
        other.text = ""
    if not runs:            # 空行的字型設在段落記號上，照著用，填進去才和旁邊一樣
        mark = paragraph._p.find(f"{qn('w:pPr')}/{qn('w:rPr')}")
        if mark is not None:
            from copy import deepcopy
            run._r.insert(0, deepcopy(mark))
            run._r.rPr.tag = qn("w:rPr")


def _blanks(text, underlined):
    """[(開始, 結束, 種類)]，依位置排好、不重疊。"""
    found = [(m.start(), m.end(), "text") for m in re.finditer(r"[_＿](?:\s*[_＿]){2,}", text)]
    found += [(m.start(), m.end(), "check") for m in re.finditer(rf"[{BOXES}]", text)]
    start = None
    for place in range(len(text) + 1):
        if place < len(text) and underlined[place]:
            start = place if start is None else start
        elif start is not None:
            part = text[start:place]
            # 純空白，或中間寫著「(無者免填)」
            if (not part.strip() and (len(part) > 1 or part == "\t")) or re.fullmatch(r"\s+[(（][^()（）]*[)）]\s*", part):
                found.append((start, place, "text"))
            start = None
    result = []
    for span in sorted(found):
        if not result or span[0] >= result[-1][1]:
            result.append(span)
    return result


def mark(content):
    """沒有標記的學校 Word → (有標記的 Word, 欄位)。"""
    document = Document(io.BytesIO(content))
    marker = _Marker()
    marker.container(document, document.element.body)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue(), marker.fields


# ---------- 檢查上傳的檔、讀標記 ----------

def _open(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            if sum(info.file_size for info in infos) > MAX_UNZIPPED:
                raise ValueError("這個 Word 檔裡的內容太大，請把裡面的大圖拿掉再上傳。")
            names = [info.filename for info in infos]
            if any("vbaproject" in name.lower() for name in names):
                raise ValueError("這個 Word 檔裡有巨集，系統不收。請在 Word 另存成一般的 .docx。")
            if "word/document.xml" not in names:
                raise ValueError("這不是 Word 檔，請上傳學校的 .docx 原檔。")
            parts = [archive.read(name).decode("utf-8", "replace") for name in sorted(names, key=lambda n: n != "word/document.xml")
                     if re.fullmatch(r"word/[^/]+\.xml", name)]
        Document(io.BytesIO(content))
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError) as reason:
        raise ValueError("這個 Word 檔打不開（可能有密碼或壞掉了），請重新下載一次。") from reason
    return parts


def tags(content):
    """檔案裡的標記名稱，依順序、不重複；寫法不對丟 ValueError。"""
    names = []
    for part in _open(content):
        text = re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", part))
        if re.search(r"\{[%#]|[%#]\}", text):
            raise ValueError("這個檔案裡有系統不認得的標記（{% 或 {#）。只能用 {{ 名稱 }} 這一種。")
        for raw in TAG.findall(text):
            name = raw.strip()
            if not name.isidentifier() or len(name) > 60:
                raise ValueError(f"標記「{raw.strip()[:30]}」的寫法不對：名稱只能用中文、英文、數字和底線，不能有空格，也不能用數字開頭。")
            if name not in names:
                names.append(name)
        if "{{" in TAG.sub("", text) or "}}" in TAG.sub("", text):
            raise ValueError("有一個標記少了括號，請檢查每個標記前後都是兩個大括號，像 {{ 姓名 }}。")
    return names


def prepare(content, known=None):
    """檢查上傳的 Word。已經有標記就照用；沒有就自動找空格。回傳 (有標記的 Word, 欄位, 是不是自動放的)。"""
    names, auto = tags(content), False
    if names:
        fields = {name: (known or {}).get(name) or _guess(name) for name in names}
    else:
        try:
            content, fields = mark(content)
        except ValueError:
            raise
        except Exception as reason:     # 很特殊的版面：請管理員自己放標記，不要讓整頁壞掉
            current_app.logger.exception("Word 範本找空格失敗")
            raise ValueError("這張表的版面系統看不懂，請用 Word 在要填的地方打上 {{ 姓名 }} 這樣的標記再上傳。") from reason
        auto = True
        if not fields:
            raise ValueError("在這個檔案裡找不到可以填的空格。請確認是空白表，或用 Word 在要填的地方打上 {{ 姓名 }} 這樣的標記再上傳。")
    try:
        render(content, fields, {})
    except Exception as reason:
        raise ValueError("這個檔案的標記沒辦法使用，請檢查標記有沒有打在同一行、前後都有兩個大括號。") from reason
    return content, fields, auto


def _guess(name):
    """管理員自己加的標記。"""
    kind = "check" if name.startswith("勾選") else "photo" if PHOTO.search(name) else "text"
    label = re.sub(r"_\d+$", "", name).removeprefix("勾選").strip("_").replace("_", " ") or name
    return {"label": label, "kind": kind, "blank": "□" if kind == "check" else "　" * 5, "max": None}


# ---------- 輸出 ----------

def _put_hints_back(content, hints):
    """沒填的「(無者免填)」照學校原本的顏色放回去；不能整格變色，因為旁邊的底線是黑的。"""
    from copy import deepcopy
    from docx.shared import RGBColor
    from docx.text.run import Run
    document = Document(io.BytesIO(content))
    for node in list(document.element.body.iter(qn("w:r"))):
        run = Run(node, document)
        name = next((name for name in hints if TAG.fullmatch(run.text.strip()) and run.text.strip()[2:-2].strip() == name), None)
        if name is None:
            continue
        blank, color = hints[name]
        before, hint, after = re.fullmatch(r"(\s*)(.*?)(\s*)", blank, re.S).groups()
        for text, tint in ((before, None), (hint, color), (after, None)):
            if text:
                copy = deepcopy(node)
                node.addprevious(copy)
                piece = Run(copy, document)
                piece.text = text
                _keep_spaces(piece)
                if tint:
                    piece.font.color.rgb = RGBColor.from_string(tint)
        node.getparent().remove(node)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def render(content, fields, values, photo=None):
    """把內容填進有標記的 Word；沒填的放回學校原本的空白。"""
    from docx.shared import Cm
    from docxtpl import DocxTemplate, InlineImage
    from jinja2.sandbox import SandboxedEnvironment
    hints = {name: (field["blank"], field["color"]) for name, field in fields.items() if field.get("color") and not values.get(name)}
    if hints:
        content = _put_hints_back(content, hints)
    template, context = DocxTemplate(io.BytesIO(content)), {}
    for name, field in fields.items():
        value = values.get(name) or ""
        if field["kind"] == "check":
            context[name] = CHECKED if value else field["blank"]
        elif field["kind"] == "photo":
            context[name] = InlineImage(template, io.BytesIO(photo), width=Cm(3)) if photo else field["blank"]
        else:
            context[name] = value or field["blank"]
    template.render(context, SandboxedEnvironment(autoescape=True))
    stream = io.BytesIO()
    template.save(stream)
    return stream.getvalue()


def check_photo(filename, content):
    """照片只用來放進這一次下載的 Word，不會存起來。回傳轉正、縮小過的 JPEG。"""
    from PIL import Image, ImageOps
    from app.services import input_guard
    if not str(filename or "").lower().endswith((".jpg", ".jpeg", ".png")):
        raise ValueError("照片只接受 JPG 或 PNG，請換一個檔案")
    if len(content) > MAX_PHOTO:
        raise ValueError("照片超過 8 MB，請先縮小再選")
    input_guard.check_file_content(filename, content)
    try:
        image = Image.open(io.BytesIO(content))
        if image.width * image.height > 50_000_000:
            raise ValueError("照片的尺寸太大，請先縮小再選")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except ValueError:
        raise
    except Exception as reason:
        raise ValueError("這張照片打不開，請換一張") from reason
    image.thumbnail((1200, 1600))
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=88, dpi=(300, 300))
    return stream.getvalue()


# ---------- 網頁上的紙 ----------

def view(content, fields):
    """照 Word 的順序整理成畫面用的資料：段落與表格，空格換成欄位名稱。"""
    document = Document(io.BytesIO(content))

    def paragraph(block):
        parts, text, bold = [], "", next((bool(run.bold) for run in block.runs if run.text.strip()), False)
        for number, piece in enumerate(TAG.split(block.text)):
            if number % 2:
                name = piece.strip()
                parts.append({"field": name} if name in fields else {"text": piece})
            elif piece:
                parts.append({"text": piece})
        return {"type": "p", "parts": parts, "bold": bold, "align": {1: "center", 2: "right"}.get(block.alignment)}

    def blocks(parent, element):
        return [table(block) if isinstance(block, Table) else paragraph(block) for block in _blocks(parent, element)]

    def table(block):
        rows = _cells(block)
        result = []
        for index, row in enumerate(rows):
            cells = []
            for tc, column, span, merged in row:
                if merged:
                    continue
                down = 1
                for below in rows[index + 1:]:
                    if not any(place == column and continued for _tc, place, _span, continued in below):
                        break
                    down += 1
                cells.append({"span": span, "down": down, "blocks": blocks(block, tc)})
            result.append(cells)
        return {"type": "table", "rows": result}

    return blocks(document, document.element.body)


# ---------- 帶入學生已確認的資料 ----------

_OTHERS = re.compile(r"組員|隊員|老師|家長|監護|推薦|聯絡人|單位|公司")
_SOURCES = (
    ("name", re.compile(r"^(第1列)?(申請者|考生|學生|報考人|申請人)?(中文)?姓名$")),
    ("school", re.compile(r"^(原)?(就讀|畢業|畢\(?肄\)?業|就讀\(?畢業\)?)學校(名稱)?$|^學校名稱$")),
    ("department", re.compile(r"^(原)?(就讀|畢業)?(科別|科系|系科)(名稱)?$")),
    ("target", re.compile(r"^(報考|報名|申請)(系組|學系組|系別|系所|學系)(名稱)?$")),
    ("courses", re.compile(r"修課紀錄")),
    ("project_title", re.compile(r"(專題|作品集).*名稱")),
    ("project_summary", re.compile(r"重要成果簡述")),
    ("others", re.compile(r"多元表現")),
    ("club", re.compile(r"社團")), ("language", re.compile(r"語言|語文")),
    ("work", re.compile(r"工作經[驗歷]|實習")), ("special", re.compile(r"競賽|獲獎|證照")),
)


def prefill(fields, student, program):
    """認得名稱的格子帶學生已確認的資料；其他留空白給學生寫，不猜、不用 AI。"""
    from app.services import school_form_answers
    from app.services.school_form_pdf import student_values
    known, ready = student_values(student, program), school_form_answers.defaults(student, program)
    lists = {"name": [known["name"]], "school": [known["school"]], "department": [known["department"]], "target": [known["target"]],
             "courses": ready["courses"], "others": ready["others"],
             "project_title": [row["title"] for row in ready["projects"]], "project_summary": [row["summary"] for row in ready["projects"]],
             **{key: known[key] for key in ("club", "language", "work", "special")}}
    values, used = {}, {}
    for name, field in fields.items():
        label = re.sub(r"\s", "", field["label"])
        if field["kind"] != "text" or _OTHERS.search(label) or "免填" in field["blank"] and "簡述" not in label:
            continue
        source = next((key for key, pattern in _SOURCES if pattern.search(label)), None)
        if source:
            place = 0 if source in {"name", "school", "department", "target"} else used.get(source, 0)
            used[source] = place + 1
            if place < len(lists[source]) and lists[source][place]:
                values[name] = str(lists[source][place])[:field["max"] or TEXT_MAX]
    return values


def read(fields, form):
    """只收這張表上有的格子；照片另外處理。"""
    return {name: str(form.get(f"f_{number}") or "") for number, (name, field) in enumerate(fields.items()) if field["kind"] != "photo"}


def clean(fields, values):
    """檢查過才存；不合的丟 ValueError，文字直接給學生看。"""
    result = {}
    for name, value in values.items():
        field = fields[name]
        if field["kind"] == "check":
            if value:
                result[name] = "1"
            continue
        value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff]", "", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
        most = field["max"] or TEXT_MAX
        if len(value) > most:
            raise ValueError(f"「{field['label']}」最多 {most} 個字，現在是 {len(value)} 個字")
        if value:
            result[name] = value
    return result


# ---------- 範本的存放與版本 ----------

def _folder(program, item):
    """同一所學校、同一學年度、同一個檔案的表共用一份範本（例：北商兩個管道都用同一張表 A）。"""
    which = (item.get("url") or "").split("#")[0] or f"{program.program_code}|{item['label']}"
    name = hashlib.sha256(f"{program.admission_year}|{program.school_name}|{which}".encode()).hexdigest()[:32]
    return Path(current_app.config["UPLOAD_FOLDER"]) / "word_templates" / name


def _index(folder):
    try:
        return json.loads((folder / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"approved": None, "versions": []}


def _save_index(folder, data):
    partial = folder / "index.tmp"          # 先寫暫存檔再改名：寫到一半中斷也不會留下壞檔
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.replace(folder / "index.json")


def history(program, item):
    """{"approved": 使用中的版本, "versions": [舊到新]}。"""
    return _index(_folder(program, item))


def add(program, item, filename, content, actor):
    """存成新的一版，還沒核准；回傳那一版。"""
    folder = _folder(program, item)
    data = _index(folder)
    known = {}
    for version in data["versions"]:            # 管理員改過標記再上傳：同名標記沿用原本的空白長度與字數
        known.update(version["fields"])
    marked, fields, auto = prepare(content, known)
    folder.mkdir(parents=True, exist_ok=True)
    number = len(data["versions"]) + 1
    (folder / f"{number}.docx").write_bytes(marked)
    version = {"number": number, "file": str(filename or "")[:120], "auto": auto, "fields": fields, "by": actor.display_name,
               "at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    data["versions"].append(version)
    _save_index(folder, data)
    return version


def load(program, item, number):
    """(有標記的 Word, 那一版的資料)；沒有回傳 None。"""
    folder = _folder(program, item)
    version = next((row for row in _index(folder)["versions"] if row["number"] == number), None)
    path = folder / f"{number}.docx"
    return (path.read_bytes(), version) if version and path.is_file() else None


def approve(program, item, number):
    """number 是 None：停用範本，學生改回原本的填法。"""
    folder = _folder(program, item)
    data = _index(folder)
    if number is not None and load(program, item, number) is None:
        raise ValueError("找不到這一版範本。")
    if not folder.is_dir():
        return
    data["approved"] = number
    _save_index(folder, data)


def approved(program, item):
    """核准使用中的範本 {"content", "fields", "key", "number"}；沒有回傳 None。"""
    number = history(program, item)["approved"]
    found = load(program, item, number) if number else None
    if not found:
        return None
    content, version = found
    sign = hashlib.sha256("|".join(version["fields"]).encode()).hexdigest()[:16]
    # 標記換了代號就不同：學生之前寫的留著，但不會填錯格子
    return {"content": content, "fields": version["fields"], "key": f"word:{sign}", "number": number}


def values_for(template, student, program):
    """學生存過就用存的，沒存過用已確認的資料。"""
    from app.services import school_form_answers
    old = school_form_answers.saved(student, program, template["key"])
    return old["values"] if old else prefill(template["fields"], student, program)
