"""產出完整備審資料（Word，正式排版）。

版面參考學長姐的備審與學校的實習履歷格式（只參考版面，不引用內容）：
封面（目標學校校徽）→ 目錄（章名＋配分，不放頁碼）→ 固定順序的章節（11-30 組員改版，12-01 使用者決定照這個設計）。
證照章節開頭有「課程與證照對照」表；各章節附已確認的資料與佐證圖片（兩欄圖片格）。
內容只用學生已確認的資料；導師還沒確認時，內頁頁首與每章開頭會註明。
"""

from io import BytesIO
from functools import lru_cache
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import UnrecognizedImageError
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageOps

from app.models import (CourseRule, CredentialRecord, CurriculumCourse, CurriculumVersion, LearningCourseRecord,
                        PackageReview, Portfolio)
from app.services import autobiography_images, autobiography_layouts, package_exclusion, storage_service
from app.services.autobiography_service import (
    CONFIRMED_PORTFOLIO_STATUSES, PAPER_IDENTITY_LIMITS, clean_paragraph_format, latest_draft, paper_credential_images_for,
    paper_materials_for, paper_notes_for, photo_parts,
)
from app.services.file_preview import preview_kind
from app.services.admission_required_forms import chapter_order_for, note_page_label, required_forms
from app.services import prospectus_toc
from app.services.admission_service import shown_highlights
from app.services.gap_service import CHAPTERS, analyze_gap, chapter_order

UNCONFIRMED_HEADER = "【尚未經導師確認】"

BODY_FONT = "標楷體"  # 學校公文與學長姐範例都用標楷體
LATIN_FONT = "Times New Roman"

RESUME_SECTIONS = (
    ("competitions", "競賽紀錄", "07"),
    ("credentials", "專業證照", "06"),
    ("leaderships", "幹部經驗", "09"),
    ("projects", "專題與作品集", "08"),
)
RESUME_ITEM_LIMIT = 3
LEVEL_RANK = {"甲級": 3, "乙級": 2, "丙級": 1}


def _resume_pick(key, items):
    """簡歷表一類最多列 3 項（一頁放得下）。12-01 備審下載實測：證照照日期取前 3 張，舊的丙級把乙級擠掉了；
    證照改成等級高的先列（甲＞乙＞丙），同等級照原順序。其他類照原順序。"""
    if key != "credentials":
        return list(items)
    def rank(item):
        text = f"{item.get('detail', '')}{item.get('title', '')}"
        return max((value for level, value in LEVEL_RANK.items() if level in text), default=0)
    return sorted(items, key=rank, reverse=True)   # sorted 是穩定排序，同等級保留原順序


CREDENTIAL_PHOTO_WIDTH = 7.2
CREDENTIAL_PHOTO_HEIGHT = 4.8


# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def package_chapters(program):
    resume = {"code": "resume", "title": "簡歷表", "weight": 0, "keys": ()}
    if prospectus_toc.plan(program) is not None:      # 12-17：照這個校系簡章的項目排
        plain = [{"code": code, "title": "求學歷程" if code == "03" else title, "keys": keys, "weight": 0}
                 for code, title, keys in CHAPTERS if code != "01"]
        return prospectus_toc.arrange(program, [resume] + plain)
    chapters = [resume] + [
        {**chapter, "title": "求學歷程"} if chapter["code"] == "03" else chapter
        for chapter in chapter_order(program) if chapter["code"] != "01"
    ]
    order = chapter_order_for(program)
    if order:
        # 北商資管 116 技優甄審：簡章指定的章節順序。12-12 起指定表件改存資料表，
        # 別的學校有指定表件不代表要用北商的順序，所以順序另外判斷。
        positions = {code: index for index, code in enumerate(order)}
        chapters.sort(key=lambda chapter: positions.get(chapter["code"], len(order)))
    else:
        chapters.sort(key=lambda chapter: "01" if chapter["code"] == "resume" else chapter["code"])
    return chapters


# 課程名稱關鍵字 → （學到的能力, 可對應的證照與成果關鍵字）。
# 只是通用的資管科課程常識；有管理員確認的修業科目表時，再加上表上「備註」寫的對應證照，
# 管理員在課程規則填的「能力領域」優先於這裡的說明。
COURSE_SKILLS = [
    ("計算機概論", "電腦基本操作、文書與試算表處理", ["電腦軟體應用", "文書處理", "MOS", "數位素養"]),
    ("程式設計", "程式邏輯與問題解決", ["程式", "APCS", "Python", "C++", "Java", "軟體設計"]),
    ("網頁", "網頁版面設計與前端程式", ["網頁設計", "網頁"]),
    ("資料庫", "資料庫設計與 SQL 查詢", ["資料庫", "SQL"]),
    ("網路", "網路架設與管理", ["網路架設"]),
    ("硬體", "電腦硬體組裝與維修", ["硬體裝修"]),
    ("管理資訊系統", "資訊系統規劃與企業應用", ["ERP", "資訊管理"]),
    ("系統分析", "需求訪談與系統設計", ["系統分析"]),
    ("會計", "會計帳務處理", ["會計"]),
    ("多媒體", "影像與多媒體編輯", ["多媒體", "影像處理"]),
    ("英文", "英語溝通", ["英檢", "多益", "TOEIC"]),
]


# 學生對某校系最新一次備審資料審查結果
# 讀寫的資料表：備審審查紀錄
# 很多功能都會用到（共 25 個功能），改這裡會影響全站，改之前先跑完整測試
def latest_review(student, program):
    return (PackageReview.query.filter_by(student_id=student.id, rule_version_id=program.id)
            .order_by(PackageReview.requested_at.desc(), PackageReview.id.desc()).first())


def _semester_text(year, semester):
    parts = []
    if year:
        parts.append(f"專{'一二三四五'[year - 1]}" if 1 <= year <= 5 else f"{year} 學年度")
    if semester:
        parts.append({1: "上學期", 2: "下學期"}.get(semester, str(semester)))
    return " ".join(parts)


# ---------- 版面工具 ----------

def _font(run, size=None, bold=None, color=None):
    run.font.name = LATIN_FONT
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), BODY_FONT)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color:
        run.font.color.rgb = color
    return run


RED = RGBColor(0xB0, 0x2A, 0x2A)


def _setup_styles(document):
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "List Bullet"):
        style = document.styles[name]
        style.font.name = LATIN_FONT
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for theme_attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(theme_attr), None)
        fonts.set(qn("w:eastAsia"), BODY_FONT)
        if name != "Normal":
            style.font.color.rgb = RGBColor(0, 0, 0)
    normal = document.styles["Normal"]
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.25
    document.styles["Heading 1"].font.size = Pt(18)
    document.styles["Heading 2"].font.size = Pt(14)


