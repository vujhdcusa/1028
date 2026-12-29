"""年度資料檢查頁（2026-12-17 使用者）：哪些資料過期、哪些今年還沒核對。只用假帳號，僅為測試資料。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AuditLog, SystemSetting, User
from app.services import year_data
from app.services.admin_todos import admin_todos

NOW = date(2026, 12, 17)


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("stf", "staff"), ("stu", "student")):
            user = User(username=username, display_name=username, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
        yield app


def login(app, username):
    client = app.test_client()
    with client.session_transaction() as state:
        state["user_id"] = User.query.filter_by(username=username).one().id
    return client


def states(today=NOW):
    return {item["key"]: item["state"] for item in year_data.items(today)}


def test_116_data_is_current_now_and_expires_next_december(app):
    for key in ("technical-bonus", "bonus-relevance", "tcte-brochure", "tcte-dates", "skill-schedule"):
        assert states()[key] == "ok"
        assert states(date(2027, 7, 31))[key] == "ok"
        assert states(date(2027, 9, 1))[key] == "soon"      # 新學年開始，117 簡章還沒出
        assert states(date(2027, 12, 1))[key] == "expired"  # 前兩年簡章都在 11 月下旬公布


def test_curriculum_lists_entry_years_without_credit_rule(app):
    item = next(i for i in year_data.items(NOW) if i["key"] == "curriculum")
    assert item["state"] == "expired" and "115" in item["have"]


def test_published_programs_use_latest_year_per_channel(app):
    assert states()["programs-skill"] == "expired"          # 一筆都沒有
    db.session.add_all([
        AdmissionProgram(program_code="208001", admission_year=116, school_name="甲校", department_name="資管系", status="published"),
        AdmissionProgram(program_code="DAY-1", admission_year=115, school_name="乙校", department_name="資管系", status="published"),
        AdmissionProgram(program_code="DAY-2", admission_year=116, school_name="乙校", department_name="資管系", status="candidate")])
    db.session.commit()
    items = {i["key"]: i for i in year_data.items(NOW)}
    assert items["programs-skill"]["state"] == "ok"
    assert items["programs-other"]["state"] == "soon" and "115" in items["programs-other"]["have"]


def test_every_knowledge_document_is_listed(app):
    keys = set(states())
    for path in year_data.KNOWLEDGE_DIR.glob("*.md"):
        if path.stem == "technical-bonus-115":       # 每年一份，只列小助手現在讀的那一份
            continue
        assert f"doc:{path.stem}" in keys
    assert states()["doc:project-submission-114"] == "expired"


def test_confirm_counts_for_this_school_year_only_and_can_be_undone(app):
    client = login(app, "adm")
    assert states()["certificate-minimum"] == "check"
    assert client.post("/admin/year-data/certificate-minimum/confirm").status_code == 302
    year = year_data.academic_year_of(date.today())
    assert SystemSetting.query.filter_by(key="year_data:certificate-minimum").one().value == str(year)
    assert states(date(year + 1911, 12, 1))["certificate-minimum"] == "ok"
    assert states(date(year + 1912, 8, 1))["certificate-minimum"] == "check"
    assert AuditLog.query.filter_by(action="year_data.confirm").count() == 1
    client.post("/admin/year-data/certificate-minimum/undo")
    assert states(date(year + 1911, 12, 1))["certificate-minimum"] == "check"


def test_expired_data_cannot_be_ticked_away(app):
    client = login(app, "adm")
    assert client.post("/admin/year-data/technical-bonus/confirm").status_code == 400
    assert client.post("/admin/year-data/no-such/confirm").status_code == 404


def test_only_admin_can_open_and_page_shows_groups(app):
    page = login(app, "adm").get("/admin/year-data")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    for text in ("年度資料檢查", "要處理", "今年還沒核對", "目前可以用", "證照畢業門檻"):
        assert text in html
    for username in ("stf", "stu"):
        assert login(app, username).get("/admin/year-data").status_code in (302, 403)
        assert login(app, username).post("/admin/year-data/certificate-minimum/confirm").status_code in (302, 403)


def test_dashboard_reminds_admin(app):
    with app.test_request_context():
        todo = next(t for t in admin_todos() if t["key"] == "year-data")
        assert todo["count"] == sum(i["state"] == "expired" for i in year_data.items())
        assert todo["href"].startswith("/admin/year-data")
