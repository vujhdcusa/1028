"""12-28 大測試第 3 組（導師自傳、學生摘要、表單管理）修正的測試。以下皆僅為測試資料。"""
import io

import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AutobiographyComment, ClassAdvisor, CredentialRecord, FormCategory,
                        FormItem, LearningProfileOutput, Notification, StudentProfile, User)
from app.routes import teacher as teacher_routes
from app.services import autobiography_service

PARAGRAPHS = [
    {"title": "學習動機", "text": "我想讀資管（僅為測試資料）。", "sources": []},
    {"title": "未來規劃", "text": "我想做系統分析（僅為測試資料）。", "sources": []},
]


@pytest.fixture
def bio(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        stu = User(username="stu", display_name="測試學生甲", role="student")
        tea = User(username="tea", display_name="測試導師", role="teacher")
        for user in (stu, tea):
            user.set_password("pw")
        db.session.add_all([stu, tea])
        db.session.flush()
        db.session.add_all([
            StudentProfile(user_id=stu.id, student_no="DEMO-B3", class_name="測試甲班", admission_year=110),
            ClassAdvisor(teacher_id=tea.id, class_name="測試甲班", school_year=115),
        ])
        program = AdmissionProgram(program_code="B3", admission_year=115, school_name="測試科技大學",
                                   department_name="資訊管理系", status="published")
        db.session.add(program)
        db.session.flush()
        output = LearningProfileOutput(student_id=stu.id, output_type=autobiography_service.OUTPUT_TYPE, content_json={
            "program_id": program.id, "paragraphs": PARAGRAPHS, "version": 1, "editor_role": "ai",
            "provider": "demo", "facts": [], "answers": {},
        }, source_snapshot_json={})
        db.session.add(output)
        db.session.commit()
        ids = {"student": stu.id, "output": output.id}
    client = app.test_client()
    client.post("/login", data={"username": "tea", "password": "pw"})
    return app, client, ids


def _edit_url(ids):
    return f"/teacher/students/{ids['student']}/autobiography/{ids['output']}/edit"


def _state(app):
    with app.app_context():
        return (LearningProfileOutput.query.filter_by(output_type=autobiography_service.OUTPUT_TYPE).count(),
                Notification.query.count())


def test_t01_unchanged_teacher_edit_saves_nothing(bio):
    app, client, ids = bio
    data = {f"paragraph_{i}": f"  {p['text']}\n" for i, p in enumerate(PARAGRAPHS)}
    page = client.post(_edit_url(ids), data=data, follow_redirects=True).get_data(as_text=True)
    assert "內容沒有變動，沒有存新版" in page
    assert _state(app) == (1, 0)
    # 真的有改才存新版、才通知
    data["paragraph_1"] = "我想做資料分析（僅為測試資料）。"
    assert client.post(_edit_url(ids), data=data).status_code == 302
    assert _state(app) == (2, 1)


def test_t02_teacher_save_runs_inside_lock_and_same_base_only_once(bio, monkeypatch):
    app, client, ids = bio
    real = autobiography_service.save_edits
    held = []

    def spy(*args, **kwargs):
        held.append(teacher_routes._BIO_SAVE_LOCK.locked())
        return real(*args, **kwargs)

    monkeypatch.setattr(autobiography_service, "save_edits", spy)
    data = {"paragraph_0": PARAGRAPHS[0]["text"], "paragraph_1": "第一次改（僅為測試資料）。"}
    assert client.post(_edit_url(ids), data=data).status_code == 302
    # 同一個基準版本再送一次（內容不同）：只回「已有新版本」，不再多一版、不再通知
    data["paragraph_1"] = "第二次改（僅為測試資料）。"
    assert client.post(_edit_url(ids), data=data).status_code == 409
    assert held == [True, True] and not teacher_routes._BIO_SAVE_LOCK.locked()
    assert _state(app) == (2, 1)
    with app.app_context():
        versions = [row.content_json["version"] for row in LearningProfileOutput.query.all()]
    assert sorted(versions) == [1, 2]


def test_t03_too_long_paragraph_is_rejected_with_limit(bio):
    app, client, ids = bio
    data = {"paragraph_0": PARAGRAPHS[0]["text"], "paragraph_1": "字" * (teacher_routes.BIO_PARAGRAPH_MAX + 1)}
    page = client.post(_edit_url(ids), data=data, follow_redirects=True).get_data(as_text=True)
    assert "第 2 段超過上限" in page and f"每一段最多 {teacher_routes.BIO_PARAGRAPH_MAX} 字" in page
    assert _state(app) == (1, 0)
    # 剛好在上限內可以存
    data["paragraph_1"] = "字" * teacher_routes.BIO_PARAGRAPH_MAX
    assert client.post(_edit_url(ids), data=data).status_code == 302
    assert _state(app) == (2, 1)


def test_t03_whole_draft_limit(bio, monkeypatch):
    app, client, ids = bio
    monkeypatch.setattr(teacher_routes, "BIO_TOTAL_MAX", 30)
    data = {"paragraph_0": "字" * 20, "paragraph_1": "字" * 20}
    page = client.post(_edit_url(ids), data=data, follow_redirects=True).get_data(as_text=True)
    assert "整份共 40 字，超過上限" in page
    assert _state(app) == (1, 0)


def test_t05_same_open_comment_is_not_added_twice(bio):
    app, client, ids = bio
    url = f"/teacher/students/{ids['student']}/autobiography/{ids['output']}/comments"
    for _ in range(4):
        assert client.post(url, data={"paragraph": 1, "text": " 這裡請補例子（僅為測試資料） "}).status_code == 302
    with app.app_context():
        assert AutobiographyComment.query.count() == 1
        assert Notification.query.count() == 1
        # 標成已處理之後，同樣的文字可以再留一次
        from datetime import datetime, timezone
        AutobiographyComment.query.one().resolved_at = datetime.now(timezone.utc)
        db.session.commit()
    client.post(url, data={"paragraph": 1, "text": "這裡請補例子（僅為測試資料）"})
    # 別段、不同文字不受影響
    client.post(url, data={"paragraph": 0, "text": "這裡請補例子（僅為測試資料）"})
    with app.app_context():
        assert AutobiographyComment.query.count() == 3


def test_t13_student_summary_lists_this_students_counts(bio):
    app, client, ids = bio
    with app.app_context():
        db.session.add(CredentialRecord(student_id=ids["student"], credential_name="測試證照（僅為測試資料）",
                                        confirmation_status="confirmed"))
        db.session.commit()
    page = client.post(f"/teacher/students/{ids['student']}/summary").get_data(as_text=True)
    assert "<h1>學生資料摘要</h1>" in page and "班級資料摘要" not in page
    assert "證照 1 筆" in page and "成績 0 筆" in page
    assert "還沒有已確認資料的類別：成績、活動經歷" in page
    assert "人數：1" not in page and "回學生頁" in page


def test_f24_never_approved_form_shows_pending_not_unpublished(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        chief = User(username="chief", display_name="合成主任", role="staff", job_title="主任")
        helper = User(username="helper", display_name="合成科助", role="staff", job_title="科助")
        for user in (chief, helper):
            user.set_password("pw")
        db.session.add_all([chief, helper, FormCategory(name="常用表格", sort_order=1)])
        db.session.commit()
        category_id = FormCategory.query.one().id
    helper_client = app.test_client()
    helper_client.post("/login", data={"username": "helper", "password": "pw"})
    response = helper_client.post("/staff/forms", data={
        "title": "待核准的表單（僅為測試資料）", "category_id": category_id, "open_to_students": "1",
        "file": (io.BytesIO(b"%PDF-1.4\n% test only\n"), "form.pdf"),
    }, content_type="multipart/form-data")
    assert response.status_code in (200, 302)
    with app.app_context():
        item = FormItem.query.one()
        assert not item.is_published and item.approved_at is None
    client = app.test_client()
    client.post("/login", data={"username": "chief", "password": "pw"})
    page = client.get("/staff/forms").get_data(as_text=True)
    row = page[page.rindex("<tr>", 0, page.rindex("待核准的表單（僅為測試資料）")):]
    row = row[:row.index("</tr>")]
    assert '<span class="tag tag--warn">待核准</span>' in row and "已下架" not in row
    # 核准後再下架，才寫「已下架」
    with app.app_context():
        item_id = FormItem.query.one().id
    client.post(f"/staff/forms/{item_id}/publish", data={"action": "republish"})
    client.post(f"/staff/forms/{item_id}/publish", data={"action": "unpublish"})
    page = client.get("/staff/forms").get_data(as_text=True)
    row = page[page.rindex("<tr>", 0, page.rindex("待核准的表單（僅為測試資料）")):]
    assert "已下架" in row[:row.index("</tr>")]
