"""把招生管道 Agent 找到的校系、評分項目、指定表件，從一個資料庫搬到另一個資料庫。

用途：Agent 在測試用的資料庫跑完（一次要幾十分鐘），核對過再搬進正式資料庫，不用重跑。
- 匯出：python scripts/admission_agent_results.py export 115 結果.json
- 匯入：python scripts/admission_agent_results.py import 結果.json
讀寫哪個資料庫看 .env 的設定，跟系統用的同一個。
匯入一律存成「候選」「待核准」，要管理員核准；已經有的校系（同學年度同代號，或同校同系同管道）不會被改。

展示站每次重開都重建資料庫，所以 run_demo.py 建站時會自己匯入 app/content/school_forms_115.json（有指定表件的校系）與 school_programs_115.json（其餘校系），
並用 read_decisions()／apply_decisions() 把管理員在舊資料庫按過的核准、退回帶過來，不用每次重核。
"""

import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import AdmissionProgram, AdmissionRequiredForm, AdmissionRequirementItem, AuditLog  # noqa: E402
from app.services import admission_channel_agents as channels  # noqa: E402
from app.services import admission_score_reader as reader  # noqa: E402
from app.services.admission_agent_service import _normalize_name  # noqa: E402

PROGRAM = ("program_code", "admission_year", "school_name", "department_name", "admission_category", "source_url", "source_note")
ITEM = ("source_item_name", "weight_percent", "mapped_categories", "requirement", "sort_order")
FORM = ("label", "appendix_ref", "prospectus_page", "filled_by", "is_required", "download_url", "note", "kind", "form_pages", "official_page_url")


def _pick(row, fields):
    return {field: getattr(row, field) for field in fields}


def _key(row):
    return (row["admission_year"], channels._school_key(row["school_name"]), _normalize_name(row["department_name"]),
            row["admission_category"])


def export(year):
    """Agent 找到的校系；人工建立的校系只帶 Agent 替它找到的指定表件。"""
    rows = []
    for program in AdmissionProgram.query.filter_by(admission_year=year).order_by(AdmissionProgram.id):
        pending = [_pick(form, FORM) for form in program.required_form_rows if form.status == "pending"]
        if program.data_origin == "agent" or pending:
            rows.append({**_pick(program, PROGRAM), "agent": program.data_origin == "agent",
                         "total": reader.total_of(program, False) if program.data_origin == "agent" else None,
                         "items": [_pick(item, ITEM) for item in program.items], "forms": pending})
    return rows


def load(rows):
    """回傳 (新增的校系, 已經有所以沒動的, 新增的指定表件)。"""
    known = {}
    for program in AdmissionProgram.query.all():
        known[(program.admission_year, program.program_code)] = program
        known[_key(_pick(program, PROGRAM))] = program
    added = kept = forms = 0
    for row in rows:
        program = known.get((row["admission_year"], row["program_code"])) or known.get(_key(row))
        if program is None and not row["agent"]:
            continue        # 那邊沒有這個人工校系，表件沒有地方放
        if program is None:
            program = AdmissionProgram(**{field: row[field] for field in PROGRAM}, status="candidate", data_origin="agent",
                                       checked_at=date.today())
            if row.get("total"):
                reader.keep_total(program, {**row["total"], "pending": True})
            program.items = [AdmissionRequirementItem(**item, mapping_status="pending") for item in row["items"]]
            db.session.add(program)
            known[(row["admission_year"], row["program_code"])] = known[_key(row)] = program
            added += 1
        else:
            kept += 1
            # 人工建立、已經公開的校系：檔案裡有寫總成績算法、站上還沒有的話補上（12-20 北商資管日間部）
            if not row["agent"] and row.get("total") and not reader.total_of(program, False):
                reader.keep_total(program, row["total"])
        have = {form.label for form in program.required_form_rows}
        for form in row["forms"]:
            if form["label"] not in have:
                program.required_form_rows.append(AdmissionRequiredForm(**form, status="pending"))
                forms += 1
    db.session.commit()
    return added, kept, forms


