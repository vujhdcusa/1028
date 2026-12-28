"""建站時匯入各校指定表件：一律待核准，重建資料庫後管理員的決定要留著。"""
import json

import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AuditLog
from scripts import admission_agent_results as results


def site(path):
    return create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path.as_posix()}", "TESTING": True})


def build(path, saved=None):
    app = site(path)
    with app.app_context():
        db.create_all()
        counts = results.load_school_forms()
        return app, counts, results.apply_decisions(saved)


def test_everything_comes_in_as_pending(tmp_path):
    app, (added, _kept, forms), restored = build(tmp_path / "a.db")
    with app.app_context():
        assert added > 200 and forms > 250 and restored == (0, 0)
        assert {row.status for row in AdmissionProgram.query} == {"candidate"}
        assert {row.status for row in AdmissionRequiredForm.query} == {"pending"}


def test_approvals_and_rejections_survive_a_rebuild(tmp_path):
    app, _counts, _restored = build(tmp_path / "old.db")
    with app.app_context():
        kept, dropped = AdmissionProgram.query.filter_by(school_name="慈濟大學").limit(2).all()
        kept.status = dropped.status = "published"
        for form in kept.required_form_rows:
            form.status = "confirmed"
        db.session.add(AuditLog(action=results.REJECTED, target_type="admission_program", target_id=dropped.id,
                                detail_json={"labels": [form.label for form in dropped.required_form_rows]}))
        dropped.required_form_rows = []
        count, codes = len(kept.required_form_rows), (kept.program_code, dropped.program_code)
        db.session.commit()
    build(tmp_path / "middle.db", results.read_decisions(tmp_path / "old.db"))         # 連續重開兩次也要記得
    app, _counts, restored = build(tmp_path / "new.db", results.read_decisions(tmp_path / "middle.db"))
    with app.app_context():
        kept, dropped = (AdmissionProgram.query.filter_by(program_code=code).one() for code in codes)
        assert restored == (2, count) and count == 3
        assert kept.status == dropped.status == "published" and not dropped.required_form_rows
        assert {form.status for form in kept.required_form_rows} == {"confirmed"}
        assert AdmissionProgram.query.filter_by(status="candidate").count() > 200


def test_remaining_programs_come_in_pending_and_keep_decisions(tmp_path):
    """12-17 使用者決定匯入其餘校系：一律待核准、不重複、重開後核准還在。"""
    rows = [row for row in json.loads(results.SCHOOL_PROGRAMS.read_text(encoding="utf-8")) if row["agent"]]  # 人工校系只補總成績，不新增
    app, _counts, _restored = build(tmp_path / "old.db")
    with app.app_context():
        before = AdmissionProgram.query.count()
        assert results.load_school_programs() == (len(rows), 0, 5)      # 5 筆是中華科大進修部漏抓的附表 7（12-28）
        assert AdmissionProgram.query.count() == before + len(rows)
        assert {row.status for row in AdmissionProgram.query} == {"candidate"}
        assert results.load_school_programs() == (0, len(rows), 0)          # 再匯入一次不會加倍
        AdmissionProgram.query.filter_by(program_code=rows[0]["program_code"]).one().status = "published"
        db.session.commit()
    app = site(tmp_path / "new.db")
    with app.app_context():
        db.create_all()
        results.load_school_forms()
        results.load_school_programs()
        assert results.apply_decisions(results.read_decisions(tmp_path / "old.db")) == (1, 0)


def test_remaining_programs_leave_out_the_wrong_prospectus():
    rows = json.loads(results.SCHOOL_PROGRAMS.read_text(encoding="utf-8"))
    day = {row["school_name"] for row in rows if row["admission_category"] == "日間部申請入學"}
    assert not day & {"國立臺北護理健康大學", "正修科技大學"}


def test_forms_added_to_the_file_later_are_not_mistaken_for_rejected_ones(tmp_path):
    app, (_added, _kept, forms), _restored = build(tmp_path / "old.db")
    with app.app_context():
        AdmissionRequiredForm.query.filter_by(label="學經歷總表").delete()      # 舊的站還沒有這張表
        db.session.commit()
    app, _counts, _restored = build(tmp_path / "new.db", results.read_decisions(tmp_path / "old.db"))
    with app.app_context():
        assert AdmissionRequiredForm.query.count() == forms
    assert results.read_decisions(tmp_path / "none.db") is None


def test_ntunhs_evening_program_needs_the_resume_table_but_not_the_recommendation():
    rows = json.loads(results.SCHOOL_FORMS.read_text(encoding="utf-8"))
    nursing = [row for row in rows if row["school_name"] == "國立臺北護理健康大學" and "健康事業" not in row["department_name"]]
    assert len(nursing) == 3
    assert all({form["label"]: form["is_required"] for form in row["forms"]}
               == {"學經歷總表": True, "工作年資證明總表": False, "考生推薦函": False} for row in nursing)