def _add_field(paragraph, instruction, placeholder="", size=None):
    """插入由 Word 更新的頁尾頁碼欄位。"""
    def char(kind):
        element = OxmlElement("w:fldChar")
        element.set(qn("w:fldCharType"), kind)
        if kind == "begin":
            element.set(qn("w:dirty"), "true")
        paragraph.add_run()._r.append(element)

    char("begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    paragraph.add_run()._r.append(instr)
    char("separate")
    _font(paragraph.add_run(placeholder or " "), size=size)
    char("end")


def _update_fields_on_open(document):
    element = OxmlElement("w:updateFields")
    element.set(qn("w:val"), "true")
    document.settings.element.append(element)


def _bookmark(paragraph, name, bookmark_id):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert(1 if paragraph._p.pPr is not None else 0, start)
    paragraph._p.append(end)


def _centered(document, text, size, bold=False, space_after=6, color=None):
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(space_after)
    _font(paragraph.add_run(text), size=size, bold=bold, color=color)
    return paragraph


def _note(document, text):
    """醒目的提醒文字（未確認、缺資料）。"""
    paragraph = document.add_paragraph()
    _font(paragraph.add_run(text), size=11, bold=True, color=RED)
    return paragraph


def _table(document, headers, rows, widths=None):
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(table.rows[0].cells, headers):
        _font(cell.paragraphs[0].add_run(text), size=11, bold=True)
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        shading = OxmlElement("w:shd")
        shading.set(qn("w:val"), "clear")
        shading.set(qn("w:fill"), "E7E6E6")
        cell._tc.get_or_add_tcPr().append(shading)
    for values in rows:
        for cell, text in zip(table.add_row().cells, values):
            _font(cell.paragraphs[0].add_run(str(text)), size=11)
    if widths:
        for row in table.rows:
            for cell, width in zip(row.cells, widths):
                cell.width = Cm(width)
    document.add_paragraph()
    return table


def _add_grid_picture(run, path, *, max_width=7.2, max_height=None):
    if max_height is not None:
        with Image.open(path) as source:
            max_width = min(max_width, max_height * source.width / source.height)
    width = Cm(max_width)
    try:
        run.add_picture(str(path), width=width)
    except UnrecognizedImageError:
        # 有些檔名是 .png 的證照實際上是 WebP，瀏覽器可看，Word 需要轉成 PNG。
        stream = BytesIO()
        with Image.open(path) as source, ImageOps.exif_transpose(source).convert("RGBA") as picture:
            picture.save(stream, format="PNG")
        stream.seek(0)
        run.add_picture(stream, width=width)


def _image_grid(document, images, *, bordered=True, columns=2, max_height=None):
    """兩欄圖片格，每格下方寫名稱（學校履歷格式的證照／競賽頁）。images：[(路徑, 說明)]，路徑是 None 的略過。"""
    images = [(path, caption) for path, caption in images if path]
    if not images:
        return
    table = document.add_table(rows=0, cols=columns)
    if bordered:
        table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for start in range(0, len(images), columns):
        row = table.add_row()
        if max_height is not None:
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for cell, (path, caption) in zip(row.cells, images[start:start + columns]):
            picture = cell.paragraphs[0]
            picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
            try:
                _add_grid_picture(picture.add_run(), path, max_height=max_height)
            except Exception:  # 圖檔壞掉或格式不支援：留文字，不讓整份文件失敗
                _font(picture.add_run("（佐證圖片無法放入，請另附）"), size=10)
            label = cell.add_paragraph()
            label.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _font(label.add_run(caption), size=10)
    document.add_paragraph()


def _image_path(file_path, display_name):
    if not file_path or preview_kind(display_name) != "image":
        return None
    return storage_service.local_path_or_none(file_path)


# ---------- 資料（都只取已確認的） ----------

def _confirmed_courses(student, required=None):
    """required 有給（required_keys(program)）就拿掉學生選擇不放的；簡章必備的類別除外。"""
    courses = LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").order_by(
        LearningCourseRecord.school_year, LearningCourseRecord.semester, LearningCourseRecord.id).all()
    return courses if required is None else package_exclusion.keep_courses(courses, required)


MAX_SCAN_PAGES = 6  # 一份成績單最多放幾頁掃描圖（歷年成績單通常 1～3 頁）


# 讀寫的資料表：課程與成績紀錄、學習歷程原始檔
def transcript_scans(student, program=None, courses=None):
    """備審第 03 章要附的成績單掃描圖（12-03 使用者：成績單上傳了，圖卻沒有跟到備審裡）。

    來源：放進備審的「已確認」課程是從哪幾份上傳檔辨識出來的，就放那幾份（圖片，或 PDF 每一頁，最多 MAX_SCAN_PAGES 頁）；
    學生在確認頁轉過方向的，照轉過的方向放。手動補的課程沒有上傳檔，不會有圖。
    回傳 [{"image_id": 圖的編號, "name": 檔名（多頁會加「第 n 頁」）}]；轉不成圖的略過。
    現場要改的話：改最多幾頁 → 上面的 MAX_SCAN_PAGES；不想自動放 → 讓這個函式直接 return []。
    """
    from app.services import ocr_pipeline

    if courses is None:
        courses = _confirmed_courses(student, package_exclusion.required_keys(program) if program else None)
    documents = {}
    for course in courses:
        source = course.source_document
        if source is not None and source.owner_id == student.id and source.document_type == "transcript":
            documents.setdefault(source.id, source)
    scans = []
    for source in sorted(documents.values(), key=lambda item: item.id):
        path = storage_service.local_path_or_none(source.file_path)
        if not path:
            continue
        rotation = ocr_pipeline.normalize_rotation(source.page_rotation)
        total = min(ocr_pipeline.count_pages(path) or 1, MAX_SCAN_PAGES)
        for page in range(total):
            image_id = autobiography_images.import_source_once(
                student.id, f"transcript:{source.id}:p{page}:r{rotation}", path, source.display_name,
                page=page, rotation=rotation)
            if image_id:
                scans.append({"image_id": image_id,
                              "name": source.display_name + (f"（第 {page + 1} 頁）" if total > 1 else "")})
    return scans


def _confirmed_credentials(student, required=None):
    credentials = CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").order_by(
        CredentialRecord.issue_date, CredentialRecord.id).all()
    return credentials if required is None else package_exclusion.keep_credentials(credentials, required)


def _confirmed_records(student, categories=None, required=None):
    """已確認的經歷。categories 依 chapter_keys 對應：每筆只放進一個主要章節（實習、學習檔案放專題，獎狀放競賽）。

    12-01 補回：11-27 走查 W1 的寫法在 11-30 整合（0c38f5e7）時被換回「直接比對 category」，
    結果獎狀（award）不會進競賽章、實習（internship）不會進專題章，學生下載的備審少資料。"""
    query = Portfolio.active().filter(Portfolio.student_id == student.id,
                                      Portfolio.status.in_(CONFIRMED_PORTFOLIO_STATUSES))
    records = query.order_by(Portfolio.school_year, Portfolio.semester, Portfolio.id).all()
    if categories is not None:
        records = [r for r in records if set(categories) & package_exclusion.chapter_keys(r)]
    return records if required is None else package_exclusion.keep_portfolios(records, required)


# 列出要放進備審資料的已確認證照
# 讀寫的資料表：證照成果
# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def package_credentials(student, program):
    return _confirmed_credentials(student, package_exclusion.required_keys(program))


def _credential_source(credential):
    source = credential.source_document
    if source and (path := _image_path(source.file_path, source.display_name)):
        return source.id, path
    return None, None


