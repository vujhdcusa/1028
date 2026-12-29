"""科辦一次匯入全班缺曠（使用者 2026-12-03：「做一個讓科辦一次匯入全班缺曠的功能」）。

做法：科辦在 Excel 整理好（一列＝一位學生一個學期），整塊複製貼上 → 系統先列出預覽與有問題的列 → 按確認才存檔。
- 欄位用第一列的標題認：一定要有「學號」和至少一種假別；「學年度」「學期」可以放在表格裡，也可以用頁面上選的那一組。
- 假別和學生自己匯入用同一份（attendance_import.LABELS，11 種假別＋兩個時數），存進同一張表 attendance_summaries。
- 只存學期合計、不存逐日明細；不送任何外部 AI（專題個資規則）。
- 有問題的列不存，其他列照常存；同一位學生同一學期已經有資料時，這次有填的假別整組換成新的（和學生自己匯入相同）。
- 操作紀錄只記人數與列數，不記學號、姓名、缺曠數字。
"""
import re
import unicodedata

from app.extensions import db
from app.models import AttendanceSummary, StudentProfile, User
from app.services import attendance_import as base
from app.services import audit_service

MAX_ROWS = 500          # 一次最多幾列（全科約 400 位學生，一班一學期遠少於這個數）
MAX_CHARS = 200_000     # 貼上的文字上限
STUDENT = "student_no"
NAME = "name"
_EXTRA_HEADERS = {"學號": STUDENT, "學生學號": STUDENT, "帳號": STUDENT, "姓名": NAME, "學生姓名": NAME, "班級": "class"}
TEMPLATE_COLUMNS = ("學號", "姓名", "學年度", "學期", *base.LABELS)


class BulkError(ValueError):
    """整批都不能處理的問題（沒有標題列、沒有學號欄、列數太多）。訊息直接給科辦看。"""


def template_text():
    """給科辦下載的範例表（CSV，Excel 可直接開）：標題列＋一列示範。學號是假的。"""
    example = ["113534901", "王小明", "114", "1", *["0"] * len(base.LABELS)]
    return ",".join(TEMPLATE_COLUMNS) + "\r\n" + ",".join(example) + "\r\n"


def _cells(line):
    line = line.rstrip("\r\n")
    parts = line.split("\t") if "\t" in line else re.split(r"[,，]", line)
    return [unicodedata.normalize("NFKC", part).strip().strip('"') for part in parts]


def _header_key(cell):
    compact = re.sub(r"\s+", "", cell)
    return _EXTRA_HEADERS.get(compact) or base.HEADERS.get(compact)


def _find_header(lines):
    for index, line in enumerate(lines[:10]):
        keys = [_header_key(cell) for cell in _cells(line)]
        if STUDENT in keys and any(key in base.LABELS for key in keys if key):
            return index, keys
    raise BulkError("找不到標題列。第一列要有「學號」和至少一種假別（例如「曠課」「事假」），可以先下載範例表照著填。")


