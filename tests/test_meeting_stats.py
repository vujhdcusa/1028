"""科主任與科助的達成率與預警：按班、年級、入學學年度看達成率；畫面與 Excel 同一套口徑（2026-11-24）。
全部是假資料，僅為測試資料；缺曠只用學期合計。"""
from datetime import date
from io import BytesIO

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AttendanceSummary, CredentialRecord, PackageReview, StudentProfile,
                        StudentTarget, User)
from app.services import graduation_check_service, meeting_stats, staff_roles
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())

# 學號 -> (班級, 年級, 整體畢業判斷, 證照數, 目標, 送審狀態, 缺曠(至今缺課, 1/3 時數))
SPEC = {
    "A": ("甲班", 5, "met", 2, "T1", "confirmed", (2, 40)),
    "B": ("甲班", 5, "gap", 0, "T1", "needs_revision", None),
    "C": ("甲班", 3, "waiting", 1, "T2", None, None),
    "D": ("甲班", 3, "met", 0, None, None, (30, 40)),
    "E": ("乙班", 1, "progress", 0, None, None, None),
    "F": ("乙班", 1, "gap", 0, None, None, None),
}


@pytest.fixture
def setup(monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, title in (("chief", "主任"), ("assist", "科助"), ("clerk", "其他行政人員")):
            user = User(username=name, display_name=name, role="staff", job_title=title)
            user.set_password("pw")
            db.session.add(user)
        programs = {}
        for code, dept in (("T1", "資訊管理系"), ("T2", "企業管理系")):
            program = AdmissionProgram(program_code=code, admission_year=YEAR, school_name="測試大學", department_name=dept,
                                       status="published")
            db.session.add(program)
            programs[code] = program
        db.session.flush()
        for no, (cls, grade, _, certs, target, review, absence) in SPEC.items():
            user = User(username=no, display_name=f"學生{no}", role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=cls, admission_year=YEAR - grade + 1))
            for i in range(certs):
                db.session.add(CredentialRecord(student_id=user.id, credential_name=f"證照{i}", level="丙級",
                                                confirmation_status="confirmed"))
            db.session.add(CredentialRecord(student_id=user.id, credential_name="未確認", level="丙級",
                                            confirmation_status="pending"))
            if target:
                db.session.add(StudentTarget(student_id=user.id, rule_version_id=programs[target].id))
                if review:
                    db.session.add(PackageReview(student_id=user.id, rule_version_id=programs[target].id, status=review))
            if absence:
                db.session.add(AttendanceSummary(student_id=user.id, school_year=YEAR, semester=1,
                                                 totals={"至今缺課總時數": absence[0],
                                                         "應上課 1/3 總時數": absence[1]}))
        db.session.commit()

    def fake_assess(student, today=None, curriculum=None):
        overall = SPEC[student.student_profile.student_no][2]
        result = {"met": "met", "gap": "gap", "waiting": "insufficient_data", "progress": "progress"}[overall]
        return {"stage": {}, "items": {"certificates": {"result": result}}}

    monkeypatch.setattr(graduation_check_service, "assess", fake_assess)
    return app


def _assistant_student_view_off(app_):
    """主任把科助的「查看全年級學生」關掉（2026-11-26 起預設開）。"""
    from app.models import SystemSetting
    with app_.app_context():
        db.session.add(SystemSetting(key="assistant_perm.student_view", value="0"))
        db.session.commit()


def viewer(app, name):
    return User.query.filter_by(username=name).first()


def by_label(result, label):
    return next(row for row in result["rows"] if row["label"] == label)


def test_class_rates_use_one_calibre(setup):
    with setup.app_context():
        result = meeting_stats.build(viewer(setup, "chief"), group_by="class")
        a = by_label(result, "甲班")
        assert (a["students"], a["grad_met"], a["grad_rate"]) == (4, 2, 50.0)
        assert (a["cert_have"], a["cert_rate"]) == (2, 50.0)          # 只算已確認的證照
        assert (a["review_base"], a["review_done"], a["review_rate"]) == (3, 1, 33.3)
        assert a["alerts"] == 2                                         # B（缺口、被退回）、D（缺曠合計偏高）
        b = by_label(result, "乙班")
        assert (b["students"], b["grad_met"], b["review_base"], b["review_rate"], b["alerts"]) == (2, 0, 0, None, 1)
        total = result["total"]
        assert (total["students"], total["grad_met"], total["alerts"]) == (6, 2, 3)


