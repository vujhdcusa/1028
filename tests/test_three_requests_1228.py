"""12-28 使用者三件：名單學生的課程照修業科目表、「特效」由管理員開關、拿掉「程式位置」。僅為測試資料。"""
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import feature_switches, roster_courses

ROOT = Path(__file__).resolve().parents[1]


def test_plan_matches_official_terms_and_credits():
    plan = roster_courses.full_plan(111, "111534922")
    of = lambda name: [(term, credit) for term, course, credit, _elective in plan if course == name]
    assert of("實務專題") == [(8, 1), (9, 1)]                          # 專五上下各 1 學分
    assert of("國文") == [(0, 2), (1, 2), (2, 2), (3, 2)]              # 專一到專二每學期 2 學分
    assert of("程式設計") == [(0, 3), (1, 3)]
    assert of("康寧勞作教育") and all(credit == 0 for _term, credit in of("康寧勞作教育"))


@pytest.mark.parametrize("year", [110, 111, 112, 113, 114, 115])
def test_full_plan_reaches_the_graduation_credits(year):
    for number in range(20):
        plan = roster_courses.full_plan(year, f"{year}5340{number:02d}")
        assert sum(credit for _t, _n, credit, elective in plan if not elective) == 181
        assert sum(credit for _t, _n, credit, elective in plan if elective) == 39
        assert len({(term, name) for term, name, _c, _e in plan}) == len(plan)
        per_term = [sum(credit for t, _n, credit, elective in plan if elective and t == term) for term in range(10)]
        assert per_term == [0, 0, 0, 3, 3, 3, 9, 9, 6, 6]
        total = [sum(credit for t, _n, credit, _e in plan if t == term) for term in range(10)]
        assert all(20 <= credits <= 32 for credits in total[:6]) and all(9 <= credits <= 28 for credits in total[6:]), total


@pytest.mark.parametrize("year,work,service", [(110, 6, 2), (111, 5, 2), (112, 3, 1), (113, 1, 0)])
def test_zero_credit_courses_follow_the_terms_printed_in_the_pdf(year, work, service):
    names = [name for _t, name, credit, _e in roster_courses.full_plan(year, "x") if credit == 0]
    assert names.count("康寧勞作教育") == work and names.count("服務學習與實踐") == service


