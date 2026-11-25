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


def test_at_insert_gets_confirmed_facts_with_short_names(app):
    import json
    import re
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    data = json.loads(re.search(r'id="f5-data">(.*?)</script>', html, re.S).group(1))
    facts = data["facts"]
    assert facts and all({"id", "kind", "short", "text"} <= set(f) for f in facts)
    hackathon = next(f for f in facts if "校園黑客松" in f["text"])
    assert hackathon["short"] == "校園黑客松" and hackathon["id"].startswith("F")


def test_saving_links_inserted_fact_as_evidence(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：我在專題負責資料表設計。")
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        draft = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        fact = next(f for f in draft.content_json["facts"] if "校園黑客松" in f["text"])
        draft_id, texts = draft.id, [p["text"] for p in draft.content_json["paragraphs"]]
    texts[0] += "我也參加了校園黑客松。"
    data = {f"paragraph_{i}": t for i, t in enumerate(texts)}
    data["paragraph_count"] = str(len(texts))
    client.post(f"/student/autobiography/{draft_id}/save", data=data)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        latest = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        assert "校園黑客松" in latest.content_json["paragraphs"][0]["text"]
        assert fact["id"] in latest.content_json["paragraphs"][0]["sources"]


def test_find_box_is_on_the_page(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    assert "data-f5-find-open" in html and 'role="search"' in html and "data-f5-find-rail" in html


def test_word_budget_per_paragraph_and_total(app):
    import json
    import re
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    data = json.loads(re.search(r'id="f5-data">(.*?)</script>', html, re.S).group(1))
    assert data["total_budget"] == 2200 and data["chars_per_page"] == 700
    budgets = [p["budget"] for p in data["paragraphs"].values()]
    assert budgets and all(isinstance(b, int) and 100 <= b <= 500 for b in budgets)
    assert "data-f5-total" in html


def _f5(html):
    import json
    import re
    return json.loads(re.search(r'id="f5-data">(.*?)</script>', html, re.S).group(1))


def test_teacher_suggestion_and_seen_version_diff_on_paper(app):
    from app.models import ClassAdvisor
    from app.services import autobiography_suggestion_service as sug
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：我很努力準備證照。")
    client.post(f"/student/targets/{program(app)}/review", data={"next": "bio"})
    with app.test_request_context():
        student = User.query.filter_by(username="stu").one()
        teacher = User(username="tea", display_name="陳", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=student.student_profile.class_name, school_year=115))
        db.session.commit()
        draft = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        text = draft.content_json["paragraphs"][0]["text"]
        start = text.index("很努力")
        sug.add(teacher, student, draft, 0, start, start + 3, "每週練三次術科題")
        draft_id, texts = draft.id, [p["text"] for p in draft.content_json["paragraphs"]]

    data = _f5(_page(client, app))
    item = data["paragraphs"]["0"]["suggestions"][0]
    assert item["original"] == "很努力" and item["replacement"] == "每週練三次術科題" and item["author"] == "陳"
    assert item["accept"].endswith("/accept") and data["seen"] is None   # 還沒改，導師看的就是這版

    texts[0] += "我也開始整理筆記。"
    form = {f"paragraph_{i}": t for i, t in enumerate(texts)}
    form["paragraph_count"] = str(len(texts))
    client.post(f"/student/autobiography/{draft_id}/save", data=form)
    data = _f5(_page(client, app))
    assert data["seen"]["version"] == 1
    assert "<ins>" in data["seen"]["paragraphs"][0]["html"] and data["seen"]["paragraphs"][0]["changed"]


def test_history_panel_lists_versions_and_restore_saves_new_version(app):
    from app.models import AuditLog, LearningProfileOutput
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：第一版的內容。")
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：第二版改寫的內容。")
    html = _page(client, app)
    assert 'data-f5-open="history"' in html and html.count('<li class="f5-version') == 2
    assert "目前這版" in html and "還原成這版" in html
    with app.app_context():
        first = LearningProfileOutput.query.order_by(LearningProfileOutput.id).first()
        first_id = first.id
    response = client.post(f"/student/autobiography/{first_id}/restore")
    assert response.status_code == 302 and "restored=1" in response.headers["Location"]
    with app.app_context():
        outputs = LearningProfileOutput.query.order_by(LearningProfileOutput.id).all()
        assert len(outputs) == 3                      # 還原＝另存新版，舊的兩版都還在
        assert "第一版的內容" in outputs[-1].content_json["paragraphs"][0]["text"]
        assert outputs[-1].content_json.get("origin") == "restore"
        assert AuditLog.query.filter_by(action="autobiography.restore").count() == 1
    assert "已把第 1 版的內容另存成最新的第 3 版" in client.get(response.headers["Location"]).get_data(as_text=True)


def test_cannot_restore_other_students_version(app):
    from app.models import LearningProfileOutput
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    with app.app_context():
        oid = LearningProfileOutput.query.first().id
    other = login(app, "other")
    assert other.post(f"/student/autobiography/{oid}/restore").status_code == 403


def _second_target(app, client):
    with app.app_context():
        other = AdmissionProgram.query.filter(AdmissionProgram.id != program(app)).first().id
    client.post("/student/targets", data={"program_id": other})
    return other


def test_school_menu_shows_versions_and_copy_starts_other_school(app):
    from app.models import LearningProfileOutput
    client = login(app)
    choose_target(app, client)
    other = _second_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：我參加了校園黑客松。")
    html = _page(client, app)
    assert "f5-school__menu" in html and "第 1 版" in html and "用這份當起點" in html

    response = client.post("/student/autobiography/copy", data={"from_program_id": program(app), "program_id": other})
    assert response.status_code == 302 and f"program_id={other}" in response.headers["Location"]
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        copied = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, other))
        original = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        assert copied.id != original.id and copied.content_json["program_id"] == other
        assert "校園黑客松" in copied.content_json["paragraphs"][0]["text"]
        assert autobiography_service.version_of(copied) == 1
        assert LearningProfileOutput.query.count() == 2   # 原本那所不變
    # 再複製一次不會蓋掉那所已經有的自傳
    again = client.post("/student/autobiography/copy", data={"from_program_id": program(app), "program_id": other})
    assert again.status_code == 302
    with app.app_context():
        assert LearningProfileOutput.query.count() == 2