# 讀寫的資料表：證照成果、學習歷程成果、使用者帳號
# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def paper_resume(student, program, draft):
    required = package_exclusion.required_keys(program)
    records = _confirmed_records(student, required=required)
    credentials = package_credentials(student, program)
    attached = paper_credential_images_for(draft)
    profile = student.student_profile
    identity = draft.content_json.get("paper_identity", {}) if draft else {}

    def record_rows(category):
        return [{"title": record.title, "detail": record.description or ""}
                for record in records if category in package_exclusion.chapter_keys(record)]  # 12-01 補回 W1／A2

    return {
        "photo": identity.get("photo"),
        "name": identity.get("name") or student.display_name,
        "class_name": identity.get("class_name") or (profile.class_name if profile else "") or "",
        "student_no": profile.student_no if profile else "",
        "competitions": record_rows("competition"),
        "credentials": [
            {"id": item.id, "title": item.credential_name, "detail": item.level or "",
             "document_id": _credential_source(item)[0], "images": attached.get(str(item.id), [])}
            for item in credentials
        ],
        "leaderships": record_rows("leadership"),
        "activities": record_rows("activity"),
        "projects": [
            {"title": record.title, "detail": record.description or ""}
            for record in records if {"project", "internship"} & package_exclusion.chapter_keys(record)  # 12-01 補回 A2：標題含「專題」的競賽只放競賽
        ],
    }


def _unconfirmed_count(student, categories):
    # 12-01 補回 W1：和 _confirmed_records 用同一套章節對應，未確認的實習才會算在專題章
    records = Portfolio.active().filter(Portfolio.student_id == student.id,
                                        ~Portfolio.status.in_(CONFIRMED_PORTFOLIO_STATUSES)).all()
    return sum(1 for r in records if set(categories) & package_exclusion.chapter_keys(r))


def _curriculum_notes(student):
    """管理員確認過的修業科目表：科目名 → 備註（常寫對應證照，例如「會計丙級」）。"""
    profile = student.student_profile
    if not profile or not profile.admission_year:
        return {}
    version = CurriculumVersion.query.filter_by(admission_year=profile.admission_year, status="published").first()
    if not version:
        return {}
    return {"".join(course.name.split()): course.note
            for course in CurriculumCourse.query.filter_by(version_id=version.id) if course.note}


# 讀寫的資料表：課程與畢業規則、證照成果、課程規劃科目、課程規劃版本、課程與成績紀錄、學習歷程成果
# 功能 S-59、S-60｜共用程式
def course_credential_rows(student, required=None):
    """課程與證照對照：哪些課程學到的能力，對應到哪些證照與成果。只列有對應的課程。"""
    notes = _curriculum_notes(student)
    abilities = {rule.normalized_course_name: rule.ability_domain for rule in
                 CourseRule.query.filter(CourseRule.ability_domain.isnot(None), CourseRule.is_active.is_(True))}
    credentials = _confirmed_credentials(student, required)
    records = _confirmed_records(student, required=required)
    rows = []
    for course in _confirmed_courses(student, required):
        key = course.normalized_course_name
        skill, keywords = next(((ability, list(words)) for word, ability, words in COURSE_SKILLS
                                if word in course.course_name), (None, []))
        if notes.get(key):
            keywords += [part for part in notes[key].replace("、", " ").split() if len(part) >= 2]
        skill = abilities.get(key) or skill
        matched_credentials = [c.credential_name for c in credentials if any(word in c.credential_name for word in keywords)]
        matched_records = [r.title for r in records
                           if (r.course_name and "".join(r.course_name.split()) == key)
                           or any(word in f"{r.title}{r.description or ''}" for word in keywords)]
        if not (matched_credentials or matched_records):
            continue
        score = course.score if course.score is not None else course.status_mark
        rows.append({
            "course": course.course_name,
            "detail": "、".join(part for part in (
                _semester_text(course.school_year, None),
                f"{course.credits} 學分" if course.credits else "",
                f"{score} 分" if isinstance(score, int) else (score or "")) if part),
            "skill": skill or "（請補充）",
            "credentials": "、".join(dict.fromkeys(matched_credentials)) or "—",
            "records": "、".join(dict.fromkeys(matched_records)) or "—",
        })
    return rows


# ---------- 章節內容 ----------

def _records_body(document, student, codes, required=None, *, layout_key="classic"):
    records = _confirmed_records(student, codes, required)
    layout = autobiography_layouts.LAYOUTS[layout_key]
    interior = layout.get("interior")
    paired = interior in {"cards", "columns"}
    widths = _interior_widths(layout_key) if paired else (4.1, 12.5)
    table = _bio_table(document, widths) if records and interior else None
    positions = _interior_cells(table, widths, len(records), wide_first=layout_key == "linen") if paired else None
    images = []
    for record in records:
        content = document
        if table is None:
            title = document.add_paragraph(style="List Bullet")
        elif paired:
            content, width = next(positions)
            content.width = Cm(width)
            if interior == "cards":
                _shade(content._tc.get_or_add_tcPr(), layout["panel_fill"])
            title = content.paragraphs[0]
        else:
            label, content = table.add_row().cells
            label.width, content.width = map(Cm, widths)
            _shade(label._tc.get_or_add_tcPr(), layout["panel_fill"])
            title = label.paragraphs[0]
        when = _semester_text(record.school_year, record.semester)
        title.paragraph_format.keep_with_next = paired
        _font(title.add_run(record.title), bold=True)
        if when:
            _font(title.add_run(f"（{when}）"))
        for label, value in (("說明", record.description), ("我負責的部分", record.role),
                             ("成果", record.achievement), ("學到什麼", record.learned)):
            if value:
                paragraph = content.add_paragraph()
                if table is None:
                    paragraph.paragraph_format.left_indent = Cm(0.8)
                _font(paragraph.add_run(f"{label}："), bold=True)
                _font(paragraph.add_run(value))
        for link in record.evidence_items:
            if link.external_url and link.is_available:
                paragraph = content.add_paragraph()
                if table is None:
                    paragraph.paragraph_format.left_indent = Cm(0.8)
                _font(paragraph.add_run("作品連結："), bold=True)
                _font(paragraph.add_run(f"{link.display_name}　{link.external_url}"
                                        if link.display_name != link.external_url else link.external_url))
        images +=[(_image_path(e.file_path, e.display_name), record.title) for e in record.evidence_items]
    if not records:
        document.add_paragraph("（尚未提供已確認的資料）")
    _image_grid(document, images, columns=1 if interior == "index" else 2)
    pending = _unconfirmed_count(student, codes)
    if pending:
        _note(document, f"另有 {pending} 筆資料尚未確認，未放入本文件。")