def test_rows_only_cover_finished_terms_and_are_repeatable():
    rows = roster_courses.course_rows(1, "113534001", 113, 4)
    assert rows and {row["school_year"] for row in rows} == {1, 2}
    assert rows == roster_courses.course_rows(1, "113534001", 113, 4)
    assert roster_courses.course_rows(1, "115534001", 115, 0) == []
    done = roster_courses.course_rows(1, "111534001", 111, 10, complete=True)
    assert min(row["score"] for row in done) >= 60


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role in [("t-admin", "admin"), ("t-teacher", "teacher"), ("t-staff", "staff"), ("t-student", "student")]:
            user = User(username=name, display_name=f"測試{name}", role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def home(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw-Test-1234"})
    return client, client.get(f"/{username[2:]}/dashboard", follow_redirects=True).get_data(as_text=True)


def test_effects_menu_is_hidden_until_admin_opens_it(app):
    client, html = home(app, "t-admin")
    assert "data-effects-menu" not in html.split("<head>")[0]
    page = client.get("/admin/feature-switches").get_data(as_text=True)
    assert 'id="switch-effects_menu"' in page and "帳號選單的「特效」設定" in page
    client.post("/admin/feature-switches", data={"feature": "effects_menu", "enabled": "1"})
    with app.app_context():
        assert feature_switches.is_enabled("effects_menu") is True
    for name in ("t-admin", "t-teacher", "t-staff", "t-student"):
        assert 'data-effects-menu="on"' in home(app, name)[1].split("<head>")[0], name
    client.post("/admin/feature-switches", data={"feature": "effects_menu", "enabled": "0"})
    assert "data-effects-menu" not in home(app, "t-student")[1].split("<head>")[0]


def test_only_admin_can_change_the_effects_switch(app):
    client, _html = home(app, "t-teacher")
    client.post("/admin/feature-switches", data={"feature": "effects_menu", "enabled": "1"})
    with app.app_context():
        assert feature_switches.is_enabled("effects_menu") is False


def test_scripts_ignore_personal_choice_while_closed():
    guard = (ROOT / "app/static/js/perf-guard.js").read_text(encoding="utf-8")
    assert "menuOpen() ? get(KEY) : null" in guard and "if (menuOpen()) { box.appendChild(undo); }" in guard
    assert 'hasAttribute("data-effects-menu") ? "" : "<h4>特效</h4>"' in (ROOT / "app/static/js/student-v2.js").read_text(encoding="utf-8")


def test_code_location_button_is_gone_for_everyone(app):
    for name in ("t-admin", "t-teacher", "t-staff", "t-student"):
        html = home(app, name)[1]
        assert "code-loc" not in html and "程式位置" not in html, name


def test_admin_school_cards_show_the_prospectus_screenshot(app):
    from app.models import AdmissionProgram
    with app.app_context():
        admin = User(username="shot_admin", role="admin", display_name="管理員（僅為測試資料）", password_hash="x")
        db.session.add(admin)
        for code, school in (("208003", "國立臺北商業大學"), ("999999", "沒有截圖的學校")):
            db.session.add(AdmissionProgram(program_code=code, school_name=school, department_name="資訊管理系",
                                            admission_year=115, status="published"))
        db.session.commit()
        admin_id = admin.id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    html = client.get("/admin/programs").get_data(as_text=True)
    assert html.count("data-prospectus-shot data-no-tip") == 1 and "img/prospectus/208003_115.webp" in html and "第70頁" in html
    assert html.count("data-no-prospectus-shot>") == 1


def test_a_failed_course_is_never_one_that_repeats_in_another_term():
    seen = 0
    for number in range(910, 982):
        rows = roster_courses.course_rows(1, f"111534{number}", 111, 8)
        names = [row["normalized_course_name"] for row in rows]
        for row in rows:
            if row["score"] < 60:
                seen += 1
                assert names.count(row["normalized_course_name"]) == 1 and row["credits"]
    assert seen


def test_senior_demo_year_four_matches_the_official_table():
    from scripts.run_demo import SENIOR_YEAR_FOUR
    required, elective = roster_courses.official_courses(111)
    official = {(term, name): credit for name, terms in required + elective for term, credit in enumerate(terms) if credit is not None}
    for semester, name, credits, _score in SENIOR_YEAR_FOUR:
        assert official[(6 if semester == "上" else 7, "".join(name.split()))] == credits
    assert {name for name, terms in required if terms[6]} <= {row[1] for row in SENIOR_YEAR_FOUR}


def test_junior_demo_courses_and_fake_transcript_match_the_official_table(tmp_path):
    import json
    import subprocess
    import sys
    from scripts.run_demo import JUNIOR_COURSES
    required, elective = roster_courses.official_courses(113)
    official = {(term, name): credit for name, terms in required + elective for term, credit in enumerate(terms) if credit is not None}
    term_of = lambda year, semester: (year - 1) * 2 + (semester == "下")
    for rows in JUNIOR_COURSES.values():
        for year, semester, name, credits, _score in rows:
            assert term_of(year, semester) < 4 and official[(term_of(year, semester), name)] == credits
    image = tmp_path / "transcript.png"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_fake_transcript.py"), str(image)], check=True)
    printed = json.loads(Path(f"{image}.json").read_text(encoding="utf-8"))
    for row in printed:
        assert official[(term_of(row["grade"], row["semester"]), row["name"])] == row["credits"]
    scores = {(row["grade"], row["semester"], row["name"]): row["score"] for row in printed}
    assert all(scores[(year, semester, name)] == score for year, semester, name, _credits, score in JUNIOR_COURSES["113534901"])
