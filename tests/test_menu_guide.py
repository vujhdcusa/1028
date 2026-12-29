"""操作說明（每個選單的滑鼠操作動畫）與導覽卡帶出動畫網址（2026-12-01）。全部是假資料，僅為測試資料。"""
import json

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import menu_guide

ROWS = [
    {"role": "teacher", "role_name": "導師", "no": 1, "group": "開始", "label": "工作台", "href": "/teacher/dashboard",
     "title": "測試導師", "hints": ["每天先看這頁"], "gif": "teacher/01.gif", "png": "teacher/01.png"},
    {"role": "teacher", "role_name": "導師", "no": 2, "group": "班級照護", "label": "學生名單", "href": "/teacher/roster",
     "title": "學生名單", "hints": ["一列一位學生", "先選班級"], "gif": "teacher/02.gif", "png": "teacher/02.png"},
    {"role": "chief", "role_name": "科主任", "no": 1, "group": "開始", "label": "工作台", "href": "/staff/dashboard",
     "title": "工作台", "hints": [], "gif": "chief/01.gif", "png": "chief/01.png"},
    {"role": "staff", "role_name": "科助", "no": 1, "group": "開始", "label": "工作台", "href": "/staff/dashboard",
     "title": "工作台", "hints": [], "gif": "staff/01.gif", "png": "staff/01.png"},
    {"role": "student", "role_name": "學生", "no": 5, "group": "我的檔案", "label": "企業實習",
     "href": "/student/portfolio?category=internship", "title": "企業實習", "hints": [], "gif": "student/05.gif",
     "keyframe": "student/05.jpg"},
    {"role": "student", "role_name": "學生", "no": 6, "group": "我的檔案", "label": "實務專題",
     "href": "/student/portfolio?category=project", "title": "實務專題", "hints": [], "gif": "student/06.gif",
     "png": "student/06.png"},
    {"role": "admin", "role_name": "系統管理員", "no": 1, "group": "開始", "label": "系統總覽", "href": "/admin/dashboard",
     "error": "錄製失敗的不列出"},
]


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text(json.dumps(ROWS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(menu_guide, "GUIDE_DIR", tmp_path)
    menu_guide._cache.clear()
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role, title in (("fake-t", "teacher", None), ("fake-chief", "staff", "主任"),
                                      ("fake-assist", "staff", "科助"), ("fake-admin", "admin", None),
                                      ("fake-s", "student", None)):
            user = User(username=username, display_name=username, role=role, job_title=title)
            user.set_password("fake-test-password")
            db.session.add(user)
        db.session.commit()
    yield app
    menu_guide._cache.clear()


def client_for(app, username):
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def test_teacher_sees_only_teacher_animations_grouped_by_menu(app):
    html = client_for(app, "fake-t").get("/guide").get_data(as_text=True)
    assert "左側選單共 2 項" in html
    assert 'src="/static/guide/teacher/01.gif"' in html and 'src="/static/guide/teacher/02.gif"' in html
    assert "chief/01.gif" not in html and "student/05.gif" not in html
    assert html.index("開始") < html.index("班級照護")
    assert "<li>先選班級</li>" in html and 'href="/teacher/roster">打開這一頁' in html


def test_staff_accounts_split_into_chief_and_assistant(app):
    assert "chief/01.gif" in client_for(app, "fake-chief").get("/guide").get_data(as_text=True)
    html = client_for(app, "fake-assist").get("/guide").get_data(as_text=True)
    assert "staff/01.gif" in html and "chief/01.gif" not in html


def test_admin_can_switch_roles_without_open_links_and_failed_rows_are_hidden(app):
    client = client_for(app, "fake-admin")
    html = client.get("/guide?role=teacher").get_data(as_text=True)
    assert "teacher/02.gif" in html and "打開這一頁" not in html
    assert "錄製失敗" not in client.get("/guide").get_data(as_text=True)
    assert client.get("/guide?role=nobody").status_code == 404


def test_page_carries_its_own_animation_for_the_tour_card(app):
    html = client_for(app, "fake-t").get("/teacher/roster").get_data(as_text=True)
    assert 'data-guide-gif="/static/guide/teacher/02.gif"' in html
    assert 'data-guide-url="/guide#guide-teacher-2"' in html


def test_same_path_with_different_category_matches_the_full_url(app):
    with app.test_request_context():
        with app.app_context():
            student = User.query.filter_by(username="fake-s").one()
            assert menu_guide.for_page(student, "/student/portfolio?category=project")["no"] == 6
            assert menu_guide.for_page(student, "/student/portfolio?") is None  # 同路徑兩段，猜不出是哪一段就不放


def test_help_page_and_account_menu_link_to_the_guide(app):
    html = client_for(app, "fake-t").get("/help").get_data(as_text=True)
    assert 'href="/guide" data-menu-guide-link' in html
    assert "操作說明（動畫）" in html
