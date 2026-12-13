"""把學生已確認的資料帶進學校指定的原始表格（2026-12-12 指導老師：備審輸出要照各校簡章附錄的格式）。

做法：拿學校的原始空白表，只在空白處填字，學校印好的版面、標題、說明文字一個字都不改。
- 印在簡章裡的 PDF 空白表：看欄位名稱自動填，不分學校（規則在 school_form_pdf.py）。
- Word 空白表：目前會填北商資管的「自我推薦摘要表（表 A）」；其他 Word 表先給原始空白表。

規則：
- 只帶「已確認、而且學生願意放進備審」的資料；不呼叫 AI、不把資料送到外面。
- 要學生自己寫或自己決定的欄位不代填：個人特質、個人或小組完成的勾選、補充說明、簽名與日期。
- 學校改過表格、找不到該填的位置時，整份不填（回傳 None），寧可只給空白表也不要填錯。
"""
import re
from io import BytesIO

from docx import Document

from app.services import package_exclusion

SCHOOL_NAME = "康寧大學"
DEPARTMENT_NAME = "資訊管理科"
SUMMARY_LIMIT = 60   # 每一項帶入的說明最多幾個字，表格才不會被撐開


def _set(paragraph, text):
    """把段落換成新的字，沿用原本第一段文字的字型與大小。"""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for run in runs[1:]:
        run.text = ""


def _short(text, limit=SUMMARY_LIMIT):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _semester(course):
    year = course.school_year
    grade = f"專{'一二三四五'[year - 1]}" if year and 1 <= year <= 5 else (course.grade_level or "")
    term = {"1": "上", "2": "下", "上": "上", "下": "下"}.get(str(course.semester or "").strip(), "")   # 兩種存法都有
    return f"{grade}{term}".strip()


def _course_lines(student, required):
    from app.services.package_service import COURSE_SKILLS, _confirmed_courses
    scored = [course for course in _confirmed_courses(student, required) if course.score is not None]
    # 資管專業科目排前面（體育 95 分不如程式設計 90 分有說服力），同一類再比成績；學生可以自己換
    professional = lambda course: any(keyword in course.course_name for keyword, _skill, _match in COURSE_SKILLS  # noqa: E731
                                      if keyword != "英文")
    scored.sort(key=lambda course: (not professional(course), -course.score, course.id))
    lines, seen = [], set()
    for course in scored:
        if course.course_name in seen:
            continue
        seen.add(course.course_name)
        when = _semester(course)
        lines.append(f"{course.course_name}（{when + '，' if when else ''}成績 {course.score:g} 分）")
        if len(lines) == 3:
            break
    return lines


def _projects(student, required):
    from app.services.package_service import _confirmed_records
    records = _confirmed_records(student, ("project",), required)
    # 專題章也收實習和學習檔案；表上問的是「專題／作業／作品集」，真正的專題排前面
    return sorted(records, key=lambda record: record.category != "project")[:2]


def _other_lines(student, required):
    """多元表現：競賽、證照、社團幹部各挑最近的，最多 3 項。"""
    from app.services.package_service import _confirmed_credentials, _confirmed_records
    lines = []
    for record in reversed(_confirmed_records(student, ("competition",), required)):
        lines.append(_short(f"{record.title}{'：' + record.achievement if record.achievement else ''}"))
    for credential in reversed(_confirmed_credentials(student, required)):
        lines.append(_short(credential.credential_name))
    for record in reversed(_confirmed_records(student, ("leadership", "activity"), required)):
        lines.append(_short(record.title))
    return list(dict.fromkeys(lines))[:3]


def _fill_ntub_form_a(document, student, program):
    required = package_exclusion.required_keys(program)
    paragraphs = [p for table in document.tables for row in table.rows for cell in _unique(row.cells) for p in cell.paragraphs]
    text = lambda p: p.text.strip()  # noqa: E731
    name = next((p for p in paragraphs if text(p).startswith("申請者姓名：")), None)
    school = next((p for p in paragraphs if text(p).startswith("就讀學校：")), None)
    sections = {key: index for index, p in enumerate(paragraphs)
                for key in ("三、", "四、", "五、", "六、") if text(p).startswith(key)}
    if name is None or school is None or len(sections) != 4:
        return False   # 學校改過表格：不填

    def numbered(start, end):
        return [p for p in paragraphs[start + 1:end] if re.fullmatch(r"[123]\.", text(p))]

    _set(name, f"申請者姓名：{student.display_name}")
    _set(school, f"就讀學校：{SCHOOL_NAME}；科別：{DEPARTMENT_NAME}")
    for slot, line in zip(numbered(sections["三、"], sections["四、"]), _course_lines(student, required)):
        _set(slot, f"{text(slot)} {line}")
    block = paragraphs[sections["四、"] + 1:sections["五、"]]
    titles = [p for p in block if re.match(r"[12]\.專題/作業/作品集名稱：", text(p))]
    summaries = [p for p in block if text(p).startswith("重要成果簡述：")]
    for title, summary, record in zip(titles, summaries, _projects(student, required)):
        _set(title, f"{text(title)}{_short(record.title)}")
        detail = _short(record.achievement or record.description or record.role)
        if detail:
            _set(summary, f"重要成果簡述：{detail}")
    for slot, line in zip(numbered(sections["五、"], sections["六、"]), _other_lines(student, required)):
        _set(slot, f"{text(slot)} {line}")
    return True


def _unique(cells):
    seen, result = set(), []
    for cell in cells:   # 合併儲存格在 python-docx 會重複出現
        if id(cell._tc) not in seen:
            seen.add(id(cell._tc))
            result.append(cell)
    return result


# 表件名稱含這些字 → 用哪個函式填。要多支援一張表：寫一個函式，在這裡加一行。
FILLERS = (("自我推薦摘要表", _fill_ntub_form_a),)


# 功能 S-60｜共用程式
def fill(label, content, student, program):
    """回傳帶入資料後的檔案內容（和空白表同一種格式）；這張表還不會填、或找不到該填的位置，回傳 None。"""
    if content.startswith(b"%PDF"):
        if re.search(r"推薦(函|信|書)", label or ""):      # 推薦函上的「姓名」是推薦人，不是學生
            return None
        from app.services import school_form_pdf
        try:
            return school_form_pdf.fill_pdf(content, school_form_pdf.student_values(student, program),
                                            school_form_pdf.latest_essay(student, program) if "自傳" in label else "")
        except Exception:
            return None
    filler = next((function for keyword, function in FILLERS if keyword in (label or "")), None)
    if filler is None or not content.startswith(b"PK\x03\x04"):
        return None
    try:
        document = Document(BytesIO(content))
        if not filler(document, student, program):
            return None
    except Exception:   # 學校的檔案壞掉或格式特殊：只給空白表，不讓打包失敗
        return None
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()