def _credential_body(document, student, required, draft):
    document.add_heading("課程與證照對照", level=2)
    rows = course_credential_rows(student, required)
    if rows:
        _table(document, ["課程", "修課資訊", "學到的能力", "對應證照", "相關成果"],
               [(r["course"], r["detail"], r["skill"], r["credentials"], r["records"]) for r in rows],
               widths=[3, 3.2, 3.6, 3.2, 3.6])
    else:
        document.add_paragraph("（目前沒有能對應到證照或成果的已確認課程）")
    document.add_heading("證照清單", level=2)
    credentials = _confirmed_credentials(student, required)
    if credentials:
        attached = paper_credential_images_for(draft)
        for credential in credentials:
            heading = document.add_heading(credential.credential_name, level=3)
            _font(heading.runs[0], size=14, bold=True, color=RGBColor(0, 0, 0))
            details = [credential.level, credential.issuing_organization,
                       credential.issue_date.isoformat() if credential.issue_date else None]
            details = [value for value in details if value]
            _, source_path = _credential_source(credential)
            images = attached.get(str(credential.id), [])
            heading.paragraph_format.keep_with_next = bool(details or source_path or images)
            if details:
                metadata = document.add_paragraph("　".join(details))
                metadata.paragraph_format.keep_with_next = bool(source_path or images)
            if source_path:
                picture = document.add_paragraph()
                try:
                    _add_grid_picture(picture.add_run(), source_path,
                                      max_width=CREDENTIAL_PHOTO_WIDTH, max_height=CREDENTIAL_PHOTO_HEIGHT)
                except (OSError, UnrecognizedImageError):
                    picture.add_run("（照片無法放入）")
            if images:
                _write_draft_paragraph(document, None, {"images": images}, student.id,
                                       CREDENTIAL_PHOTO_WIDTH, CREDENTIAL_PHOTO_HEIGHT)
    else:
        document.add_paragraph("（尚未提供證照資料）")
    pending = CredentialRecord.query.filter(CredentialRecord.student_id == student.id,
                                            CredentialRecord.confirmation_status != "confirmed").count()
    if pending:
        _note(document, f"另有 {pending} 張證照尚未確認，未放入本文件。")


PLAN_WORDS = ("未來", "規劃", "讀書計畫", "入學後")


def _draft_parts(student, program, *, draft=None, keep_empty=False):
    """自傳草稿的段落分成（自傳, 讀書計畫）：標題含「未來、規劃」的算讀書計畫（老師版型 04 自傳、05 讀書計畫分開）。
    keep_empty＝True 時保留還沒寫字的段落（學生在 A4 上直接編輯時要看得到、打得進去）；列印與 Word 仍只放有字的段落。"""
    draft = draft if draft is not None else latest_draft(student, program)
    paragraphs = (draft.content_json.get("paragraphs", []) if draft else [])
    heading = lambda p: (p.get("title") or p.get("heading") or "").strip()  # noqa: E731
    kept = [p for p in paragraphs if keep_empty or p.get("text") or p.get("images")]
    plan = [p for p in kept if any(w in heading(p) for w in PLAN_WORDS)]
    bio = [p for p in kept if p not in plan]
    return bio, plan, heading


def _shade(properties, color):
    shading = properties.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        properties.insert_element_before(shading, "w:tabs", "w:spacing", "w:ind", "w:jc", "w:vAlign", "w:rPr")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), color)


def _package_heading(paragraph, layout):
    if "heading_fill" not in layout:
        return
    properties = paragraph._p.get_or_add_pPr()
    motif = layout.get("motif")
    edges = {
        "rule": ("bottom",), "frame": ("top", "left", "bottom", "right"),
        "jacket": ("top", "bottom"), "split": ("left",), "band": ("top",),
        "folio": ("bottom",), "step": ("bottom", "right"), "rail": ("left",),
    }.get(motif, ())
    if edges:
        borders = OxmlElement("w:pBdr")
        for edge in edges:
            border = OxmlElement(f"w:{edge}")
            border.set(qn("w:val"), "single")
            border.set(qn("w:sz"), "18" if motif in {"split", "band", "rail"} else "6")
            border.set(qn("w:space"), "5")
            border.set(qn("w:color"), layout["accent"])
            borders.append(border)
        properties.insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")
    _shade(properties, layout["heading_fill"])
    paragraph.paragraph_format.left_indent = Pt(8)
    paragraph.paragraph_format.right_indent = Pt(8)
    for run in paragraph.runs:
        run.font.color.rgb = RGBColor.from_string(layout["heading_ink"])


def _bio_table(document, widths):
    table = document.add_table(rows=0, cols=len(widths))
    table.autofit = False
    for column, width in zip(table.columns, widths):
        column.width = Cm(width)
    # 儲存格留白用於區分資料欄與正文。
    margins = OxmlElement("w:tblCellMar")
    for edge in ("top", "left", "bottom", "right"):
        margin = OxmlElement(f"w:{edge}")
        margin.set(qn("w:w"), "160")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table._tbl.tblPr.insert_element_before(margins, "w:tblLook")
    return table


def _fill_bio_cell(cell, texts, width, fill=None):
    cell.width = Cm(width)
    if fill:
        _shade(cell._tc.get_or_add_tcPr(), fill)
    for index, text in enumerate(texts):
        paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        paragraph.add_run(text)
        paragraph.paragraph_format.space_after = Pt(9)


def _interior_widths(layout_key):
    return {"accent": (16.6,), "clay": (9.96, 6.64)}.get(layout_key, (8.3, 8.3))


def _interior_cells(table, widths, count, *, stretch_last=False, wide_first=False):
    """依閱讀順序配置全寬首項、並排項目與單獨的末項。"""
    if wide_first and count:
        left, right = table.add_row().cells
        yield left.merge(right), sum(widths)
        count -= 1
    for start in range(0, count, len(widths)):
        cells = table.add_row().cells
        remaining = count - start
        if stretch_last and remaining == 1 and len(cells) == 2:
            yield cells[0].merge(cells[1]), sum(widths)
        else:
            yield from zip(cells[:remaining], widths)


def _write_draft_paragraph(target, paragraph, data, student_id, max_width, max_height=8):
    style = clean_paragraph_format(data.get("format"))
    if paragraph is not None:
        parts, trailing = photo_parts(data)
        for part in parts:
            if part["text"]:
                run = _font(paragraph.add_run(part["text"]), size=style.get("size"))
                run.bold = style.get("bold")
                run.italic = style.get("italic")
                run.underline = style.get("underline")
            if image_id := part.get("image_id"):
                path = autobiography_images.image_path(student_id, image_id)
                if path:
                    try:
                        width, height = autobiography_images.size_of(student_id, image_id)
                        run = paragraph.add_run()
                        if part["text"]:
                            run.add_break()
                        picture_height = min(max_height, 4.8)
                        picture_width = min(max_width, 7.2, picture_height * width / height)
                        run.add_picture(str(path), width=Cm(picture_width))
                        run.add_break()
                    except (OSError, UnrecognizedImageError):
                        paragraph.add_run("（照片無法放入）")
        if "align" in style:
            paragraph.alignment = getattr(WD_ALIGN_PARAGRAPH, style["align"].upper())
            paragraph.paragraph_format.first_line_indent = Pt(0)
    else:
        trailing = data.get("images") or ()
    for image_id in trailing:
        path = autobiography_images.image_path(student_id, image_id)
        if not path:
            continue
        try:
            size = autobiography_images.size_of(student_id, image_id)
            if size:
                width, height = size
                target.add_paragraph().add_run().add_picture(str(path), width=Cm(min(max_width, max_height * width / height)))
        except (OSError, UnrecognizedImageError):
            target.add_paragraph("（照片無法放入）")


