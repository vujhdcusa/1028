"""2026-12-17 使用者：管理員切換全站用哪一個學年度的簡章，也能自己加新的學年度。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AuditLog, StudentTarget, User
from app.services import admission_year, technical_bonus, technical_bonus_calc
from app.services.admission_service import import_seed_programs, program_notices, published_programs


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def _program(code, year, school="測試大學", department="資訊管理系", status="published", category="管理類四", **extra):
    program = AdmissionProgram(program_code=code, admission_year=year, school_name=school, department_name=department,
                               admission_category=category, status=status, data_origin="manual", **extra)
    db.session.add(program)
    db.session.flush()
    return program


def _user(name, role):
    user = User(username=name, display_name=name, role=role)
    user.set_password("test-only-Pass1")
    db.session.add(user)
    db.session.flush()
    return user


def test_without_setting_newest_year_is_used(app):
    with app.app_context():
        _program("208001", 115), _program("208001", 116)
        assert admission_year.active() is None
        assert [p.admission_year for p in published_programs()] == [116]
        assert technical_bonus.load()["source"]["school_year"] == 116


def test_switch_changes_programs_bonus_table_and_student_choice(app):
    with app.app_context():
        admin, student = _user("t-admin", "admin"), _user("t-student", "student")
        old, new = _program("208009", 115, department="資訊管理系（臺北）"), _program("208003", 116, department="資訊管理系（臺北校區）")
        only_new = _program("299099", 116, department="新設系")
        db.session.add_all([StudentTarget(student_id=student.id, rule_version_id=p.id) for p in (new, only_new)])
        done = admission_year.switch(115, admin)
        db.session.commit()
        assert done["moved"] == 1 and done["kept"] == 1
        assert old.id in {t.rule_version_id for t in StudentTarget.query.all()}
        assert {p.admission_year for p in published_programs()} == {115}
        assert technical_bonus.load()["source"]["school_year"] == 115 == technical_bonus_calc.school_year()
        assert AuditLog.query.filter_by(action="admission_year.switch").count() == 1

        admission_year.switch(116, admin)
        db.session.commit()
        assert {t.rule_version_id for t in StudentTarget.query.all()} == {new.id, only_new.id}
        assert old.admission_year == 115                        # 舊資料還在


def test_both_years_chosen_are_not_merged(app):
    with app.app_context():
        student = _user("t-student", "student")
        programs = [_program("208001", 115), _program("208001", 116)]
        db.session.add_all([StudentTarget(student_id=student.id, rule_version_id=p.id) for p in programs])
        assert admission_year.switch(115, _user("t-admin", "admin"))["moved"] == 0
        db.session.commit()
        assert StudentTarget.query.count() == 2


def test_same_department_on_two_campuses_stays_apart(app):
    with app.app_context():
        here, there = (_program(code, 115, "長庚科技大學", name) for code, name in (("210009", "護理系（林口）"), ("210010", "護理系（嘉義）")))
        newer = _program("210011", 116, "長庚科技大學", "護理系（嘉義分部）")
        assert admission_year.counterparts(115)[newer.id].id == there.id != here.id


def test_skill_channel_never_mixes_two_years(app):
    """技優甄審代碼每年重編：115 和 116 不能一起列出來。"""
    with app.app_context():
        _program("208001", 115), _program("299024", 115, department="只有舊年度的系"), _program("208001", 116)
        _program("NIGHT-X-1", 115, category="進修部單獨招生")
        admission_year.switch(116, _user("t-admin", "admin"))
        assert {(p.program_code, p.admission_year) for p in published_programs()} == {("208001", 116), ("NIGHT-X-1", 115)}


def test_bundled_115_brochure_is_complete(app):
    with app.app_context():
        import_seed_programs(admission_year.bundled_file(115))
        programs = AdmissionProgram.query.all()
        assert len(programs) == 83 and {p.admission_year for p in programs} == {115}
        assert {sum(i.weight_percent for i in p.items) for p in programs} == {100}
        assert all("/115/" in p.source_url for p in programs)
        admission_year.switch(115, _user("t-admin", "admin"))
        assert not any(program_notices(p) for p in programs)


def test_ntub_forms_follow_the_year(app):
    from app.services.admission_required_forms import required_forms
    with app.app_context():
        for year, page in ((115, "第 70 頁（PDF 檔第 78 頁）"), (116, "第 69 頁（PDF 檔第 77 頁）")):
            forms = required_forms(_program("208003", year, "國立臺北商業大學"))
            assert [item["page_label"] for item in forms["items"]] == [page, page]
            assert f"/{year}/" in forms["prospectus"]


@pytest.mark.parametrize("text", ["", "2027", "11", "1一七", "999"])
def test_bad_year_is_refused(text):
    with pytest.raises(admission_year.YearProblem):
        admission_year.parse(text)


def test_admin_page_adds_and_switches(app):
    with app.app_context():
        admin_id = _user("t-admin", "admin").id
        student_id = _user("t-student", "student").id
        _program("208001", 115), _program("208001", 116)
        db.session.commit()
    student_client, client = app.test_client(), app.test_client()
    with student_client.session_transaction() as session:
        session["user_id"] = student_id
    assert student_client.post("/admin/year-data/school-year/switch", data={"year": "115"}).status_code in (302, 403)
    with app.app_context():
        assert admission_year.active() is None
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    page = client.post("/admin/year-data/school-year/add", data={"year": "117"}, follow_redirects=True).get_data(as_text=True)
    assert 'data-school-year-row="117"' in page and "全站改用 117" in page
    page = client.post("/admin/year-data/school-year/switch", data={"year": "115"}, follow_redirects=True).get_data(as_text=True)
    assert 'data-school-year="115"' in page and "全站已改用 115 學年度的簡章" in page
    page = client.post("/admin/year-data/school-year/switch", data={"year": "abc"}, follow_redirects=True).get_data(as_text=True)
    assert "例如 117" in page
    with app.app_context():
        assert admission_year.active() == 115


def test_forms_show_pictures_and_links_open_the_right_page(app, client):
    from app.services.admission_links import admission_links
    with app.app_context():
        student = _user("t-student", "student")
        import_seed_programs(admission_year.bundled_file(115))
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
        admission_year.switch(115, None)
        db.session.commit()
        program_id, student_id = program.id, student.id
        links = {link["label"]: link["url"] for link in admission_links(program)}
        assert links["簡章第 78 頁（PDF）"].endswith("115enter_general.pdf#page=78")
        assert links["國立臺北商業大學：二技技優"] == "https://admis.ntub.edu.tw/p/403-1028-138.php"
    with client.session_transaction() as session:
        session["user_id"] = student_id
    page = client.get(f"/student/targets/{program_id}").get_data(as_text=True)
    assert "img/school_forms/ntub_a_1.webp" in page and "img/school_forms/ntub_b_1.webp" in page
    assert "img/prospectus/208003_115.webp" in page
    assert client.get("/static/img/school_forms/ntub_a_1.webp").status_code == 200


def test_added_year_can_be_updated_before_switching(app, client):
    """使用者：「每次更新只能更新到那個年度，沒辦法更新到下一個年度」。"""
    from app.services import agent_dispatch
    with app.app_context():
        admin = _user("t-admin", "admin")
        admin_id = admin.id
        admission_year.switch(115, admin)
        far = admission_year.entry_year() + 3
        admission_year.add(far, admin)
        db.session.commit()
        assert far in agent_dispatch.school_years(admission_year.entry_year())
        assert admission_year.entry_year() in agent_dispatch.school_years(admission_year.entry_year())
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    page = client.get(f"/admin/agent?channel_year={far}").get_data(as_text=True)
    assert f'<option value="{far}" selected>' in page
    assert f"channel_year={far}" in client.get("/admin/year-data").get_data(as_text=True)


def test_one_click_updates_every_channel_of_that_year(app, client, monkeypatch):
    """使用者：「管理員還要逐一按更新嗎，沒辦法一鍵更新嗎」。"""
    from app.services import agent_dispatch, ai_gateway
    with app.app_context():
        admin = _user("t-admin", "admin")
        admin_id = admin.id
        admission_year.add(117, admin)
        # 之前存過「只查 115、只查某校」的條件，一鍵更新不能被它蓋掉
        agent_dispatch.save_condition("day-two-year-agent", {"year": 115, "schools": ["測試大學"]}, admin)
        db.session.commit()
    calls = []
    for key in agent_dispatch.YEAR_KEYS:
        monkeypatch.setitem(agent_dispatch.RUNNERS, key, lambda key, admin, year, value: calls.append((key, year, value)) or "查完")
    monkeypatch.setattr(agent_dispatch.threading, "Thread", lambda target, **_: type("Now", (), {"start": staticmethod(target)}))
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    monkeypatch.setattr(ai_gateway, "ready", lambda *_: False)
    assert "AI 沒有開啟" in client.post("/admin/year-data/school-year/update", data={"year": "117"},
                                        follow_redirects=True).get_data(as_text=True)
    monkeypatch.setattr(ai_gateway, "ready", lambda *_: True)
    client.post("/admin/year-data/school-year/update", data={"year": "140"})      # 沒加進清單的不查
    assert calls == []
    response = client.post("/admin/year-data/school-year/update", data={"year": "117"})
    assert response.location.endswith("#org-progress")
    assert calls == [(key, 117, {}) for key in agent_dispatch.YEAR_KEYS] and len(calls) == 6


def test_every_button_that_asks_really_asks():
    """寫了確認文字就要真的跳確認視窗：data-ask 要配 confirm(...)，或直接用 data-confirm。"""
    import re
    from pathlib import Path
    for path in (Path(__file__).resolve().parents[1] / "app" / "templates").rglob("*.html"):
        for tag in re.findall(r"<(?:form|button)\b(?:[^>{]|\{\{.*?\}\}|\{%.*?%\}|\{)*>", path.read_text(encoding="utf-8")):
            if 'data-ask="' in tag:
                assert "this.dataset.ask" in tag or "data-confirm=" in tag, f"{path.name}：{tag[:120]}"
