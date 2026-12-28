"""各班證照張數表（2026-12-28）：照科辦貼在牆上的統計表，一列一班、一欄一種證照，每格「已拿到／目標」。

- 對象：在學（啟用中）且有入學學年度的學生，和「達成率與預警」同一批人；班級名稱也用同一套（沒有班級的列在「未分班」、延畢生列在「延畢」）。
- 只數「已確認」的證照（`CredentialRecord.confirmation_status == "confirmed"`）。同一位學生同一種證照重複上傳只算一張
  （七個證照欄、未分項、其他證照都是同一種算法：每位學生每種證照算一張）。
- 名稱比對沿用 `graduation_check_service._squash`（去空白、括號、各種橫線與全形字），不另寫一套。
- 欄位與目標成數是常數，來源：科辦 115-05-28 統計表。目標張數＝班級人數 × 成數，四捨五入到整數（.5 一律進位）。
- 會計只寫「會計事務丙級」沒寫哪一項的，放「未分項」另外列出，不算進任一欄也不丟掉；對不到任何一欄的證照不列，只在頁尾寫張數。
- 只算張數，不帶學生姓名、學號。不加資料表、不寫入任何資料。
- 已知限制：學生沒上傳的證照系統不知道，數字只會小於或等於科辦的人工統計。
"""

from datetime import datetime
from io import BytesIO

from app.models import CredentialRecord, StudentProfile, User
from app.services import sheet_safe
from app.services.graduation_check_service import _squash

SOURCE = "科辦 115-05-28 統計表"
UNSPLIT, OTHER = "unsplit", "other"

# (代號, 欄名, 目標成數：幾成；None＝不設目標，只寫張數)
COLUMNS = [
    ("soft_c", "軟體應用丙級", 8),
    ("web_c", "網頁設計丙級", 6),
    ("hard_c", "硬體裝修丙級", 5),
    ("soft_b", "軟體應用乙級", 6),
    ("design_c", "軟體設計丙級", 5),
    ("acct_info_c", "會計資訊項丙級", 4),
    ("acct_manual_c", "會計人工項丙級", None),
]
# 名稱裡有這個詞、而且是這個級別，就算這一欄（會計另外判斷，見 column_of）
_KEYWORDS = [("soft_c", "軟體應用", "丙級"), ("web_c", "網頁設計", "丙級"), ("hard_c", "硬體裝修", "丙級"),
             ("soft_b", "軟體應用", "乙級"), ("design_c", "軟體設計", "丙級")]

RULES = [
    "對象：在學、有入學學年度的學生，和「達成率與預警」是同一批人。",
    "只算學生已上傳、而且已確認的證照；每位學生每種證照算一張（同一種重複上傳不會多算），未分項與其他證照也是這樣算。",
    f"目標張數＝班級人數 × 目標成數，四捨五入到整數。目標成數來源：{SOURCE}。會計人工項丙級不設目標，只寫張數。",
    "合計列的「還差」是把各班還差的張數加起來；已經超過目標的班，多出來的張數不拿去抵別班的缺。",
    "學生沒上傳的證照系統不知道，所以這裡的數字只會小於或等於科辦的人工統計；還是要核對誰沒上傳。",
]


def target_count(students, tenths):
    """班級人數 × 成數，四捨五入到整數（.5 進位）。用整數算，不用內建 round（它遇到 .5 會取偶數，22.5 變 22）。"""
    if tenths is None:
        return None
    return (students * tenths * 2 + 10) // 20


def _level(record):
    name, level = _squash(record.credential_name), _squash(record.level)
    for word in ("丙級", "乙級"):  # 順序和 graduation_check_service.classify_credential 相同：先看丙級
        if word in level or word in name:
            return word
    return None


def column_of(record):
    """這張證照算哪一欄：回傳欄位代號、"unsplit"（會計丙級沒寫哪一項）或 "other"（不在這張表上）。"""
    name, level = _squash(record.credential_name), _level(record)
    if "會計" in name and level == "丙級":
        if "資訊" in name:
            return "acct_info_c"
        if "人工" in name:
            return "acct_manual_c"
        return UNSPLIT
    for key, word, want in _KEYWORDS:
        if word in name and level == want:
            return key
    return OTHER


