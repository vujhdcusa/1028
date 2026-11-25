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


def test_evidence_and_unsupported_are_sent_to_paper(app):
    import json
    import re
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n專二參加校園黑客松，三人一組完成報名網站。\n我曾獲得全國冠軍。")
    html = _page(client, app)
    blob = re.search(r'<script type="application/json" id="f5-data">(.*?)</script>', html, re.S).group(1)
    data = json.loads(blob)
    first = data["paragraphs"]["0"]
    assert any("全國冠軍" in s for s in first["unsupported"])
    assert all({"id", "title", "text"} <= set(e) for e in first["evidence"])
    # 證據與疑點只在螢幕上，Word 匯出不變
    docx = client.get(f"/student/targets/{program(app)}/package.docx")
    assert docx.status_code == 200 and b"f5-marks" not in docx.data
