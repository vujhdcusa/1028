"""W1（2026-11-25）：導師與主任看到的資料要一致。僅為測試資料。

P-02 導師 Excel「統計」公式要算得出人數；P-03 畢業缺口只有一份判定、各頁用語一致；
P-06 沒有自傳不能確認、主任頁不再寫「已通過」；主任匯出「全年級」「依班級」兩個入口。
"""
import re
from datetime import date
from io import BytesIO

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, ClassAdvisor, LearningProfileOutput, PackageReview, StudentProfile,
                        StudentTarget, User)
from app.services import (autobiography_service, chief_student_view, graduation_case_service,
                          graduation_check_service, meeting_stats, review_snapshot_service, teacher_attention,
                          teacher_export)
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())

# 學號 -> (姓名, 整體判定, 有自傳草稿, 送審狀態)
SPEC = {
    "G": ("缺口生", "gap", True, "pending"),
    "M": ("達標生", "met", True, "confirmed"),
    "W": ("待確認生", "waiting", False, None),
    "P": ("修課生", "progress", False, None),
}
SHORT = {"met": "已達門檻", "gap": "有缺口", "waiting": "資料待確認", "progress": "修課中"}


def _fake_assess(student, today=None, curriculum=None):
    overall = SPEC[student.student_profile.student_no][1]
    results = {"met": "met", "gap": "gap", "waiting": "insufficient_data", "progress": "progress"}[overall]
    items = {"certificates": {"result": results, "unit": "張", "current_amount": 1 if overall == "gap" else None}}
    items["required_credits"] = {"result": results, "unit": "學分", "current_amount": 6 if overall == "gap" else None}
    return {"stage": {"grade": 5, "formal": True}, "items": items}


@pytest.fixture
def world(monkeypatch, tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        for name, role, title in (("tea", "teacher", None), ("chief", "staff", "主任"), ("assist", "staff", "科助")):
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        program = AdmissionProgram(program_code="T1", admission_year=YEAR, school_name="測試大學",
                                   department_name="資訊管理系", status="published")
        db.session.add(program)
        db.session.flush()
        teacher = User.query.filter_by(username="tea").one()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="甲班", school_year=YEAR))
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="乙班", school_year=YEAR))
        for no, (name, _overall, has_draft, review) in SPEC.items():
            student = User(username=no, display_name=name, role="student")
            student.set_password("pw")
            db.session.add(student)
            db.session.flush()
            db.session.add(StudentProfile(user_id=student.id, student_no=no, class_name="乙班" if no == "P" else "甲班",
                                          admission_year=YEAR - 4))
            db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
            if has_draft:
                db.session.add(LearningProfileOutput(
                    student_id=student.id, output_type=autobiography_service.OUTPUT_TYPE, source_snapshot_json={},
                    content_json={"program_id": program.id, "version": 1, "provider": "demo",
                                  "paragraphs": [{"title": "段一", "text": "測試自傳一二三四五"}]}))
                db.session.flush()
            if review:
                draft = autobiography_service.latest_draft(student, program)
                db.session.add(PackageReview(
                    student_id=student.id, rule_version_id=program.id, status=review,
                    snapshot_json={"taken_at": "t0", "autobiography": {"output_id": draft.id, "version": 1}, "facts": []}))
        db.session.commit()
    monkeypatch.setattr(graduation_check_service, "assess", _fake_assess)
    return app


def login(app, name):
    client = app.test_client()
    client.post("/staff/login" if name in ("chief", "assist", "tea") else "/login",
                data={"username": name, "password": "pw"})
    return client


def student(no):
    return User.query.join(StudentProfile).filter(StudentProfile.student_no == no).one()


# ---------- P-03：只有一份判定 ----------

def test_shared_status_is_the_only_judgement(world):
    with world.app_context():
        for no, (_n, overall, *_rest) in SPEC.items():
            status = graduation_check_service.student_status(student(no))
            assert status["key"] == overall and status["label"] == SHORT[overall], no
        gap = graduation_check_service.student_status(student("G"))
        assert [item["text"] for item in gap["gap_items"]] == ["專業證照差 1 張", "必修學分差 6 學分"]


