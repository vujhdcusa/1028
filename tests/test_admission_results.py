"""放榜結果：學生回報、導師與科主任核對、統計（使用者 2026-12-27）。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentAdmissionResult, StudentOutcome, StudentProfile, User
from app.services import admission_results, teacher_scope


@pytest.fixture
def setup(monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        for name, role, title in [("chief", "staff", "主任"), ("assist", "staff", "科助"), ("t1", "teacher", None),
                                  ("s1", "student", None), ("s2", "student", None)]:
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        ids = {u.username: u.id for u in User.query.all()}
        db.session.add(StudentProfile(user_id=ids["s1"], student_no="113534901", class_name="測試甲班", admission_year=113))
        db.session.add(StudentProfile(user_id=ids["s2"], student_no="113534902", class_name="測試乙班", admission_year=113))
        db.session.commit()
    # 導師只帶 s1（測試甲班）
    monkeypatch.setattr(teacher_scope, "can_view_student", lambda teacher, student: student.id == ids["s1"])
    monkeypatch.setattr(teacher_scope, "students_for_teacher", lambda teacher: [db.session.get(User, ids["s1"])])
    return app, ids


def login(app, username):
    client = app.test_client()
    client.post("/login" if username.startswith("s") else "/staff/login", data={"username": username, "password": "pw"})
    return client


NEW = {"new_school": "國立測試科技大學", "new_department": "資訊管理系", "new_channel": "聯合登記分發", "new_result": "admitted",
       "enrolled": "new", "outcome_kind": "study"}


def test_student_reports_a_school_outside_the_system_and_where_they_go(setup):
    app, ids = setup
    client = login(app, "s1")
    assert client.post("/student/admission-results", data=NEW).status_code == 302
    with app.app_context():
        row = StudentAdmissionResult.query.one()
        assert (row.school, row.result, row.enrolled, row.source) == ("國立測試科技大學", "admitted", True, "student")
        assert StudentOutcome.query.one().label == "升學"
    page = client.get("/student/admission-results").get_data(as_text=True)
    assert "學生自己回報" in page and "國立測試科技大學" in page


def test_waitlist_needs_promotion_before_enrolling_and_rank_is_checked(setup):
    app, ids = setup
    client = login(app, "s1")
    wait = dict(NEW, new_result="waitlist", new_rank="3")
    assert client.post("/student/admission-results", data=wait).status_code == 400          # 備取還沒遞補，不能報到
    assert client.post("/student/admission-results", data=dict(wait, new_rank="abc", enrolled="")).status_code == 400
    assert client.post("/student/admission-results", data=dict(wait, new_promoted="1")).status_code == 302
    with app.app_context():
        row = StudentAdmissionResult.query.one()
        assert row.label == "備取第 3 名（已遞補）" and row.got_in and row.enrolled


def test_teacher_checks_own_class_and_then_student_cannot_change(setup):
    app, ids = setup
    login(app, "s1").post("/student/admission-results", data=NEW)
    teacher = login(app, "t1")
    assert teacher.get(f"/teacher/students/{ids['s2']}/admission-results").status_code == 403   # 不是自己班
    with app.app_context():
        key = f"r{StudentAdmissionResult.query.one().id}"
    fixed = {f"result_{key}": "rejected", "outcome_kind": "work", "outcome_note": "測試公司"}
    assert teacher.post(f"/teacher/students/{ids['s1']}/admission-results", data=fixed).status_code == 302
    with app.app_context():
        row = StudentAdmissionResult.query.one()
        assert (row.result, row.enrolled, row.source, row.updated_by) == ("rejected", False, "teacher", ids["t1"])
        assert AuditLog.query.filter_by(action="admission_result.save").count() == 2
    student = login(app, "s1")
    student.post("/student/admission-results", data={f"result_{key}": "admitted", "enrolled": key, "outcome_kind": "study"})
    with app.app_context():
        assert StudentAdmissionResult.query.one().result == "rejected"        # 已核對的學生改不動
        assert StudentOutcome.query.one().kind == "work"
    assert "導師已核對" in student.get("/student/admission-results").get_data(as_text=True)


def test_chief_can_edit_assistant_can_only_read_and_others_are_blocked(setup):
    app, ids = setup
    url = f"/staff/students/{ids['s2']}/admission-results"
    assert login(app, "chief").post(url, data=NEW).status_code == 302
    with app.app_context():
        assert StudentAdmissionResult.query.one().source == "staff"
    assist = login(app, "assist")
    assert assist.get(url).status_code == 200 and assist.post(url, data=NEW).status_code == 403
    assert login(app, "s1").get(url).status_code in (302, 403)
    assert login(app, "s1").get("/staff/admission-results").status_code in (302, 403)


def test_stats_count_people_schools_and_download(setup):
    app, ids = setup
    login(app, "s1").post("/student/admission-results", data=NEW)
    login(app, "s2").post("/student/admission-results", data=dict(NEW, new_school="測試私立科技大學", enrolled="", outcome_kind="work"))
    with app.app_context():
        years, default = admission_results.cohorts()
        assert years == [113]
        s = admission_results.stats(admission_results.cohort_students(113))
        assert (s["total"], s["reported"], s["got_in"], s["enrolled"], s["national"], s["checked"]) == (2, 2, 2, 1, 1, 0)
        assert s["channels"] == [("聯合登記分發", 1)] and dict(s["outcomes"]) == {"升學": 1, "就業": 1}
    chief = login(app, "chief")
    page = chief.get("/staff/admission-results").get_data(as_text=True)
    assert "全科升學統計" in page and "國立測試科技大學" in page
    sheet = chief.get("/staff/admission-results?format=csv")
    assert sheet.mimetype == "text/csv" and "113534901" in sheet.get_data(as_text=True)
    mine = login(app, "t1").get("/teacher/admission-results").get_data(as_text=True)
    assert "113534901" in mine and "113534902" not in mine                    # 導師只看得到自己班


def test_report_window_follows_the_official_schedule(setup):
    from datetime import datetime
    from types import SimpleNamespace
    app, ids = setup
    program = SimpleNamespace(program_code="12345", admission_year=115)      # 技優甄審：115 學年度 5/13 公告名單、6/2 報到截止
    with app.app_context():
        assert admission_results.window(program, datetime(2026, 5, 1))["state"] == "before"
        opened = admission_results.window(program, datetime(2026, 5, 20))
        assert opened["state"] == "open" and opened["opens"] == datetime(2026, 5, 13, 10) and opened["due"] == datetime(2026, 6, 2, 17)
        assert admission_results.window(program, datetime(2026, 7, 1))["state"] == "late"
        assert admission_results.window(None)["state"] == "open"              # 不在系統裡的學校沒有日期


def test_whole_graduating_class_counts_and_graduated_accounts_stay(setup):
    from datetime import date
    app, ids = setup
    with app.app_context():
        s1 = db.session.get(User, ids["s1"])
        s1.is_active = False                                   # 畢業後帳號停用
        db.session.commit()
        students = admission_results.cohort_students(113)
        assert {student.id for student in students} == {ids["s1"], ids["s2"]}
        profile = StudentProfile.query.filter_by(user_id=ids["s1"]).one()
        assert not admission_results._graduating(profile, date(2026, 12, 27))      # 113 入學，115 學年度是專三
        assert admission_results._graduating(profile, date(2028, 12, 27))          # 117 學年度是專五，沒排志願也要回報
        assert admission_results.stats(students)["total"] == 0


def test_no_offer_is_flagged_for_student_and_listed_for_staff(setup):
    app, ids = setup
    client = login(app, "s1")
    client.post("/student/admission-results", data=dict(NEW, new_result="rejected", enrolled="", outcome_kind=""))
    page = client.get("/student/admission-results").get_data(as_text=True)
    assert "data-no-offer" in page and "還有別的路" in page and 'list="result-schools"' in page
    with app.app_context():
        s = admission_results.stats(admission_results.cohort_students(113))
        assert [row["student"].id for row in s["no_offer"]] == [ids["s1"]]
    assert "要優先找來談" in login(app, "chief").get("/staff/admission-results").get_data(as_text=True)
    client.post("/student/admission-results", data=dict(NEW, new_result="waitlist", new_rank="2", enrolled=""))
    assert "data-no-offer" not in client.get("/student/admission-results").get_data(as_text=True)   # 還有備取在等，不算


def test_waitlist_rank_has_a_ceiling_and_same_rank_is_flagged(setup):
    app, ids = setup
    wait = dict(NEW, new_result="waitlist", new_rank="3", enrolled="", outcome_kind="")
    first, second = login(app, "s1"), login(app, "s2")
    assert first.post("/student/admission-results", data=dict(wait, new_rank="500")).status_code == 400     # 超過上限
    assert first.post("/student/admission-results", data=wait).status_code == 302
    assert second.post("/student/admission-results", data=wait).status_code == 302                            # 同系同名次：收下，但標出來
    with app.app_context():
        s = admission_results.stats(admission_results.cohort_students(113))
        assert [(item["rank"], len(item["students"])) for item in s["same_rank"]] == [(3, 2)]
    chief = login(app, "chief")
    assert "data-same-rank" in chief.get("/staff/admission-results").get_data(as_text=True)
    assert "data-clash" in chief.get(f"/staff/students/{ids['s1']}/admission-results").get_data(as_text=True)
    assert "data-clash" not in first.get("/student/admission-results").get_data(as_text=True)                 # 不讓學生看到別人的事
