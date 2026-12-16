"""把學生已確認的資料帶進學校指定的原始表格（2026-12-12 指導老師：備審輸出要照各校簡章附錄的格式）。

做法：拿學校的原始空白表，只在空白處填字，學校印好的版面、標題、說明文字一個字都不改。
- 印在簡章裡的 PDF 空白表：看欄位名稱自動填，不分學校（規則在 school_form_pdf.py）。
- Word 空白表：目前會填北商資管的「自我推薦摘要表（表 A）」；其他 Word 表先給原始空白表。
  表 A 可以線上填（school_form_answers.py）：學生存過就照學生填的寫，沒存過才用系統資料帶入。

規則：
- 只帶「已確認、而且學生願意放進備審」的資料；不呼叫 AI、不把資料送到外面。
- 要學生自己寫或自己決定的欄位不代填：個人特質、個人或小組完成的勾選、補充說明（學生線上填了才寫進去）、簽名與日期。
- 學校改過表格、找不到該填的位置時，整份不填（回傳 None），寧可只給空白表也不要填錯。
"""
import re
from copy import deepcopy
from io import BytesIO

from docx import Document
from docx.oxml.ns import qn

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


def _answer(paragraph, *values):
    """把答案放進學校畫底線的空格：第一個值進第一格、第二個值進第二格；字體、大小、底線都沿用學校的，沒答案的格子不動。"""
    blanks, previous = [], False
    for run in paragraph.runs:
        if run.underline:
            blanks[-1].append(run) if previous else blanks.append([run])
        previous = bool(run.underline)
    if len(blanks) < len(values):
        return False
    for blank, value in zip(blanks, values):
        if value:
            blank[0].text = value
            for run in blank[1:]:
                run.text = ""
    return True


def _write_empty(paragraph, text):
    """學校留白的一行：照那一行原本設定的字體寫。"""
    run = paragraph.add_run(text)
    mark = paragraph._p.pPr.find(qn("w:rPr")) if paragraph._p.pPr is not None else None
    if mark is not None:
        run._r.insert(0, deepcopy(mark))
    return True


def _tick(paragraph, number):
    """把這一行第 number 個 □ 改成 ■（從 1 起算），其他字不動。"""
    for run in paragraph.runs:
        count = run.text.count("□")
        if number <= count:
            parts = run.text.split("□")
            run.text = "□".join(parts[:number]) + "■" + "□".join(parts[number:])
            return True
        number -= count
    return False


def _short(text, limit=SUMMARY_LIMIT):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _semester(course):
    year = course.school_year
    grade = f"專{'一二三四五'[year - 1]}" if year and 1 <= year <= 5 else (course.grade_level or "")
    term = {"1": "上", "2": "下", "上": "上", "下": "下"}.get(str(course.semester or "").strip(), "")   # 兩種存法都有
    return f"{grade}{term}".strip()


def _course_lines(student, required, limit=3):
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
        if len(lines) == limit:
            break
    return lines


def _projects(student, required, limit=2):
    from app.services.package_service import _confirmed_records
    # 專題章也收實習；表上問的是「專題／作業／作品集」，實習不是，不放進來。真正的專題排前面
    records = [record for record in _confirmed_records(student, ("project",), required) if record.category != "internship"]
    return sorted(records, key=lambda record: record.category != "project")[:limit]


def _other_lines(student, required, limit=3):
    """多元表現：競賽、證照、社團幹部，最近的排前面；表上最多 3 項。"""
    from app.services.package_service import _confirmed_credentials, _confirmed_records
    lines = []
    for record in reversed(_confirmed_records(student, ("competition",), required)):
        lines.append(_short(f"{record.title}{'：' + record.achievement if record.achievement else ''}"))
    for credential in reversed(_confirmed_credentials(student, required)):
        lines.append(_short(credential.credential_name))
    for record in reversed(_confirmed_records(student, ("leadership", "activity"), required)):
        lines.append(_short(record.title))
    return list(dict.fromkeys(lines))[:limit]


def _fill_ntub_form_a(document, student, program):
    """每一格都填得進去才算成功；有一格找不到位置（學校改版）就整份不填，不能默默少一段。"""
    from app.services import school_form_answers
    value = school_form_answers.answers(student, program)
    paragraphs = [p for table in document.tables for row in table.rows for cell in _unique(row.cells) for p in cell.paragraphs]
    text = lambda p: p.text.strip()  # noqa: E731
    name = next((p for p in paragraphs if text(p).startswith("申請者姓名：")), None)
    school = next((p for p in paragraphs if text(p).startswith("就讀學校：")), None)
    sections = {key: index for index, p in enumerate(paragraphs)
                for key in ("二、", "三、", "四、", "五、", "六、") if text(p).startswith(key)}
    if name is None or school is None or len(sections) < 5:
        return False

    def lines(start, end, values):
        slots = [p for p in paragraphs[sections[start] + 1:sections[end]] if re.fullmatch(r"[123]\.", text(p))]
        values = [v for v in values if v]
        return len(slots) >= len(values) and all([_answer(p, v) for p, v in zip(slots, values)])

    def free_text(key, answer):
        slot = next(iter(paragraphs[sections[key] + 1:sections[key] + 2]), None)
        if not answer:
            return True
        if slot is None or text(slot) and "免填" not in text(slot):
            return False
        return _answer(slot, answer) if text(slot) else _write_empty(slot, answer)

    block = paragraphs[sections["四、"] + 1:sections["五、"]]
    starts = [i for i, p in enumerate(block) if re.match(r"[12]\.專題/作業/作品集名稱：", text(p))]
    projects = [p for p in value["projects"] if p["title"]]
    done = [_answer(name, student.display_name), _answer(school, SCHOOL_NAME, DEPARTMENT_NAME),
            free_text("二、", value["traits"]), lines("三、", "四、", value["courses"]),
            lines("五、", "六、", value["others"]), free_text("六、", value["extra"]), len(starts) >= len(projects)]
    for start, end, project in zip(starts, [*starts[1:], len(block)], projects):
        done.append(_answer(block[start], project["title"]))
        part = block[start + 1:end]
        find = lambda word: next((p for p in part if word in text(p)), None)  # noqa: E731
        for word, key in (("重要成果簡述：", "summary"), ("參與競賽表現：", "contest")):
            if project[key]:
                done.append(find(word) is not None and _answer(find(word), project[key]))
        if project["done_by"]:
            done.append(find("小組完成") is not None and _tick(find("小組完成"), 1 if project["done_by"] == "self" else 2))
    return all(done)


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
