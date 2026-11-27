"""G4：「我的資料」總覽的成績單、證照卡片，「＋ 新增」直接到上傳頁。僅為測試資料（合成）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import my_data_service


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="113534902", display_name="合成學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="113534902", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def _cards(app):
    with app.test_request_context():
        user = User.query.filter_by(username="113534902").one()
        return {card["key"]: card for group in my_data_service.my_data_cards(user) for card in group["cards"]}


def test_transcript_and_credential_add_go_to_upload_page(app):
    with app.app_context():
        cards = _cards(app)
    assert cards["transcript"]["add_href"] == "/student/learning-profile/upload?type=transcript"
    assert cards["credential"]["add_href"] == "/student/learning-profile/upload?type=credential"


def test_upload_links_open_for_student(app):
    client = app.test_client()
    client.post("/login", data={"username": "113534902", "password": "pw"})
    for path in ("/student/learning-profile/upload?type=transcript", "/student/learning-profile/upload?type=credential"):
        assert client.get(path).status_code == 200