def test_group_by_grade_and_cohort_and_filters(setup):
    with setup.app_context():
        chief = viewer(setup, "chief")
        by_grade = meeting_stats.build(chief, group_by="grade")
        assert [(r["label"], r["students"]) for r in by_grade["rows"]] == [("專一", 2), ("專三", 2), ("專五", 2)]
        cohort = meeting_stats.build(chief, group_by="cohort")
        assert f"{YEAR - 4} 學年度入學" in [r["label"] for r in cohort["rows"]]
        only = meeting_stats.build(chief, group_by="class", grade=5)
        assert [r["label"] for r in only["rows"]] == ["甲班"] and only["total"]["students"] == 2
        only = meeting_stats.build(chief, group_by="grade", class_name="乙班")
        assert only["total"]["students"] == 2


def test_target_distribution(setup):
    with setup.app_context():
        dist = meeting_stats.build(viewer(setup, "chief"))["targets"]
        assert [(d["name"], d["students"]) for d in dist] == [("測試大學 資訊管理系", 2), ("測試大學 企業管理系", 1)]


def test_assistant_numbers_exclude_absence(setup):
    with setup.app_context():
        assert meeting_stats.build(viewer(setup, "assist"))["include_absence"] is True   # 預設開（2026-11-26）
    _assistant_student_view_off(setup)
    with setup.app_context():
        result = meeting_stats.build(viewer(setup, "assist"))
        assert result["include_absence"] is False
        assert result["total"]["alerts"] == 2                           # 只剩 B、F，D 因為只有缺曠而不計
        assert meeting_stats.build(viewer(setup, "chief"))["include_absence"] is True


def test_members_drilldown_matches_counts_and_is_chief_only(setup):
    with setup.app_context():
        chief = viewer(setup, "chief")
        names = meeting_stats.members(chief, "alert", group_by="class", group="甲班")
        assert sorted(m["student_no"] for m in names) == ["B", "D"]
        assert {m["student_no"]: m["reasons"] for m in names}["D"] == ["缺曠合計偏高"]
        assert sorted(m["student_no"] for m in meeting_stats.members(chief, "review_done", group_by="class", group="甲班")) == ["A"]
        assert sorted(m["student_no"] for m in meeting_stats.members(chief, "review_open", group_by="class", group="甲班")) == ["B", "C"]
        assert sorted(m["student_no"] for m in meeting_stats.members(chief, "students", group_by="grade", group="專一")) == ["E", "F"]
        assert len(meeting_stats.members(viewer(setup, "assist"), "alert", group_by="class", group="甲班")) == 2
    _assistant_student_view_off(setup)
    with setup.app_context():
        with pytest.raises(PermissionError):
            meeting_stats.members(viewer(setup, "assist"), "alert", group_by="class", group="甲班")


def test_excel_same_numbers_as_screen(setup):
    with setup.app_context():
        chief = viewer(setup, "chief")
        screen = meeting_stats.build(chief, group_by="class")
        book = openpyxl.load_workbook(BytesIO(meeting_stats.export_xlsx(chief, group_by="class").getvalue()))
        assert book.sheetnames == ["彙總", "二技目標分布", "名單", "口徑說明"]
        rows = list(book["彙總"].iter_rows(values_only=True))
        header = rows[0]
        a = next(r for r in rows if r[0] == "甲班")
        assert a[header.index("畢業門檻達成率(%)")] == by_label(screen, "甲班")["grad_rate"]
        assert a[header.index("預警人數")] == by_label(screen, "甲班")["alerts"]
        assert rows[-1][0] == "合計" and rows[-1][header.index("預警人數")] == screen["total"]["alerts"]
        roster = list(book["名單"].iter_rows(values_only=True))
        assert len(roster) == 1 + 6
        text = "".join(str(c) for row in roster for c in row if c is not None)
        assert "缺曠合計偏高" in text and "30" not in text.replace("學生", "")  # 只有原因，沒有缺曠數字