def _write_draft_cell(cell, paragraphs, width, student_id, fill=None):
    cell.width = Cm(width)
    if fill:
        _shade(cell._tc.get_or_add_tcPr(), fill)
    for index, data in enumerate(paragraphs):
        paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(9)
        _write_draft_paragraph(cell, paragraph, data, student_id, width - 1)


def _biography_body(document, student, program, bio, layout_key):
    layout = autobiography_layouts.LAYOUTS[layout_key]
    body = layout.get("body")
    if layout_key == "structured" or body == "sidebar":
        widths = (4.1, 12.5)
        table = _bio_table(document, widths)
        sidebar, body = table.add_row().cells
        _fill_bio_cell(sidebar, (program.school_name, program.department_name, student.display_name),
                       widths[0], layout["panel_fill"])
        _write_draft_cell(body, bio, widths[1], student.id)
    elif layout_key == "editorial" or body == "columns":
        widths = (8.3, 8.3)
        table = _bio_table(document, widths)
        for start in range(0, len(bio), 2):
            cells = table.add_row().cells
            for cell, data, width in zip(cells, bio[start:start + 2], widths):
                _write_draft_cell(cell, (data,), width, student.id, layout["panel_fill"] if cell is cells[0] else None)
    else:
        _writing_paragraphs(document, bio, student.id, layout, blocks=layout_key == "accent" or body == "blocks")


def _writing_paragraphs(document, paragraphs, student_id, layout, *, blocks=False):
    written = []
    for data in paragraphs:
        paragraph = document.add_paragraph()
        if blocks:
            _shade(paragraph._p.get_or_add_pPr(), layout["panel_fill"])
            paragraph.paragraph_format.left_indent = Pt(12)
            paragraph.paragraph_format.right_indent = Pt(12)
            paragraph.paragraph_format.space_before = Pt(9)
            paragraph.paragraph_format.space_after = Pt(12)
        else:
            paragraph.paragraph_format.first_line_indent = Pt(24)
            if layout.get("body") == "ruled":
                paragraph.paragraph_format.space_after = Pt(16)
        _write_draft_paragraph(document, paragraph, data, student_id, 10)
        written.append(paragraph)
    return written


def _chapter_body(document, student, chapter, program, layout_key, draft):
    codes = chapter["keys"]
    layout = autobiography_layouts.LAYOUTS[layout_key]
    required = package_exclusion.required_keys(program)  # 學生選擇不放的資料不印；簡章必備的類別除外
    if chapter["code"] == "02":
        document.add_paragraph("請附上報名資格證明（依當年度簡章規定）。")
        return
    if "grades" in codes:
        if chapter["code"] == "03":
            document.add_heading("歷年成績單與排名", level=2)
        courses = _confirmed_courses(student, required)
        if not courses:
            document.add_paragraph("（尚未提供成績資料）")
            return
        _table(document, ["年級", "學期", "課程", "學分", "成績"],
               [(_semester_text(c.school_year, None) or c.grade_level or "", c.semester or "", c.course_name,
                 "" if c.credits is None else c.credits,
                 c.score if c.score is not None else (c.status_mark or "")) for c in courses],
               widths=[2.2, 1.8, 7, 1.8, 2])
        scored = [c.score for c in courses if c.score is not None]
        if scored:
            document.add_paragraph(f"已確認課程 {len(courses)} 門，平均 {sum(scored) / len(scored):.1f} 分。")
        document.add_paragraph("另附學校核發之歷年成績單正本。")
        # 12-03 使用者：上傳的成績單掃描圖也要跟著放進來（和畫面 A4 第 03 章同一個來源）
        for scan in transcript_scans(student, courses=courses):
            path = autobiography_images.image_path(student.id, scan["image_id"])
            if not path:
                continue
            caption = document.add_paragraph(f"成績單掃描檔：{scan['name']}")
            caption.paragraph_format.page_break_before = True
            _add_grid_picture(document.add_paragraph().add_run(), path, max_width=16, max_height=22)
        return
    if "credential" in codes:
        _credential_body(document, student, required, draft)
        return
    if chapter["code"] == "04":
        # 自傳：有學生儲存過的「自傳小幫手」版本就放進來，沒有就留撰寫提示。
        # 使用者規則（2026-11-26）：紙面只有章名，不放段落小標題（和 A4 預覽一致）
        bio, _plan, heading = _draft_parts(student, program)
        if bio:
            _biography_body(document, student, program, bio, layout_key)
            return
        document.add_paragraph("請在此撰寫。可用系統的「小助手寫自傳」產生草稿，或參考「我的五年」中的活動、證照與競賽整理自己的經歷。")
        return
    if "autobiography" in codes:
        _bio, plan, heading = _draft_parts(student, program)
        if plan:
            interior = layout.get("interior")
            if interior in {"columns", "cards"}:
                widths = (11.3,) if layout_key == "linen" else _interior_widths(layout_key)
                table = _bio_table(document, widths)
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                positions = _interior_cells(table, widths, len(plan),
                                            stretch_last=layout_key == "editorial", wide_first=layout_key == "clay")
                for (cell, width), data in zip(positions, plan):
                    _write_draft_cell(cell, (data,), width, student.id, layout["panel_fill"] if interior == "cards" else None)
            else:
                for paragraph in _writing_paragraphs(document, plan, student.id, layout, blocks=layout.get("body") == "blocks"):
                    if layout_key == "ocean":
                        paragraph.paragraph_format.right_indent = Cm(4.1)
                    elif layout_key == "indigo":
                        paragraph.paragraph_format.left_indent = Cm(4.1)
                    elif interior == "index":
                        paragraph.paragraph_format.left_indent = paragraph.paragraph_format.right_indent = Cm(1.3)
            return
        document.add_paragraph("請在此撰寫讀書計畫：進二技後的學習目標、想修的課程與畢業後規劃。")
        return
    if "project" in codes and not _confirmed_records(student, codes, required):
        document.add_paragraph("請附上專題或作品集，說明個人負責的部分與成果。")
        return
    _records_body(document, student, codes, required, layout_key=layout_key)


def chapter_has_content(student, chapter, program, draft=None, notes=None, materials=None):
    """這一章有沒有東西可以印（12-12 指導老師：匯出不要有整頁空白）。
    只看已確認、而且學生願意放的資料；學生寫的章節附註、補充素材也算有內容。"""
    code, codes = chapter["code"], chapter["keys"]
    if code in ("resume", "02") or (notes or {}).get(code) or (materials or {}).get(code):
        return True
    required = package_exclusion.required_keys(program)
    if "grades" in codes:
        return bool(_confirmed_courses(student, required))
    if "credential" in codes:
        return bool(_confirmed_credentials(student, required))
    if code == "04" or "autobiography" in codes:
        bio, plan, _heading = _draft_parts(student, program, draft=draft)
        return bool(bio if code == "04" else plan)
    return bool(_confirmed_records(student, codes, required))


