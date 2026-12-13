"""把招生管道 Agent 找到的校系、評分項目、指定表件，從一個資料庫搬到另一個資料庫。

用途：Agent 在測試用的資料庫跑完（一次要幾十分鐘），核對過再搬進正式資料庫，不用重跑。
- 匯出：python scripts/admission_agent_results.py export 115 結果.json
- 匯入：python scripts/admission_agent_results.py import 結果.json
讀寫哪個資料庫看 .env 的設定，跟系統用的同一個。
匯入一律存成「候選」「待核准」，要管理員核准；已經有的校系（同學年度同代號，或同校同系同管道）不會被改。
"""

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import AdmissionProgram, AdmissionRequiredForm, AdmissionRequirementItem  # noqa: E402
from app.services import admission_channel_agents as channels  # noqa: E402
from app.services import admission_score_reader as reader  # noqa: E402
from app.services.admission_agent_service import _normalize_name  # noqa: E402

PROGRAM = ("program_code", "admission_year", "school_name", "department_name", "admission_category", "source_url", "source_note")
ITEM = ("source_item_name", "weight_percent", "mapped_categories", "requirement", "sort_order")
FORM = ("label", "appendix_ref", "prospectus_page", "filled_by", "is_required", "download_url", "note", "kind", "form_pages")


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
        have = {form.label for form in program.required_form_rows}
        for form in row["forms"]:
            if form["label"] not in have:
                program.required_form_rows.append(AdmissionRequiredForm(**form, status="pending"))
                forms += 1
    db.session.commit()
    return added, kept, forms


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
