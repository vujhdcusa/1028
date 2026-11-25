"""融合 5 第 3～10 項：自傳 A4 寫作室的寫作功能。（僅為測試資料）"""
from app.extensions import db
from app.models import AdmissionProgram, User
from app.services import autobiography_service
from tests.test_autobiography import app, choose_target, login, program  # noqa: F401


def _start(client, app, mode="sample", **extra):
    return client.post("/student/autobiography/start", data={"program_id": program(app), "mode": mode, **extra})


def _page(client, app):
    return client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)


def test_blank_jump_button_counts_blanks(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        draft = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        from app.services import autobiography_style
        n = autobiography_style.count_blanks(draft.content_json)
    assert n > 0
    assert "data-f5-blank" in html and f"<b data-f5-blank-n>{n}</b>" in html