def _resume_body(document, student, resume, layout_key, layout):
    photo_id = resume["photo"]
    path = autobiography_images.image_path(student.id, photo_id) if photo_id else None
    identity = document.add_table(rows=2, cols=3 if path else 2)
    identity.style = "Table Grid"
    for row, label, value in zip(identity.rows, ("學生姓名", "就讀班級"), (resume["name"], resume["class_name"])):
        row.cells[0].text = label
        row.cells[1].text = value
    if path:
        photo = identity.cell(0, 2).merge(identity.cell(1, 2)).paragraphs[0]
        photo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        try:
            size = autobiography_images.size_of(student.id, photo_id)
            if size:
                width, height = size
                photo.add_run().add_picture(str(path), width=Cm(min(3.5, 4.5 * width / height)))
        except (OSError, UnrecognizedImageError):
            photo.add_run("（照片無法放入）")
    interior = layout.get("interior")
    paired = interior in {"cards", "columns"} or layout_key == "graphite"
    widths = _interior_widths(layout_key) if paired else (4.6, 12)
    table = _bio_table(document, widths) if interior else None
    positions = _interior_cells(table, widths, len(RESUME_SECTIONS),
                                wide_first=layout_key == "linen") if paired else None
    for key, title, _chapter in RESUME_SECTIONS:
        content = document
        if table is None:
            document.add_heading(title, level=2)
        elif paired:
            content, width = next(positions)
            _fill_bio_cell(content, (title,), width, layout["panel_fill"] if interior == "cards" else None)
            content.paragraphs[0].style = "Heading 2"
        else:
            label, content = table.add_row().cells
            _fill_bio_cell(label, (title,), widths[0], layout["panel_fill"])
            label.paragraphs[0].style = "Heading 2"
            content.width = Cm(widths[1])
        items = _resume_pick(key, resume[key])
        for item in items[:RESUME_ITEM_LIMIT]:
            content.add_paragraph(item["title"], style="List Bullet")
        if len(items) > RESUME_ITEM_LIMIT:   # 12-01 測試發現：只列 3 項時讀者以為和後面章節對不起來
            content.add_paragraph(f"另有 {len(items) - RESUME_ITEM_LIMIT} 項，詳見後面章節。")
        if not resume[key]:
            content.add_paragraph("尚無已確認資料")


# ---------- 封面、目錄、頁首頁尾 ----------

@lru_cache(maxsize=1)
def _school_site_icons():
    catalog = Path(__file__).resolve().parents[1] / "content" / "school_site_icons.json"
    if not catalog.is_file():
        return {}
    return json.loads(catalog.read_text(encoding="utf-8"))


# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def cover_details(student, program, draft):
    identity = draft.content_json.get("paper_identity", {}) if draft else {}
    applicant = identity.get("name") or student.display_name
    # Official assets from the universities' school emblem pages.
    school_name = program.school_name.strip().replace("台", "臺")
    emblem = {
        "國立臺北商業大學": "img/ntub-emblem.jpg",
        "中國科技大學": "img/cute-emblem.png",
        "正修科技大學": "img/csu-emblem.jpg",
    }.get(school_name)
    site_asset = _school_site_icons().get(school_name, {}) if not emblem else {}
    emblem = emblem or site_asset.get("file")
    emblem_label = "官網標誌" if site_asset and not site_asset.get("emblem") else "校徽"
    full_school_name = "康寧學校財團法人康寧大學 資訊管理科"
    current_school = identity.get("current_school") or full_school_name
    if current_school.split() == ["康寧大學", "資訊管理科"]:
        current_school = full_school_name
    fields = (
        ("name", "申請人", applicant),
        ("current_school", "原學校", current_school),
    )
    return {
        "year": program.admission_year,
        "school": program.school_name,
        "department": program.department_name,
        "title": "備審資料",
        "applicant": applicant,
        "image": identity.get("cover_image"),
        "emblem": emblem if not identity.get("hide_school_emblem") else None,
        "available_emblem": emblem,
        "emblem_label": emblem_label,
        "fields": [{"key": key, "label": label, "value": value, "optional": key == "contact",
                    "max_length": PAPER_IDENTITY_LIMITS[key]}
                   for key, label, value in fields],
    }


def _cover(document, cover, student_id, layout_key, layout):
    motif = layout.get("motif", layout_key)
    alignment = {
        "structured": WD_ALIGN_PARAGRAPH.LEFT, "editorial": WD_ALIGN_PARAGRAPH.RIGHT,
        "rule": WD_ALIGN_PARAGRAPH.LEFT, "split": WD_ALIGN_PARAGRAPH.LEFT,
        "band": WD_ALIGN_PARAGRAPH.LEFT, "step": WD_ALIGN_PARAGRAPH.RIGHT, "rail": WD_ALIGN_PARAGRAPH.LEFT,
    }.get(motif, WD_ALIGN_PARAGRAPH.CENTER)
    year = _centered(document, f"{cover['year']} 學年度", 18, space_after=24)
    year.paragraph_format.space_before = Pt(94)
    image_id = cover["image"]
    path = autobiography_images.image_path(student_id, image_id)
    using_emblem = not path and cover.get("emblem")
    if using_emblem:
        path = Path(__file__).resolve().parents[1] / "static" / cover["emblem"]
    if path:
        try:
            if using_emblem:
                with Image.open(path) as emblem_image:
                    width, height = emblem_image.size
            else:
                width, height = autobiography_images.size_of(student_id, image_id)
            picture = document.add_paragraph()
            picture.alignment = alignment
            picture.paragraph_format.space_after = Pt(16)
            shape = picture.add_run().add_picture(str(path), width=Cm(min(12, 4 * width / height)))
            shape._inline.docPr.set("descr", f"{cover['school']}學校照片或 Logo")
        except (OSError, UnrecognizedImageError):
            pass
    school = _centered(document, cover["school"], 24, bold=True, space_after=7)
    department = _centered(document, cover["department"], 24, bold=True, space_after=24)
    title = _centered(document, cover["title"], 36, bold=True, space_after=22)
    _package_heading(title, layout)
    title.paragraph_format.line_spacing = Pt(56)
    if motif == "jacket":
        title.paragraph_format.left_indent = title.paragraph_format.right_indent = Cm(1.15)
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:val"), "45")
        title.runs[0]._element.rPr.append(spacing)
    for paragraph in (year, school, department, title):
        paragraph.alignment = alignment
    for field in cover["fields"]:
        if field["optional"] and not field["value"]:
            continue
        value = field["value"] or "（未填寫）"
        paragraph = _centered(document, f"{field['label']}：{value}", 15, space_after=8)
        paragraph.alignment = alignment


def _chapter_link(paragraph, bookmark, text):
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("w:anchor"), bookmark)
    hyperlink.append(_font(paragraph.add_run(text), size=14)._r)
    paragraph._p.append(hyperlink)


