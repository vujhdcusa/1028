"""2026-12-24 回報 F-378：檔名太長時上傳會 500。全部假資料，僅為測試資料。"""
from io import BytesIO

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Portfolio, PortfolioEvidence, SourceDocument, StudentProfile, User
from app.security import validate_upload_filename
from app.services import storage_service


def png():
    out = BytesIO()
    Image.new("RGB", (900, 1200), "white").save(out, "PNG")
    return BytesIO(out.getvalue())


@pytest.fixture
def app(tmp_path, monkeypatch):
    from app.services import ocr_queue
    monkeypatch.setattr(ocr_queue, "enqueue", lambda *a, **k: None, raising=False)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path),
                      "PROPAGATE_EXCEPTIONS": False})
    with app.app_context():
        db.create_all()
        user = User(username="stu", display_name="測試生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="111000001", class_name="資管五甲", admission_year=111))
        db.session.commit()
        yield app
        db.session.remove()


def login(app):
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    return client


@pytest.mark.parametrize("stem", ["檔" * 240, "a" * 240])
def test_long_names_can_be_uploaded(app, stem):
    client = login(app)
    response = client.post("/student/learning-profile/documents", content_type="multipart/form-data",
                           data={"document_type": "credential", "file": (png(), f"{stem}.png")})
    assert response.status_code == 302
    document = SourceDocument.query.one()
    assert document.display_name.endswith(".png") and len(document.display_name) <= 140
    response = client.post("/student/portfolio", content_type="multipart/form-data", data={
        "title": "長檔名測試", "category": "competition", "description": "僅為測試資料", "school_year": "3", "semester": "1",
        "evidence_file": (png(), f"{stem}.png")})
    assert response.status_code == 302 and Portfolio.query.count() == 1
    assert len(PortfolioEvidence.query.one().display_name) <= 140


def test_stored_name_fits_windows_and_linux():
    name = storage_service._stored_name("檔" * 240 + ".png")
    assert name.endswith(".png") and len(name) <= 255 and len(name.encode("utf-8")) <= 255
    assert validate_upload_filename("作品 1.PDF", {"pdf"}) == "作品_1.PDF"


def test_write_failure_is_a_chinese_400(app, monkeypatch):
    def full(*_args):
        raise OSError("disk full")
    monkeypatch.setattr(storage_service.LocalStorage, "save", full)
    response = login(app).post("/student/learning-profile/documents", content_type="multipart/form-data",
                               data={"document_type": "credential", "file": (png(), "證照.png")})
    assert response.status_code == 400 and "檔案沒有存成功" in response.get_data(as_text=True)
    assert SourceDocument.query.count() == 0