def test_every_page_uses_the_same_number_and_wording(world):
    with world.app_context():
        students = [student(no) for no in SPEC]
        # 導師首頁／畢業門檻：沒有案件資料表也要算出缺口
        overview = graduation_case_service.class_overview(students)
        assert (overview["total"], overview["met"], overview["gap"], overview["data"], overview["other"]) == (4, 1, 1, 1, 1)
        assert [row["student"].display_name for row in overview["priority"]][0] == "缺口生"
        # 導師名單（Excel 同一份資料）
        rows = {r["student_no"]: r["graduation_status"] for r in teacher_export.build_class_overview_rows(students)}
        assert rows["G"].startswith("有缺口") and rows["M"] == "已達門檻"
        assert rows["W"] == "資料待確認" and rows["P"] == "修課中"
        # 導師關心預警
        flags = {row["student"].student_profile.student_no: row for row in teacher_attention.build(students)}
        assert any(flag["label"] == "畢業門檻有缺口" and "必修學分差 6 學分" in flag["basis"] for flag in flags["G"]["flags"])
        assert all(flag["label"] != "畢業門檻有缺口" for flag in flags.get("M", {"flags": []})["flags"])
        # 主任全年級
        listed = {r["profile"].student_no: r for r in chief_student_view.students()}
        expected = {no: SHORT[spec[1]] for no, spec in SPEC.items()}
        assert {no: r["status_label"] for no, r in listed.items()} == expected
        # 主任達成率與預警名單
        chief = User.query.filter_by(username="chief").one()
        members = {m["student_no"]: m["grad_label"] for m in meeting_stats.members(chief, "students")}
        assert members == expected


def test_dashboard_and_pages_show_the_gap_person(world):
    client = login(world, "tea")
    home = client.get("/teacher/dashboard").get_data(as_text=True)
    assert "有缺口 1、" in home  # 設計評審 T1 拿掉重複數字卡，人數改在「畢業門檻」入口卡
    assert "缺口生" in client.get("/teacher/graduation").get_data(as_text=True)
    chief = login(world, "chief")
    page = chief.get("/staff/students").get_data(as_text=True)
    assert "有缺口" in page and "資料待確認" in page and "修課中" in page and "已達門檻" in page
    assert len(re.findall("缺口生", chief.get("/staff/meeting/list?metric=alert&group_by=class").get_data(as_text=True))) >= 1


# ---------- P-02：Excel 統計公式 ----------

def _evaluate_counts(book):
    """把「統計」工作表裡的 COUNTIF 公式用資料欄實際算一遍（不依賴 Excel）。"""
    overview, stats = book["班級總覽"], book["統計"]
    statuses = [row[4] for row in overview.iter_rows(min_row=2, values_only=True)]
    out = {}
    for name, formula in stats.iter_rows(min_row=2, max_col=2, values_only=True):
        terms = re.findall(r'COUNTIF\([^,]+,\s*"([^"]+)"\)', formula)
        if terms:
            out[name] = sum(statuses.count(term) for term in terms)
    return out


def test_teacher_excel_stats_count_real_statuses(world):
    with world.app_context():
        book = openpyxl.load_workbook(teacher_export.export_class_overview_xlsx([student(no) for no in SPEC]))
        statuses = [row[4] for row in book["班級總覽"].iter_rows(min_row=2, values_only=True)]
        assert "—" not in statuses
        counts = _evaluate_counts(book)
        assert counts["已送審人數"] == 2          # G 等待導師、M 導師已確認
        assert counts["尚未起稿人數"] == 2        # W、P
        assert "IFERROR" in book["統計"]["B4"].value  # 空班級不會出現除以零


# ---------- P-06 ----------

def test_cannot_confirm_without_autobiography(world):
    with world.app_context():
        teacher = User.query.filter_by(username="tea").one()
        program = AdmissionProgram.query.one()
        w = student("W")
        review = PackageReview(student_id=w.id, rule_version_id=program.id, status="pending",
                               snapshot_json={"taken_at": "t0", "autobiography": None, "facts": []})
        db.session.add(review)
        db.session.commit()
        with pytest.raises(review_snapshot_service.ReviewChanged) as raised:
            review_snapshot_service.decide(review, teacher, "confirmed", "", "t0")
        assert raised.value.code == "no_autobiography"
        assert review.status == "pending"
        # 需要修改仍然可以（請學生補自傳）
        review_snapshot_service.decide(review, teacher, "needs_revision", "請先寫自傳", "t0")
        assert review.status == "needs_revision"