def _toc(document, chapters, optional, layout_key, layout):
    """目錄依固定章節順序，每章只列章名、比重及選放標示（12-01 使用者決定照組員新設計）。"""
    title = _centered(document, "目錄", 20, bold=True, space_after=18)
    title.paragraph_format.page_break_before = True
    _package_heading(title, layout)
    interior = layout.get("interior")
    paired = interior in {"cards", "columns"} or layout_key == "graphite"
    widths = {
        "ink": (1.7, 12.8, 2.1), "graphite": (5.54, 5.53, 5.53), "plum": (8.3, 8.3),
        "linen": (11.3,),
        "structured": (2.2, 14.4), "ocean": (13.4, 3.2), "indigo": (3.2, 13.4),
    }.get(layout_key, _interior_widths(layout_key))
    table = _bio_table(document, widths) if interior else None
    if layout_key == "plum":
        borders = OxmlElement("w:tblBorders")
        center = OxmlElement("w:insideV")
        for name, value in (("val", "single"), ("sz", "6"), ("color", layout["accent"])):
            center.set(qn(f"w:{name}"), value)
        borders.append(center)
        table._tbl.tblPr.insert_element_before(borders, "w:tblLayout", "w:tblCellMar", "w:tblLook")
    if layout_key == "linen":
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
    positions = _interior_cells(table, widths, len(chapters),
                                wide_first=layout_key == "clay") if paired else None
    for position, chapter in enumerate(chapters, start=1):
        content = document
        prefix = f"{position:02d}  "
        weight_cell = None
        if table is None:
            line = document.add_paragraph()
        elif paired:
            content, width = next(positions)
            content.width = Cm(width)
            line = content.paragraphs[0]
            if interior == "cards" or layout_key == "graphite":
                _shade(content._tc.get_or_add_tcPr(), layout["panel_fill"])
                _font(line.add_run(prefix), size=16, bold=True)
                if layout_key != "accent":
                    line.add_run().add_break()
                prefix = ""
        elif layout_key == "plum":
            cells = table.add_row().cells
            for cell, width in zip(cells, widths):
                cell.width = Cm(width)
            content = cells[(position - 1) % 2]
            _shade(content._tc.get_or_add_tcPr(), layout["panel_fill"])
            line = content.paragraphs[0]
        else:
            cells = table.add_row().cells
            for cell, width in zip(cells, widths):
                cell.width = Cm(width)
            if layout_key == "ocean":
                content, marker = cells
            else:
                marker, content = cells[:2]
            _shade(marker._tc.get_or_add_tcPr(), layout["panel_fill"])
            _font(marker.paragraphs[0].add_run(f"{position:02d}"), size=14, bold=True)
            line = content.paragraphs[0]
            if layout_key == "ink":
                weight_cell = cells[-1].paragraphs[0]
                weight_cell.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            prefix = ""
        line.paragraph_format.space_after = Pt(4)
        suffix = "（選放）" if chapter["code"] in optional else ""
        _chapter_link(line, f"_Toc_ch{position:02d}", f"{prefix}{chapter['title']}{suffix}")
        if chapter["weight"]:
            weight = f"{chapter['weight']}%"
            if weight_cell is None:
                label = chapter.get("weight_item") or "佔"
                _font(line.add_run(f"  {label} {weight}"), size=10)
            else:
                _font(weight_cell.add_run(weight), size=10)
    weights = "、".join(f"{c['title']} {c['weight']}%" for c in chapters if c["weight"])
    if weights:
        document.add_paragraph()
        # 12-01 使用者決定照組員新設計：章節固定順序（北商附表 A／B 時另一套），這句只說明配分，不再說「佔分高的在前」
        _font(document.add_paragraph().add_run(f"本校系備審項目配分：{weights}。"), size=10)


def _grouped_toc(document, rows, layout):
    """照簡章排的目錄：簡章項目一行（配分只寫一次），底下是放進這一項的章節。"""
    title = _centered(document, "目錄", 20, bold=True, space_after=18)
    title.paragraph_format.page_break_before = True
    _package_heading(title, layout)
    position = 0
    for row in rows:
        if row["no"]:
            line = document.add_paragraph()
            line.paragraph_format.space_before, line.paragraph_format.space_after = Pt(10), Pt(4)
            line.paragraph_format.keep_with_next = bool(row["chapters"])
            _font(line.add_run(prospectus_toc.group_text(row)), size=14, bold=True)
            if "panel_fill" in layout:
                _shade(line._p.get_or_add_pPr(), layout["panel_fill"])
        for chapter in row["chapters"]:
            position += 1
            line = document.add_paragraph()
            line.paragraph_format.space_after = Pt(4)
            if row["no"]:
                line.paragraph_format.left_indent = Cm(1)
            suffix = "（選放）" if not row["no"] and chapter["code"] != "resume" else ""
            _chapter_link(line, f"_Toc_ch{position:02d}", f"{chapter.get('no') or ''}{'　' if chapter.get('no') else ''}{chapter['title']}{suffix}")


def _header_footer(section, confirmed):
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_field(footer, "PAGE", "1", size=10)
    if not confirmed:
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _font(header.add_run(UNCONFIRMED_HEADER), size=10, bold=True, color=RED)