def parse(text, default_year="", default_term="", class_name=""):
    """把貼上的表格讀成 (可以存的列, 有問題的列)。

    可以存的列：{"student": User, "line": 第幾列, "school_year", "semester", "totals": {假別: 數字}}
    有問題的列：{"line": 第幾列, "who": 學號或空白, "message": 原因}
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise BulkError("請先把表格貼進來。")
    if len(text) > MAX_CHARS:
        raise BulkError("貼上的內容太長了，請分班或分學期匯入。")
    lines = [line for line in text.split("\n")]
    start, keys = _find_header(lines)
    body = [(number, line) for number, line in enumerate(lines[start + 1:], start + 2) if line.strip()]
    if not body:
        raise BulkError("標題列下面沒有資料。")
    if len(body) > MAX_ROWS:
        raise BulkError(f"一次最多 {MAX_ROWS} 列，現在是 {len(body)} 列，請分班或分學期匯入。")
    has_year, has_term = base.YEAR in keys, base.TERM in keys
    if not has_year and not str(default_year).strip():
        raise BulkError("表格裡沒有「學年度」欄，請在上面填這批資料的學年度。")
    if not has_term and not str(default_term).strip():
        raise BulkError("表格裡沒有「學期」欄，請在上面選這批資料的學期。")

    class_name = " ".join((class_name or "").split())
    numbers = {cells[keys.index(STUDENT)] for _, line in body
               for cells in [_cells(line)] if len(cells) > keys.index(STUDENT) and cells[keys.index(STUDENT)]}
    students = {}
    if numbers:
        rows = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                .filter(User.role == "student", db.or_(StudentProfile.student_no.in_(numbers), User.username.in_(numbers)))
                .all())
        for student in rows:
            students[student.student_profile.student_no] = student
            students.setdefault(student.username, student)

    good, bad, seen = [], [], set()
    for number, line in body:
        cells = _cells(line)
        values = {key: cells[index] for index, key in enumerate(keys) if key and index < len(cells)}
        who = values.get(STUDENT, "")

        def reject(message):
            bad.append({"line": number, "who": who, "message": message})

        if not who:
            reject("這一列沒有學號。")
            continue
        student = students.get(who)
        if student is None:
            reject("系統裡找不到這個學號的學生。")
            continue
        if not student.is_active:
            reject("這個帳號已停用。")
            continue
        own_class = (student.student_profile.class_name or "").strip()
        if class_name and own_class != class_name:
            reject(f"這位學生不在「{class_name}」（他的班級是「{own_class or '還沒有班級'}」）。")
            continue
        typed_name = values.get(NAME, "")
        if typed_name and typed_name != (student.display_name or ""):
            reject(f"姓名和系統不一樣（表格寫「{typed_name}」、系統是「{student.display_name}」），請確認學號有沒有打錯。")
            continue
        draft = {label: values.get(label, "") for label in base.LABELS}
        draft[base.YEAR] = values.get(base.YEAR, "") if has_year else str(default_year)
        draft[base.TERM] = values.get(base.TERM, "") if has_term else str(default_term)
        try:
            row = base.validated_row(draft)
        except ValueError as error:
            reject(str(error))
            continue
        key = (student.id, row["school_year"], row["semester"])
        if key in seen:
            reject("同一位學生同一學期在這批資料裡出現兩次，只留前面那一列。")
            continue
        seen.add(key)
        year, semester = row.pop("school_year"), row.pop("semester")
        good.append({"student": student, "line": number, "school_year": year, "semester": semester, "totals": row})
    return good, bad


def missing_students(class_name, good):
    """選了班級時：這個班還有哪些學生沒出現在這批資料裡（提醒科辦有沒有漏）。"""
    class_name = " ".join((class_name or "").split())
    if not class_name:
        return []
    listed = {row["student"].id for row in good}
    rows = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .filter(User.role == "student", User.is_active.is_(True), StudentProfile.class_name == class_name)
            .order_by(StudentProfile.student_no).all())
    return [student for student in rows if student.id not in listed]


def save(actor, good, class_name=""):
    """把預覽過、沒問題的列存進 attendance_summaries；回傳 (學生人數, 列數)。呼叫端不用再 commit。"""
    for row in good:
        summary = AttendanceSummary.query.filter_by(
            student_id=row["student"].id, school_year=row["school_year"], semester=row["semester"]
        ).with_for_update().one_or_none()
        if summary is None:
            summary = AttendanceSummary(student_id=row["student"].id, school_year=row["school_year"],
                                        semester=row["semester"])
            db.session.add(summary)
        summary.totals = base.merged_totals(summary.totals, dict(row["totals"]))
        summary.source = "staff"
    students = len({row["student"].id for row in good})
    audit_service.record(actor, "attendance.bulk_import", "attendance_summary", None,
                         {"students": students, "rows": len(good), "class_filter": bool(class_name)})
    db.session.commit()
    return students, len(good)
