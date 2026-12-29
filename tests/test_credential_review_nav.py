"""證照的辨識中、確認頁側欄與麵包屑要亮「檢定證照」，不是「成績單」（2026-12-01 使用者：在證照頁上傳後像跳到成績單頁）。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import SourceDocument, StudentProfile, User


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="fake-stu", display_name="測試學生", role="student")
        user.set_password("fake-test-password")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="TEST-0001", class_name="測試班", admission_year=111))
        for kind in ("credential", "transcript"):
            path = tmp_path / f"{kind}.png"
            path.write_bytes(b"fake")
            db.session.add(SourceDocument(owner_id=user.id, document_type=kind, display_name=path.name,
                                          file_path=str(path), status="confirmed", sha256="0" * 64))
        db.session.commit()
    return app


def current(app, path):
    from app.services.staff_nav import student_current_href, student_nav_groups
    with app.test_request_context(path):
        with app.app_context():
            user = User.query.filter_by(username="fake-stu").one()
            return student_current_href(student_nav_groups(user), path)


def test_credential_document_pages_highlight_credentials(app):
    with app.app_context():
        credential = SourceDocument.query.filter_by(document_type="credential").one().id
        transcript = SourceDocument.query.filter_by(document_type="transcript").one().id
    assert "credential" in current(app, f"/student/learning-profile/documents/{credential}/review")
    assert "credential" in current(app, f"/student/learning-profile/documents/{credential}/processing")
    assert current(app, f"/student/learning-profile/documents/{transcript}/review") == "/student/learning-profile"
    assert current(app, "/student/learning-profile/documents/99999/review") == "/student/learning-profile"  # 查不到照舊
