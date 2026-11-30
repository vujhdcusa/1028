"""實習履歷自動帶入已確認證照與競賽的圖片（使用者 2026-11-26：不用學生一張一張上傳）。僅為測試資料。

用 docs/OCR測試資料 的真實格式證照圖（依專題規則，不用自己畫的假圖）。
"""
import shutil
from datetime import date
from pathlib import Path

import pytest
from docx import Document

from app import create_app
from app.extensions import db
from app.models import CredentialRecord, Portfolio, PortfolioEvidence, SourceDocument, StudentProfile, User
from app.services import autobiography_images, internship_resume_draft as drafts
from app.services.journey_service import academic_year_of

SAMPLE = Path(__file__).resolve().parent.parent / "docs" / "OCR測試資料" / "電腦軟體應用乙級.png"


@pytest.fixture
def app(tmp_path):
    if not SAMPLE.exists():
        pytest.skip("本機沒有 docs/OCR測試資料 的樣本（含個資，不放進 git）")
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        stu = User(username="stu", display_name="測試學生", role="student")
        stu.set_password("pw")
        db.session.add(stu)
        db.session.flush()
        db.session.add(StudentProfile(user_id=stu.id, student_no="s1", class_name="甲班",
                                      admission_year=academic_year_of(date.today()) - 3))
        cert_file = tmp_path / "cert.png"
        award_file = tmp_path / "award.png"
        shutil.copy(SAMPLE, cert_file)
        shutil.copy(SAMPLE, award_file)
        doc = SourceDocument(owner_id=stu.id, document_type="credential", display_name="電腦軟體應用乙級.png",
                             file_path=str(cert_file), sha256="0" * 64, status="confirmed")
        db.session.add(doc)
        db.session.flush()
        db.session.add(CredentialRecord(student_id=stu.id, source_document_id=doc.id, credential_name="電腦軟體應用",
                                        level="乙級", issue_date=date(2025, 5, 20), confirmation_status="confirmed"))
        # 還沒確認的證照不能帶入
        db.session.add(CredentialRecord(student_id=stu.id, source_document_id=doc.id, credential_name="未確認證照",
                                        confirmation_status="pending"))
        contest = Portfolio(student_id=stu.id, title="校內程式競賽佳作", category="competition", school_year=3,
                            status="confirmed")
        db.session.add(contest)
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=contest.id, evidence_type="file", display_name="獎狀.png",
                                         file_path=str(award_file)))
        db.session.commit()
        app.config["STU_ID"] = stu.id
    return app


def _folder_files(app):
    folder = Path(app.config["UPLOAD_FOLDER"]) / "autobiography-images" / str(app.config["STU_ID"])
    return sorted(p.name for p in folder.glob("*.jpg")) if folder.exists() else []


def test_confirmed_certificate_and_award_images_are_filled_automatically(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        draft = drafts.load(student)
        certs = [c for c in draft["certimg"] if c["image"]]
        contests = [c for c in draft["contest"] if c["image"]]
        assert [c["name"] for c in certs] == ["電腦軟體應用 乙級"]  # 未確認的沒帶入
        assert [c["caption"] for c in contests] == ["校內程式競賽佳作"]
        assert autobiography_images.image_path(student.id, certs[0]["image"]) is not None
        assert len(draft["certimg"]) >= drafts.CERT_IMAGE_SLOTS  # 其餘格子仍留給學生


def test_same_file_is_converted_only_once(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        first = drafts.load(student)["certimg"][0]["image"]
        files = _folder_files(app)
        assert drafts.load(student)["certimg"][0]["image"] == first
        assert _folder_files(app) == files  # 再開一次頁面不會多出檔案


def test_students_own_choices_are_not_overwritten(app):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        draft = drafts.load(student)
        draft["certimg"] = [{"name": "我自己放的", "image": ""}] + [{"name": "", "image": ""}] * 7
        drafts.save(student, draft)
        db.session.commit()
        again = drafts.load(student)
        assert again["certimg"][0]["name"] == "我自己放的"
        assert not any(c["image"] for c in again["certimg"])
        assert any(c["image"] for c in again["contest"])  # 競賽那組學生沒動過，照樣自動帶入


def test_word_export_contains_the_auto_images(app):
    with app.app_context():
        from app.services import internship_resume as resume
        from app.services.journey_service import build_journey
        student = db.session.get(User, app.config["STU_ID"])
        draft = drafts.load(student)
        options = resume.build_options(student, build_journey(student))
        choices = resume.read_choices(_Form(), options)
        stream = drafts.build_docx(student, options, choices, draft)
        pictures = Document(stream).inline_shapes
        assert len(pictures) >= 2  # 證照圖＋競賽圖


class _Form(dict):
    def getlist(self, key):
        return []


def test_award_category_images_are_filled_as_contest(app, tmp_path):
    with app.app_context():
        student = db.session.get(User, app.config["STU_ID"])
        extra = tmp_path / "award2.png"
        shutil.copy(SAMPLE, extra)
        award = Portfolio(student_id=student.id, title="校內獎狀（測試）", category="award", school_year=3,
                          status="confirmed")
        db.session.add(award)
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=award.id, evidence_type="file", display_name="獎狀2.png",
                                         file_path=str(extra)))
        db.session.commit()
        captions = [c["caption"] for c in drafts.load(student)["contest"] if c["image"]]
        assert "校內獎狀（測試）" in captions
