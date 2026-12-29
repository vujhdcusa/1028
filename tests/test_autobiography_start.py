"""融合 5 第 0 項：一進來就是完整 A4，三種開始方式（看範例直接改、自己寫、貼上別處寫好的）。（僅為測試資料）"""
import io

from docx import Document

from app.extensions import db
from app.models import AdmissionProgram, ClassAdvisor, LearningProfileOutput, User
from app.services import autobiography_service
from tests.test_autobiography import _set_grade, app, choose_target, login, program  # noqa: F401


def _latest(app):
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = db.session.get(AdmissionProgram, program(app))
        draft = autobiography_service.latest_draft(student, target)
        return dict(draft.content_json) if draft else None


def _start(client, app, mode, **extra):
    return client.post("/student/autobiography/start", data={"program_id": program(app), "mode": mode, **extra})


def _docx_text(client, app):
    data = client.get(f"/student/targets/{program(app)}/package.docx").data
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


def test_first_visit_shows_full_a4_and_three_ways_not_essay_questions(app):
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)

    assert "data-bio-start-band" in html
    # 12-02 使用者：「看範例的功能直接拿掉，不要包一層又一層」——只剩「自己寫」和「貼上」，一進來不再出現範例 A4
    for mode in ("blank", "paste"):
        assert f'data-bio-start="{mode}"' in html
    assert 'data-bio-start="sample"' not in html and "看範例直接改" not in html
    assert "bio-start-preview" not in html
    # 五題引導收起來（不是第一眼看到的表單），想被引導的人自己打開
    assert '<details class="sheet bio-guide-fold"' in html
    assert html.index("data-bio-start-band") < html.index("bio-guide-fold")
    # 範例只是預覽，還沒存
    assert _latest(app) is None


def test_sample_start_uses_only_confirmed_facts_and_leaves_blanks(app):
    client = login(app)
    choose_target(app, client)
    response = _start(client, app, "sample")
    assert response.status_code == 302 and "started=sample" in response.headers["Location"]

    content = _latest(app)
    texts = "\n".join(p["text"] for p in content["paragraphs"])
    assert content["start_mode"] == "sample" and content["provider"] == "sample"
    assert all(p["text"] for p in content["paragraphs"])   # 每章都有字（有資料就排資料，沒有就【請補】）
    assert "【請補" in texts
    assert "校園黑客松" in texts
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert 'data-bio-started="sample"' in page and "data-inline-writing" in page


def test_blank_start_has_titles_and_grey_hints_only(app):
    client = login(app)
    choose_target(app, client)
    response = _start(client, app, "blank")
    assert response.status_code == 302

    content = _latest(app)
    assert content["start_mode"] == "blank"
    assert [p["title"] for p in content["paragraphs"]][0] == "學習動機"
    assert all(p["text"] == "" and p["hint"] for p in content["paragraphs"])
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert 'data-hint="寫一件讓你選資管的事"' in page


def test_paste_splits_by_headings_and_flags_unsupported(app):
    client = login(app)
    choose_target(app, client)
    pasted = ("一、學習動機\n專二參加校園黑客松，三人一組完成報名網站。\n\n"
              "未來規劃\n進二技後想先學資料分析。\n我曾獲得全國冠軍。")
    response = _start(client, app, "paste", pasted=pasted)
    assert response.status_code == 302 and "started=paste" in response.headers["Location"]

    content = _latest(app)
    by_title = {p["title"]: p["text"] for p in content["paragraphs"]}
    assert "校園黑客松" in by_title["學習動機"]
    assert "資料分析" in by_title["未來規劃"]
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "data-bio-unsupported" in page and "全國冠軍" in page


def test_paste_without_headings_goes_into_one_chapter(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="我是測試學生，這是一段沒有小標題的自傳。\n第二行也是自傳內容。")

    titles = [p["title"] for p in _latest(app)["paragraphs"]]
    assert titles == ["自傳", "未來規劃"]


def test_empty_paste_is_rejected_and_nothing_saved(app):
    client = login(app)
    choose_target(app, client)
    response = _start(client, app, "paste", pasted="   ")

    assert response.status_code == 400
    assert "請先貼上" in response.get_data(as_text=True)
    assert _latest(app) is None


def test_switching_way_keeps_old_version(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app, "sample")
    redo = client.get(f"/student/autobiography?program_id={program(app)}&redo=1").get_data(as_text=True)
    assert "data-bio-start-keep" in redo   # 換方式前提醒：另存新版，不刪舊版
    _start(client, app, "blank")

    with app.app_context():
        versions = LearningProfileOutput.query.filter_by(output_type=autobiography_service.OUTPUT_TYPE).count()
    assert versions == 2


def test_junior_sees_sample_a4_but_cannot_start(app):
    _set_grade(app, 3)
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)

    assert "bio-start-preview" not in html   # 12-02：範例 A4 拿掉
    for mode in ("blank", "paste"):
        button = html.split(f'data-bio-start="{mode}"', 1)[1].split(">", 1)[0]
        assert "disabled" in button, mode
    assert _start(client, app, "sample").status_code in (302, 403)
    assert _latest(app) is None


def test_teacher_and_word_see_the_same_a4_text(app):
    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n僅為測試資料：我在專題負責資料表設計。\n\n未來規劃\n僅為測試資料：想學資料分析。")
    word = _docx_text(client, app)
    assert "我在專題負責資料表設計" in word and "想學資料分析" in word

    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        teacher = User(username="tea", display_name="陳", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=student.student_profile.class_name, school_year=115))
        db.session.commit()
        sid = student.id
        oid = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app))).id
    tea = login(app, "tea")
    page = tea.get(f"/teacher/students/{sid}/autobiography/{oid}/edit").get_data(as_text=True)
    assert "我在專題負責資料表設計" in page and "想學資料分析" in page


def test_send_button_opens_checklist_without_blocking(app):
    """融合 5 第 2 項：送給導師先列檢查清單（【請補】、找不到根據、還沒寫的章），但「還是送出」照樣送得出去。"""
    client = login(app)
    choose_target(app, client)
    _start(client, app, "sample")
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)

    assert "data-f5-send-dialog" in html
    assert "送出前，系統幫你看過一遍" in html
    assert "處【請補】沒填" in html
    assert "還沒寫：" in html or "每章都有內容" in html
    assert "data-f5-go-fix" in html and "還是送出" in html
    # 粉紅色「AI 與資料使用說明」框拿掉，說明改成小助手面板裡的一行字
    assert 'class="ai-boundary' not in html

    response = client.post(f"/student/targets/{program(app)}/review", data={"next": "bio"})
    assert response.status_code == 302 and "sent=1" in response.headers["Location"]
    after = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "這一版已經送出，等導師回覆" in after


def test_checklist_flags_unsupported_and_empty_plan(app):
    from app.routes.student import _send_checklist

    client = login(app)
    choose_target(app, client)
    _start(client, app, "paste", pasted="學習動機\n我曾獲得全國冠軍。")
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        draft = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        from app.services import autobiography_review
        content = draft.content_json
        reviews = autobiography_review.review_paragraphs(content["paragraphs"], content["facts"], content.get("answers", {}))
        check = _send_checklist(draft, None, reviews, [], [])
    texts = [item["text"] for item in check["items"]]
    assert check["can_send"] and check["label"] == "送給導師"
    assert any("資料裡對不到" in t and "全國冠軍" in t for t in texts)
    assert any(t.startswith("還沒寫：") and "讀書計畫" in t for t in texts)
    assert check["problems"] >= 2