# 產生備審資料 Word 檔
# 讀寫的資料表：課程與畢業規則、證照成果、課程規劃科目、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果……
# 功能 S-59、S-60｜共用程式
def build_package_docx(student, program):
    review = latest_review(student, program)
    confirmed = bool(review and review.status == "confirmed")
    gap = analyze_gap(student, program)
    chapters = package_chapters(program)
    draft = latest_draft(student, program)
    layout_key = autobiography_layouts.selected(draft)
    layout = autobiography_layouts.LAYOUTS[layout_key]

    document = Document()
    _setup_styles(document)
    if "heading_fill" in layout:
        subheading_color = layout["heading_fill"] if layout["heading_ink"] == "FFFFFF" else layout["heading_ink"]
        document.styles["Heading 2"].font.color.rgb = RGBColor.from_string(subheading_color)
    _update_fields_on_open(document)
    section = document.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21)
    section.left_margin = section.right_margin = Cm(2.2)
    section.top_margin = section.bottom_margin = Cm(2.2)
    section.different_first_page_header_footer = True  # 封面不印頁碼與頁首
    _header_footer(section, confirmed)

    notes = paper_notes_for(draft)

    def write_note(key):
        note = notes.get(key)
        if note:
            paragraph = document.add_paragraph() if note["text"] else None
            if key == "10":
                captions = note.get("captions", {})
                images = [(autobiography_images.image_path(student.id, image_id), captions.get(image_id, ""))
                          for image_id in note["images"]]
                if paragraph is not None:
                    _write_draft_paragraph(document, paragraph, {"text": note["text"]}, student.id, 14)
                _image_grid(document, images, max_height=6.3)
            else:
                _write_draft_paragraph(document, paragraph, note, student.id, 14,
                                       max_height=4 if key in ("cover", "toc") else 8)

    _cover(document, cover_details(student, program, draft), student.id, layout_key, layout)
    write_note("cover")
    optional = {chapter["code"] for chapter in chapters
                if program.items and not chapter["weight"] and not chapter.get("listed")
                and chapter["code"] not in ("resume", "02", "03", "10")}
    materials = paper_materials_for(student, program, draft)
    # 12-12 指導老師：匯出有整頁空白。簡章沒配分（選放）又沒有資料的章節整章不印；
    # 簡章有配分但還沒資料的章節保留，並在章內註明是這所學校要求的。
    filled = {chapter["code"] for chapter in chapters
              if chapter_has_content(student, chapter, program, draft, notes, materials)}
    grouped = prospectus_toc.outline(program, chapters) is not None
    if grouped:
        # 照簡章排：沒有資料的章節不印；整項都沒有資料時，那一項留一頁提醒。報名資格證明只有學生寫了附註才印
        if not (notes.get("02") or materials.get("02")):
            filled.discard("02")
        # 簡章要的自傳、讀書計畫還沒寫：仍留一頁「請在此撰寫」，不能悄悄少一章
        filled |= {chapter["code"] for chapter in chapters if chapter.get("group") and chapter["code"] in ("04", "05")}
        chapters = prospectus_toc.renumber([chapter for chapter in chapters if chapter["code"] in filled])
        optional = {chapter["code"] for chapter in chapters if chapter.get("group") is None and chapter["code"] != "resume"}
        rows = prospectus_toc.outline(program, chapters)
        _grouped_toc(document, rows, layout)
        pages = [page for row in rows for page in (
            [(chapter, row if row["no"] and index == 0 else None) for index, chapter in enumerate(row["chapters"])]
            or ([] if row["form"] else [(None, row)]))]
    else:
        chapters = [chapter for chapter in chapters if chapter["code"] not in optional or chapter["code"] in filled]
        _toc(document, chapters, optional, layout_key, layout)
        pages = [(chapter, None) for chapter in chapters]
    write_note("toc")

    requirements = [item for item in program.items if item.requirement]
    forms = required_forms(program)
    limits = [text for text, _pages in prospectus_toc.limits(program)]
    if requirements or program.highlights or forms:
        heading = document.add_heading("簡章要求", level=2)
        heading.paragraph_format.page_break_before = True
        if forms:
            document.add_paragraph(f"{program.school_name}簡章指定的表件如下。請用學校提供的原始表格填寫，再依簡章隨備審資料繳交。")
            table = document.add_table(rows=1, cols=5)
            table.style = "Table Grid"
            for cell, text in zip(table.rows[0].cells, ("表件名稱", "附錄編號", "簡章頁碼", "由誰填寫", "必繳／選繳")):
                cell.text = text
            for item in forms["items"]:
                cells = table.add_row().cells
                paragraph = cells[0].paragraphs[0]
                if item.get("url"):   # 資料表裡的表件不一定有下載網址，沒有就只列名稱
                    link = OxmlElement("w:hyperlink")
                    link.set(qn("r:id"), document.part.relate_to(item["url"], RT.HYPERLINK, is_external=True))
                    run = _font(paragraph.add_run(item["label"]), color=RGBColor.from_string("235678"))
                    run.underline = True
                    link.append(run._r)
                    paragraph._p.append(link)
                else:
                    paragraph.add_run(item["label"])
                if item.get("note"):
                    cells[0].add_paragraph(item["note"])
                cells[1].text = item.get("appendix") or ""
                cells[2].text = item.get("page_label") or ""
                cells[3].text = item.get("filled_by_label") or ""
                cells[4].text = "必繳" if item.get("is_required", True) else "選繳"
            for width, column in zip((6.6, 2.4, 2.2, 2.8, 2.4), table.columns):
                for cell in column.cells:
                    cell.width = Cm(width)
            document.add_paragraph("")
        if gap["readiness"] is not None:
            document.add_paragraph(f"資料準備度：{gap['readiness']}%（依校系加權計算，僅供參考）")
        # 12-14 匯出比對：只印有要求說明的項目，臺中科大三項評分只印出一項。有配分的項目全部印。
        for item in (program.items if requirements else []):
            if item.requirement or item.weight_percent:
                document.add_paragraph(f"{item.source_item_name}（{item.weight_percent}%）"
                                       + (f"：{item.requirement}" if item.requirement else ""), style="List Bullet")
        for text in limits:
            document.add_paragraph(text)
        if program.highlights:
            document.add_heading("重點提醒", level=2)
        for highlight in shown_highlights(program):
            if highlight.get("pending"):   # 本機 AI 讀的、管理員還沒核准的不印給學生
                continue
            page = f"（{note_page_label(program, highlight['page'])}）" if highlight.get("page") else ""
            document.add_paragraph(f"{highlight['text']}{page}", style="List Bullet")
        if program.source_note:
            document.add_paragraph(f"來源：{program.source_note}" + (f"　{program.source_url}" if program.source_url else ""))

    position = 0
    for chapter, group in pages:
        if group:
            line = document.add_paragraph()
            line.paragraph_format.page_break_before = True
            line.paragraph_format.keep_with_next = True
            _font(line.add_run(prospectus_toc.group_text(group)), size=16, bold=True)
        if chapter is None:
            _note(document, f"（「{group['title']}」目前還沒有已確認的資料，請先補上再送出）")
            continue
        position += 1
        # 印出來的章節編號依實際順序 01、02、03…，不保留原始編號；照簡章排時是「第幾項-第幾章」
        suffix = "（選放）" if chapter["code"] in optional else ""  # 和目錄上的標示一致
        number = (chapter.get("no") or "") if grouped else f"{position:02d}"
        heading = document.add_heading(f"{number}　{chapter['title']}{suffix}".strip("　"), level=1)
        heading.paragraph_format.page_break_before = group is None
        _package_heading(heading, layout)
        _bookmark(heading, f"_Toc_ch{position:02d}", position)
        if not confirmed:
            _note(document, "（本章內容尚未經導師確認）")
        if chapter["code"] not in filled and chapter["weight"]:
            _note(document, f"（{program.school_name}簡章要求這一項，占 {chapter['weight']}%，目前還沒有已確認的資料）")
        elif chapter["code"] not in filled and chapter.get("listed") and chapter["code"] not in ("resume", "02"):
            _note(document, f"（{program.school_name}簡章的繳交資料有列這一項，目前還沒有已確認的資料）")
        if chapter["code"] == "resume":
            _resume_body(document, student, paper_resume(student, program, draft), layout_key, layout)
        else:
            _chapter_body(document, student, chapter, program, layout_key, draft)
        if materials.get(chapter["code"]):
            document.add_heading("補充素材", level=2)
            for item in materials[chapter["code"]]:
                if "image_id" not in item:
                    document.add_paragraph(item["text"], style="List Bullet")
                    continue
                image_id = item["image_id"]
                path = autobiography_images.image_path(student.id, image_id)
                if path is not None:
                    width, height = autobiography_images.size_of(student.id, image_id)
                    document.add_picture(str(path), width=Cm(min(14, 18 * width / height)))

        write_note(chapter["code"])

    if confirmed:
        document.add_paragraph("導師已確認")
    else:
        _note(document, "本文件尚未經導師確認，內容僅供學生自行檢查。")
    document.add_paragraph("本文件內容皆為學生確認之資料；正式規定以當年度招生簡章與各校系分則為準。")
    if "panel_fill" in layout:
        for table in document.tables:
            if table.style.name == "Table Grid" and table.rows:
                for cell in table.rows[0].cells:
                    _shade(cell._tc.get_or_add_tcPr(), layout["panel_fill"])
    stream = BytesIO()
    document.save(stream)
    stream.seek(0)
    return stream