def _cells(students, got):
    cells = []
    for key, _label, tenths in COLUMNS:
        target = target_count(students, tenths)
        cells.append({"key": key, "got": got.get(key, 0), "target": target,
                      "met": bool(target) and got.get(key, 0) >= target})
    return cells


def build():
    """回傳 {"columns", "rows", "total", "unsplit", "other", "students", "generated_at"}。沒有學生時 rows 是空的。"""
    from app.services.filter_guard import class_grade_order
    profiles = (StudentProfile.query.join(User, User.id == StudentProfile.user_id)
                .filter(User.role == "student", User.is_active.is_(True), StudentProfile.admission_year.isnot(None)).all())
    class_of = {p.user_id: p.class_name or ("延畢" if p.deferred_graduation else "未分班") for p in profiles}
    students = {}
    for name in class_of.values():
        students[name] = students.get(name, 0) + 1
    # 每位學生每種證照算一張：欄位與未分項用 (學生, 欄位) 去重；其他證照用 (學生, 正規化後的名稱, 級別) 去重
    seen, got, unsplit, other = set(), {name: {} for name in students}, {name: 0 for name in students}, 0
    for record in CredentialRecord.query.filter_by(confirmation_status="confirmed").all():
        name = class_of.get(record.student_id)
        if name is None:
            continue
        key = column_of(record)
        mark = (record.student_id, key, _squash(record.credential_name), _level(record) or _squash(record.level)) \
            if key == OTHER else (record.student_id, key)
        if mark in seen:
            continue
        seen.add(mark)
        if key == OTHER:
            other += 1
        elif key == UNSPLIT:
            unsplit[name] += 1
        else:
            got[name][key] = got[name].get(key, 0) + 1
    rows = [{"class_name": name, "students": students[name], "cells": _cells(students[name], got[name]),
             "unsplit": unsplit[name]}
            for name in sorted(students, key=class_grade_order)]
    total_cells = []
    for index, (key, _label, tenths) in enumerate(COLUMNS):
        target = sum(row["cells"][index]["target"] for row in rows) if tenths is not None else None
        have = sum(row["cells"][index]["got"] for row in rows)
        # 12-28 大測試 F-28：合計的「還差」是各班缺口相加（超標的班多出來的張數不拿去抵別班的缺）
        short = sum(max(0, row["cells"][index]["target"] - row["cells"][index]["got"]) for row in rows) if tenths is not None else 0
        total_cells.append({"key": key, "got": have, "target": target, "met": bool(target) and have >= target,
                            "short": short})
    return {
        "columns": [{"key": key, "label": label, "tenths": tenths} for key, label, tenths in COLUMNS],
        "rows": rows,
        "total": {"class_name": "合計", "students": sum(students.values()), "cells": total_cells,
                  "unsplit": sum(unsplit.values())},
        "unsplit": sum(unsplit.values()), "other": other, "students": sum(students.values()),
        "generated_at": datetime.now(), "source": SOURCE,
    }


def export_filename():
    return f"各班證照張數_{datetime.now():%Y%m%d}.xlsx"


def export_xlsx():
    """Excel 與畫面同一份 `build` 結果：每種證照兩欄（已拿到、目標），最後一列合計，下面附說明。"""
    import openpyxl
    from openpyxl.styles import Font
    data = build()
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "各班證照張數"
    header = ["班級", "學生人數"]
    for column in data["columns"]:
        header.append(f"{column['label']} 已拿到")
        if column["tenths"] is not None:
            header.append(f"{column['label']} 目標（{column['tenths']} 成）")
    header.append("會計丙級未分項")
    sheet.append(sheet_safe.safe_row(header))
    for row in [*data["rows"], data["total"]]:
        line = [row["class_name"], row["students"]]
        for cell in row["cells"]:
            line.append(cell["got"])
            if cell["target"] is not None:
                line.append(cell["target"])
        line.append(row["unsplit"])
        sheet.append(sheet_safe.safe_row(line))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "B2"
    sheet.column_dimensions["A"].width = 18
    sheet.append([])
    sheet.append([f"統計時間：{data['generated_at']:%Y-%m-%d %H:%M}"])
    sheet.append([f"另有其他證照 {data['other']} 張未列入。"])
    for line in RULES:
        sheet.append([line])
    stream = BytesIO()
    book.save(stream)
    stream.seek(0)
    return stream
