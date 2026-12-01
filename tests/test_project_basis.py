"""實務專題頁：專題關卡、課程檢核、參考依據（2026-12-01）。公告標題是假資料，僅為測試資料。"""
import json
import os

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import im_news

FAKE_ITEMS = [
    {"title": "114學年專題期中審查相關資訊公告", "url": "https://im.ukn.edu.tw/p/406-1028-1.php", "id": 1},
    {"title": "114學年專題期中審查(寒修)結果公告", "url": "https://im.ukn.edu.tw/p/406-1028-2.php", "id": 2},
    {"title": "114學年專題期中複評結果公告", "url": "https://im.ukn.edu.tw/p/406-1028-3.php", "id": 3},
    {"title": "114學年專題複評結果公告", "url": "https://im.ukn.edu.tw/p/406-1028-4.php", "id": 4},
    {"title": "114學年專題二次複評結果公告", "url": "https://im.ukn.edu.tw/p/406-1028-5.php", "id": 5},
    {"title": "113學年度Java程式語言課程檢核相關資訊", "url": "https://im.ukn.edu.tw/p/406-1028-6.php", "id": 6},
    {"title": "114學年度行動APP開發與上架課(寒修)檢核結果", "url": "https://im.ukn.edu.tw/p/406-1028-7.php", "id": 7},
    {"title": "114學年度行動APP開發與上架課程檢核相關資訊", "url": "https://im.ukn.edu.tw/p/406-1028-8.php", "id": 8},
]


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    app.instance_path = str(tmp_path)
    with app.app_context():
        db.create_all()
        user = User(username="fake-stu", display_name="fake-stu", role="student")
        user.set_password("fake-test-password")
        db.session.add(user)
        db.session.commit()
    return app


def write_cache(app, items):
    with open(os.path.join(app.instance_path, "im_news.json"), "w", encoding="utf-8") as handle:
        json.dump({"fetched_at": "2026-12-01T00:00:00+00:00", "items": items}, handle, ensure_ascii=False)


def test_stages_pick_right_announcement_and_courses_merge(app):
    write_cache(app, FAKE_ITEMS)
    with app.app_context():
        data = im_news.project_page_data()
    stages = {s["label"]: (s["item"] or {}).get("id") for s in data["stages"]}
    assert stages["期中審查"] == 1 and stages["寒修"] == 2  # 期中審查不拿寒修那則
    assert stages["期中複評"] == 3 and stages["複評"] == 4 and stages["二次複評"] == 5
    assert stages["專題競賽暨成果發表會"] is None
    names = [c["name"] for c in data["courses"]]
    assert names.count("行動APP開發與上架") == 1 and "Java程式語言" in names


def test_project_page_shows_course_note_stages_checks_and_sources(app):
    write_cache(app, FAKE_ITEMS)
    with app.app_context():
        user_id = User.query.filter_by(username="fake-stu").one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    html = client.get("/student/portfolio?category=project").get_data(as_text=True)
    assert "data-project-basis" in html and "課號 5345609" in html and "data-no-tip" in html
    assert "114學年專題二次複評結果公告" in html and "Java程式語言" in html
    assert "CSID=5345609" in html and "405-1028-609" in html
    other = client.get("/student/portfolio?category=works").get_data(as_text=True)
    assert "data-project-basis" not in other  # 作品集頁不放


def student_client(app):
    with app.app_context():
        user_id = User.query.filter_by(username="fake-stu").one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def test_blocks_are_marked_for_header_question_mark(app):
    write_cache(app, FAKE_ITEMS + [
        {"title": "114學年度實習生第二次返校座談會", "url": "https://im.ukn.edu.tw/p/406-1028-9.php", "id": 9},
        {"title": "114學年度實習成果發表會時程公告", "url": "https://im.ukn.edu.tw/p/406-1028-10.php", "id": 10},
        {"title": "113學年實習單位錄取名單(更新)", "url": "https://im.ukn.edu.tw/p/406-1028-11.php", "id": 11},
        {"title": "114年實習單位錄取名單", "url": "https://im.ukn.edu.tw/p/406-1028-12.php", "id": 12},
    ])
    client = student_client(app)
    project = client.get("/student/portfolio?category=project").get_data(as_text=True)
    assert "data-project-basis data-tip-block" in project
    intern = client.get("/student/portfolio?category=internship").get_data(as_text=True)
    assert "data-internship-basis data-tip-block" in intern
    assert "114學年度實習生第二次返校座談會" in intern and "114學年度實習成果發表會時程公告" in intern
    assert "412-1028-1193" in intern  # 實習申請那一關沒有公告，連到實習表格
    # 12-01：有哪些實習公司（錄取名單，新的在前、只放連結）與媒合放榜方式
    assert "data-internship-companies" in intern and "data-internship-matching" in intern
    assert intern.index("114年實習單位錄取名單") < intern.index("113學年實習單位錄取名單(更新)")
    assert "優先錄取條件" in intern and "科務會議" in intern
    transcript = client.get("/student/learning-profile").get_data(as_text=True)
    assert "data-transcript-remedy data-tip-block" in transcript
    assert "重補修單" in transcript and "補考申請單" in transcript and "成績更正申請書" in transcript
    assert "daa.ukn.edu.tw" in transcript


def test_project_page_without_cache_still_renders(app):
    with app.app_context():
        user_id = User.query.filter_by(username="fake-stu").one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    response = client.get("/student/portfolio?category=project")
    assert response.status_code == 200 and "還沒抓到這一關的公告" in response.get_data(as_text=True)