def test_confirm_with_autobiography_still_works_and_teacher_page_explains(world):
    with world.app_context():
        teacher = User.query.filter_by(username="tea").one()
        review = PackageReview.query.filter_by(student_id=student("G").id).one()
        review_snapshot_service.decide(review, teacher, "confirmed", "", "t0")
        assert review.status == "confirmed"
        w = student("W")
        program = AdmissionProgram.query.one()
        db.session.add(PackageReview(student_id=w.id, rule_version_id=program.id, status="pending",
                                     snapshot_json={"taken_at": "t0", "autobiography": None, "facts": []}))
        db.session.commit()
        w_id = w.id
    page = login(world, "tea").get(f"/teacher/students/{w_id}").get_data(as_text=True)
    assert "學生還沒有自傳" in page
    # 2026-11-30 導師頁改版：不能確認時不顯示「確認」，只留「請學生修改」一個動作
    form = page.split("data-tsd-decision", 1)[1].split("</form>", 1)[0]
    assert 'value="confirmed"' not in form
    assert 'name="decision" value="needs_revision"' in form and "請學生修改" in form


def test_chief_page_no_longer_says_passed(world):
    with world.app_context():
        rows = {r["profile"].student_no: r["bio_status_label"] for r in chief_student_view.students()}
        assert rows["M"] == "導師已確認" and rows["G"] == "待審閱"
        assert rows["W"] == "未開始"
        chief = User.query.filter_by(username="chief").one()
        reviews = {m["student_no"]: m["review"] for m in meeting_stats.members(chief, "students")}
        assert reviews["M"] == "導師已確認" and "已通過" not in reviews.values()
    page = login(world, "chief").get("/staff/students").get_data(as_text=True)
    assert "已通過" not in page


# ---------- 主任匯出：全年級、依班級 ----------

def test_chief_export_all_grades_and_by_class(world):
    chief = login(world, "chief")
    page = chief.get("/staff/meeting").get_data(as_text=True)
    assert "data-export-all" in page and "data-export-by-class" in page
    allfile = chief.get("/staff/meeting/export.xlsx?scope=all&class_name=甲班")  # 全年級不吃篩選
    from urllib.parse import unquote
    assert allfile.status_code == 200 and "全年級" in unquote(allfile.headers["Content-Disposition"])
    book = openpyxl.load_workbook(BytesIO(allfile.data))
    assert book["彙總"]["A1"].value == "年級"
    assert book["彙總"].max_row == 3  # 標題、專五、合計
    assert book["名單"].max_row == 5  # 標題＋四位學生
    byclass = openpyxl.load_workbook(BytesIO(chief.get("/staff/meeting/export.xlsx?scope=by_class").data))
    assert byclass["彙總"]["A1"].value == "班級"
    assert {"甲班", "乙班"} <= set(byclass.sheetnames)
    assert byclass["甲班"].max_row == 4 and byclass["乙班"].max_row == 2
    # 與畫面同口徑：彙總合計等於畫面合計
    with world.app_context():
        total = meeting_stats.build(User.query.filter_by(username="chief").one(), group_by="class")["total"]
    assert [c.value for c in byclass["彙總"][byclass["彙總"].max_row]][:3] == ["合計", total["students"], total["grad_met"]]


def test_assistant_export_has_no_roster_and_other_roles_blocked(world):
    # 2026-11-26 起科助預設可看名單；主任關掉「查看全年級學生」後才沒有名單
    from app.extensions import db
    from app.models import SystemSetting
    with world.app_context():
        db.session.add(SystemSetting(key="assistant_perm.student_view", value="0"))
        db.session.commit()
    book = openpyxl.load_workbook(BytesIO(login(world, "assist").get("/staff/meeting/export.xlsx?scope=by_class").data))
    assert book.sheetnames[0] == "彙總" and "名單" not in book.sheetnames and "甲班" not in book.sheetnames
    assert login(world, "tea").get("/staff/meeting/export.xlsx?scope=all").status_code in (302, 401, 403)
    assert login(world, "G").get("/staff/meeting/export.xlsx?scope=all").status_code in (302, 401, 403)