REJECTED = "program.required_forms.reject"        # 管理員按「退回」時留下的操作紀錄
SCHOOL_FORMS = Path(__file__).resolve().parents[1] / "app" / "content" / "school_forms_115.json"


SCHOOL_PROGRAMS = SCHOOL_FORMS.with_name("school_programs_115.json")


def load_school_programs():
    """其餘 Agent 讀到的 115 學年度校系（2026-12-17 使用者決定匯入），一律待核准。要在 load_school_forms() 之後跑。
    沒放進檔案的：讀錯簡章的 7 筆、站上已有 116 學年度同校系或同代號的（學生端同代號只顯示最新學年度）。"""
    return load(json.loads(SCHOOL_PROGRAMS.read_text(encoding="utf-8")))


def load_school_forms():
    """有指定表件的校系（2026-12-16 使用者決定匯入），一律待核准。"""
    return load(json.loads(SCHOOL_FORMS.read_text(encoding="utf-8")))


def read_decisions(db_path):
    """重建前，從舊資料庫讀出管理員對 Agent 校系與指定表件的決定。只讀；沒有舊資料就回傳 None。"""
    if not Path(db_path).is_file():
        return None
    con = None
    try:
        con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        programs = {(year, code): (status, origin) for year, code, status, origin in con.execute(
            "SELECT admission_year, program_code, status, data_origin FROM admission_rule_versions")}
        forms = {(year, code, label): status for year, code, label, status in con.execute(
            "SELECT p.admission_year, p.program_code, f.label, f.status FROM admission_required_forms f "
            "JOIN admission_rule_versions p ON p.id = f.rule_version_id")}
        rejected = {(year, code, label) for year, code, detail in con.execute(
            "SELECT p.admission_year, p.program_code, a.detail_json FROM audit_logs a "
            "JOIN admission_rule_versions p ON p.id = a.target_id WHERE a.action = ?", (REJECTED,))
            for label in json.loads(detail or "{}").get("labels", [])}
    except sqlite3.Error:
        return None
    finally:
        if con:
            con.close()
    return {"programs": programs, "forms": forms, "rejected": rejected}


def apply_decisions(saved):
    """寫回新資料庫：核准過的照樣核准，退回過的不再出現。回傳 (校系, 表件) 各恢復幾筆核准。"""
    programs = forms = 0
    for program in AdmissionProgram.query.all() if saved else ():
        key = (program.admission_year, program.program_code)
        if key not in saved["programs"]:
            continue
        status, origin = saved["programs"][key]
        dropped = []
        if program.data_origin == "agent" and origin == "agent" and program.status != status:
            program.status = status
            programs += status == "published"
        for form in list(program.required_form_rows):
            before = saved["forms"].get((*key, form.label))
            if form.status == "pending" and before == "confirmed":
                form.status = before
                forms += 1
            elif before is None and (*key, form.label) in saved["rejected"]:
                program.required_form_rows.remove(form)
                dropped.append(form.label)
        if dropped:         # 操作紀錄也跟著資料庫重建，要再記一次，下次重開才認得
            db.session.add(AuditLog(action=REJECTED, target_type="admission_program", target_id=program.id,
                                    detail_json={"labels": dropped, "note": "重建資料庫時沿用之前的退回"}))
    db.session.commit()
    return programs, forms


if __name__ == "__main__":
    from app import create_app
    with create_app().app_context():
        if len(sys.argv) == 4 and sys.argv[1] == "export":
            rows = export(int(sys.argv[2]))
            Path(sys.argv[3]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"匯出 {len(rows)} 個校系")
        elif len(sys.argv) == 3 and sys.argv[1] == "import":
            print("新增校系 %d 個、已經有的 %d 個沒動、新增指定表件 %d 筆" % load(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))))
        else:
            print(__doc__)