def test_cannot_copy_to_school_that_is_not_my_target(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    with app.app_context():
        not_mine = AdmissionProgram.query.filter(AdmissionProgram.id != program(app)).first().id
    response = client.post("/student/autobiography/copy", data={"from_program_id": program(app), "program_id": not_mine})
    assert response.status_code == 404


def test_paper_and_word_have_no_paragraph_subheadings(app):
    import io
    from docx import Document
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：我在專題負責資料表設計。\n\n未來規劃\n僅為測試資料：想學資料分析。")
    html = _page(client, app)
    assert "<h2>學習動機</h2>" not in html and "<h2>未來規劃</h2>" not in html
    preview = client.get(f"/student/portfolio-view/{program(app)}").get_data(as_text=True)
    assert "<h2>學習動機</h2>" not in preview and "我在專題負責資料表設計" in preview
    doc = Document(io.BytesIO(client.get(f"/student/targets/{program(app)}/package.docx").data))
    headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert "學習動機" not in headings and "未來規劃" not in headings
    assert any("我在專題負責資料表設計" in p.text for p in doc.paragraphs)


def test_toolbar_has_more_menu_for_secondary_buttons(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    assert "data-f5-more" in html and 'aria-label="更多工具"' in html
    for priority in ("1", "2", "3", "4"):
        assert f'data-f5-collapse="{priority}"' in html


def test_writing_room_hides_review_track_unless_teacher_asked_for_changes(app):
    from app.models import PackageReview
    client = login(app)
    choose_target(app, client)
    _start(client, app)
    html = _page(client, app)
    assert '<div class="f5-track-wrap" hidden>' in html and "data-review-track" in html
    assert "data-f5-quiet" in html
    client.post(f"/student/targets/{program(app)}/review", data={"next": "bio"})
    with app.app_context():
        review = PackageReview.query.order_by(PackageReview.id.desc()).first()
        review.status = "needs_revision"
        review.comment = "僅為測試資料：第二段請寫你負責哪一塊。"
        db.session.commit()
    html = _page(client, app)
    assert '<div class="f5-track-wrap">' in html and "第二段請寫你負責哪一塊" in html
