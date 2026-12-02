"""實習履歷的成績單頁：空白時自動帶入學生上傳、已確認的成績單原檔（使用者 2026-12-02）。僅為測試資料。

用 docs/OCR測試資料 的真實格式成績單（依專題規則，不用自己畫的假圖）；樣本含個資不進 git，找不到就略過。
"""
import shutil
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import SourceDocument, StudentProfile, User
from app.services import autobiography_images, internship_resume_draft as drafts
from app.services.journey_service import academic_year_of

_FOLDERS = [Path(__file__).resolve().parent.parent / "docs" / "OCR測試資料", Path("D:/democase/ai/docs/OCR測試資料")]
SAMPLES = next((folder for folder in _FOLDERS if (folder / "成績單.png").exists()), None)


@pytest.fixture
def app(tmp_path):
    if SAMPLES is None:
        pytest.skip("本機沒有 docs/OCR測試資料 的樣本（含個資，不放進 git）")
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        for name in ("stu", "other"):
            user = User(username=name, display_name=name, role="student")
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="stu").one()
        other = User.query.filter_by(username="other").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="s1", class_name="甲班",
                                      admission_year=academic_year_of(date.today()) - 3))

        def add(owner, sample, status="confirmed", kind="transcript"):
            target = tmp_path / f"{owner.username}-{status}-{sample}"
            shutil.copy(SAMPLES / sample, target)
            db.session.add(SourceDocument(owner_id=owner.id, document_type=kind, display_name=sample,
                                          file_path=str(target), sha256="0" * 64, status=status))

        add(stu, "成績單.png")                       # 橫的照片，已確認
        add(stu, "7-1~3年級成績單.png", status="pending")  # 還沒確認：不能帶入
        add(other, "成績單.png")                     # 別人的：不能帶入
        add(stu, "電腦軟體應用乙級.png", kind="credential")  # 證照不是成績單
        db.session.commit()
        app.config["STU_ID"] = stu.id
    return app


def test_confirmed_transcript_is_filled_and_turned_upright(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        images = drafts.load(student)["transcript"]
        assert len(images) == 1  # 只有自己、已確認的那一份成績單
        with Image.open(autobiography_images.image_path(student.id, images[0])) as picture:
            assert picture.height > picture.width  # 原檔是橫的，放進直式 A4 前轉成直的


def test_page_shows_the_transcript_without_student_uploading_again(app):
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    html = client.get("/student/internship-resume").get_data(as_text=True)
    assert html.count('name="transcript_image"') >= 1


def test_same_transcript_is_converted_only_once(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        first = drafts.load(student)["transcript"]
        folder = Path(app.config["UPLOAD_FOLDER"]) / "autobiography-images" / str(student.id)
        files = sorted(p.name for p in folder.glob("*.jpg"))
        assert drafts.load(student)["transcript"] == first
        assert sorted(p.name for p in folder.glob("*.jpg")) == files


def test_students_own_transcript_choice_is_kept(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        draft = drafts.load(student)
        own, _, _ = autobiography_images.rotate_image(student.id, draft["transcript"][0])
        draft["transcript"] = [own]
        drafts.save(student, draft)
        db.session.commit()
        assert drafts.load(student)["transcript"] == [own]


def test_pdf_transcript_brings_each_page_up_to_the_limit(app, tmp_path):
    pdf = SAMPLES / "1~3年級成績單11410.pdf"
    if not pdf.exists():
        pytest.skip("沒有成績單 PDF 樣本")
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        target = tmp_path / "transcript.pdf"
        shutil.copy(pdf, target)
        db.session.add(SourceDocument(owner_id=student.id, document_type="transcript", display_name="成績單.pdf",
                                      file_path=str(target), sha256="1" * 64, status="confirmed"))
        db.session.commit()
        images = drafts.load(student)["transcript"]
        assert 2 <= len(images) <= drafts.TRANSCRIPT_MAX  # 照片 1 張＋PDF 至少 1 頁，最多 4 頁
        assert len(set(images)) == len(images)
