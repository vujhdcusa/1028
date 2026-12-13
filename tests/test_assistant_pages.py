"""小助手到每一頁的介紹：頁面存在、問題不會被安全關卡誤擋、導師不主動跳泡泡。僅為測試資料。"""
from app.services import assistant_guard
from app.services.assistant_pages import CLOSING, STUDENT, TEACHER, intro_for
from tests.test_assistant import app, user  # noqa: F401


def test_every_intro_belongs_to_a_real_page(app):  # noqa: F811
    assert not (set(STUDENT) | set(TEACHER)) - set(app.view_functions)


def test_suggested_questions_are_allowed(app):  # noqa: F811
    with app.app_context():
        for role, name, pages in (("student", "stu", STUDENT), ("teacher", "teacher", TEACHER)):
            for _page, _lines, questions in pages.values():
                for question in questions:
                    assert assistant_guard.check(user(app, name), question) is None, question


def test_page_shows_intro_and_asks_at_the_end(app):  # noqa: F811
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    page = client.get("/student/learning-profile").get_data(as_text=True)
    block = page[page.index("data-assistant-intro"):page.index("data-assistant-form")]
    assert "data-bubble" in block and block.index("這裡放你的歷年成績") < block.index(CLOSING)
    assert "js/assistant-intro.js" in page


def test_teacher_gets_intro_without_bubble(app):  # noqa: F811
    client = app.test_client()
    client.post("/login", data={"username": "teacher", "password": "pw"})
    page = client.get("/teacher/dashboard").get_data(as_text=True)
    block = page[page.index("data-assistant-intro"):page.index("data-assistant-form")]
    assert "導師工作台" in block and "data-bubble" not in block


def test_unknown_page_has_no_intro():
    assert intro_for("student", "nope") is None and intro_for("admin", "student.matching") is None