def test_excel_for_assistant_has_no_roster(setup):
    _assistant_student_view_off(setup)
    with setup.app_context():
        book = openpyxl.load_workbook(BytesIO(meeting_stats.export_xlsx(viewer(setup, "assist")).getvalue()))
        assert book.sheetnames == ["彙總", "二技目標分布", "口徑說明"]
        sheet = " ".join(str(c) for row in book["口徑說明"].iter_rows(values_only=True) for c in row if c)
        assert "不含缺曠" in sheet


# ---- 路由權限 ----

def login(app, name):
    client = app.test_client()
    assert client.post("/staff/login", data={"username": name, "password": "pw"}).status_code == 302
    return client


def test_routes_permissions(setup):
    chief, assist, clerk = login(setup, "chief"), login(setup, "assist"), login(setup, "clerk")
    assert chief.get("/staff/meeting").status_code == 200
    assert assist.get("/staff/meeting").status_code == 200
    assert clerk.get("/staff/meeting").status_code == 403
    assert chief.get("/staff/meeting/list?metric=alert&group_by=class&group=甲班").status_code == 200
    assert assist.get("/staff/meeting/list?metric=alert&group_by=class&group=甲班").status_code == 200
    _assistant_student_view_off(setup)
    assert assist.get("/staff/meeting/list?metric=alert&group_by=class&group=甲班").status_code == 403
    assert chief.get("/staff/meeting/export.xlsx").status_code == 200
    assert assist.get("/staff/meeting/export.xlsx").status_code == 200
    assert clerk.get("/staff/meeting/export.xlsx").status_code == 403


def test_page_shows_numbers_links_and_hides_names_from_assistant(setup):
    page = login(setup, "chief").get("/staff/meeting?group_by=class").get_data(as_text=True)
    assert "甲班" in page and "50.0%" in page and "測試大學 資訊管理系" in page
    assert "/staff/meeting/list?" in page and "學生B" not in page       # 數字可點，名單在下一頁
    assert "/staff/meeting/list?" in login(setup, "assist").get("/staff/meeting?group_by=class").get_data(as_text=True)
    _assistant_student_view_off(setup)
    assistant = login(setup, "assist").get("/staff/meeting?group_by=class").get_data(as_text=True)
    assert "/staff/meeting/list?" not in assistant and "不含缺曠" in assistant
    names = login(setup, "chief").get("/staff/meeting/list?metric=alert&group_by=class&group=甲班").get_data(as_text=True)
    assert "學生B" in names and "學生D" in names and "學生A" not in names and "缺曠合計偏高" in names


def test_export_writes_audit_log(setup):
    from app.models import AuditLog
    login(setup, "chief").get("/staff/meeting/export.xlsx")
    with setup.app_context():
        assert AuditLog.query.filter_by(action="staff.meeting_export").count() == 1


def test_sidebar_has_meeting_link_for_chief_and_assistant_only(setup):
    for name, expect in (("chief", True), ("assist", True), ("clerk", False)):
        page = login(setup, name).get("/staff/dashboard").get_data(as_text=True)
        assert ("/staff/meeting" in page) is expect, name


def test_phone_filter_collapses_until_conditions_applied(setup):
    """12-01 走查：手機的篩選區收成「篩選▾」；沒有條件時表單帶 data-collapsed，有條件時展開並顯示件數。"""
    import re
    plain = login(setup, "chief").get("/staff/meeting").get_data(as_text=True)
    assert "data-meeting-filter-toggle" in plain and 'aria-expanded="false"' in plain
    assert re.search(r'id="meeting-filter"[^>]*data-collapsed', plain)
    filtered = login(setup, "chief").get("/staff/meeting?group_by=class&grade=5").get_data(as_text=True)
    assert not re.search(r'id="meeting-filter"[^>]*data-collapsed', filtered)
    assert 'aria-expanded="true"' in filtered and "篩選（1）" in filtered and "按班級・專五" in filtered
