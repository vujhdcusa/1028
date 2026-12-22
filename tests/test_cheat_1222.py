"""2026-12-22 賴皮玩法測試留下的永久測試：學生照規則但惡意地玩，系統要擋得住。（僅為測試資料）"""
from app.extensions import db
from app.models import Portfolio
from tests.test_student_portfolio import login, portfolio_app

RECORD = {"title": "賴皮測試", "category": "service", "description": "僅為測試資料"}


def _new_record(client, app, **extra):
    client.post("/student/portfolio", data={**RECORD, **extra})
    with app.app_context():
        return Portfolio.query.order_by(Portfolio.id.desc()).first().id


def test_same_record_sent_30_times_is_saved_once(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    for _ in range(30):
        client.post("/student/portfolio", data=RECORD)
    with app.app_context():
        assert Portfolio.query.count() == 1


def test_description_over_limit_is_rejected(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    response = client.post("/student/portfolio", data={**RECORD, "description": "灌" * 5001})
    assert "內容最多 5000 字" in response.get_data(as_text=True)
    with app.app_context():
        assert Portfolio.query.count() == 0
    assert client.post("/student/portfolio", data={**RECORD, "description": "滿" * 5000}).status_code == 302
    with app.app_context():
        assert Portfolio.query.count() == 1


def test_description_over_limit_is_rejected_on_edit(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _new_record(client, app)
    client.post(f"/student/portfolio/{record_id}/edit", data={**RECORD, "description": "灌" * 5001})
    with app.app_context():
        assert db.session.get(Portfolio, record_id).description == "僅為測試資料"


def test_submit_50_times_makes_one_version(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _new_record(client, app)
    for _ in range(50):
        assert client.post(f"/student/portfolio/{record_id}/submit").status_code == 302
    with app.app_context():
        assert len(db.session.get(Portfolio, record_id).submissions) == 1


def test_submitted_record_cannot_be_deleted(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _new_record(client, app)
    client.post(f"/student/portfolio/{record_id}/submit")
    client.post(f"/student/portfolio/{record_id}/delete")
    with app.app_context():
        assert db.session.get(Portfolio, record_id).deleted_at is None


def test_self_made_record_cannot_get_certificate(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _new_record(client, app)
    assert client.post(f"/student/portfolio/{record_id}/certificate", data={"kind": "service"}).status_code == 400