@pytest.mark.parametrize("school, label", [("國立中山大學", "生物科學系備審基本資料表"), ("育達科技大學", "自傳"),
                                           ("亞東科技大學", "護理系二年制進修部考生書面資料審查表")])
def test_forms_the_prospectus_requires_are_marked_required(school, label):
    rows = json.loads(results.SCHOOL_FORMS.read_text(encoding="utf-8"))
    found = [form["is_required"] for row in rows if row["school_name"] == school for form in row["forms"] if form["label"] == label]
    assert found and all(found)


def test_programs_read_from_the_wrong_prospectus_are_left_out():
    rows = json.loads(results.SCHOOL_FORMS.read_text(encoding="utf-8"))
    day = {row["school_name"] for row in rows if row["admission_category"] == "日間部申請入學"}
    assert not day & {"國立臺北護理健康大學", "正修科技大學"}

@pytest.mark.parametrize("category, department, shares", [
    ("日間部申請入學", "會計資訊系", "統測 25%、書面審查 75%"),
    ("日間部申請入學", "財務金融系", "統測 25%、書面審查 75%"),
    ("日間部申請入學", "財政稅務系", "統測 25%、書面審查 75%"),
    ("日間部申請入學", "國際商務系", "統測 40%、書面審查 60%"),
    ("日間部申請入學", "應用外語系", "統測 50%、書面審查 20%、面試 30%"),
    ("日間部申請入學", "企業管理系", "統測 35%、書面審查 30%、面試 35%"),
    ("日間部申請入學", "創意科技與產品設計系(桃園校區)", "統測 10%、書面審查 90%"),
    ("日間部申請入學", "商業設計管理系(桃園校區)", "統測 10%、書面審查 90%"),
    ("進修部單獨招生", "企業管理系", "書面審查 50%、面試 50%"),
    ("進修部單獨招生", "應用外語系", "書面審查 60%、面試 40%"),
    ("插大（轉學考）", "企業管理系", "面試 50%、書面審查 50%"),
    ("插大（轉學考）", "國際商務系", "面試 50%、書面審查 50%"),
    ("插大（轉學考）", "財政稅務系", "面試 50%、書面審查 50%"),
    ("插大（轉學考）", "應用外語系", "筆試 10%、書面審查 90%"),
])
def test_ntub_total_scores_match_the_prospectus(category, department, shares):
    """12-20 對照北商三本 115 簡章原文改正；數字從簡章抄，不是從資料檔算出來的。"""
    rows = json.loads(results.SCHOOL_PROGRAMS.read_text(encoding="utf-8"))
    found = [row for row in rows if (row["school_name"], row["admission_category"], row["department_name"])
             == ("國立臺北商業大學", category, department)]
    assert len(found) == 1
    assert found[0]["total"]["text"] == "總成績：" + shares and found[0]["total"]["pending"]
    assert sum(item["weight_percent"] for item in found[0]["items"]) == 100


def test_ntub_transfer_says_which_grade_and_division():
    rows = json.loads(results.SCHOOL_PROGRAMS.read_text(encoding="utf-8"))
    notes = {row["department_name"]: row["source_note"] for row in rows
             if row["school_name"] == "國立臺北商業大學" and row["admission_category"] == "插大（轉學考）"}
    assert len(notes) == 9 and all("三年級" not in note and ("日間部" in note or "進修部" in note) for note in notes.values())
    assert "二技一年級（進修部）8 名、四技二年級（日間部）2 名" in notes["應用外語系"]
    assert "二技一年級（日間部）1 名、四技二年級（日間部）1 名" in notes["商業設計管理系"]

def test_ntub_im_day_total_is_filled_in_for_the_published_row(tmp_path):
    """12-20：北商資管日間部是人工建立、已公開的校系，總成績算法由資料檔補上；重跑不會重複，也不改狀態。"""
    app = site(tmp_path / "im.db")
    with app.app_context():
        db.create_all()
        db.session.add(AdmissionProgram(program_code="DAY-NTUB-11507", admission_year=115, school_name="國立臺北商業大學",
                                        department_name="資訊管理系（臺北）", admission_category="日間部申請入學",
                                        source_note="測試", status="published", data_origin="manual"))
        db.session.commit()
        for _ in range(2):
            results.load_school_programs()
        row = AdmissionProgram.query.filter_by(program_code="DAY-NTUB-11507").one()
        totals = [note for note in row.highlights if note.get("kind") == "total"]
        assert row.status == "published" and len(totals) == 1
        assert totals[0]["text"] == "總成績：統測 25%、書面審查 75%" and not totals[0].get("pending")
        night = AdmissionProgram.query.filter_by(program_code="NIT-T222114000045").one()
        assert night.status == "candidate" and night.highlights[0]["text"] == "總成績：書面審查 100%"
