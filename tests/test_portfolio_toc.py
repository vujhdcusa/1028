"""備審 Word：客製目錄（每章列具體佐證、選放標示）、自傳與讀書計畫分章、自傳段落標題印出來。（僅為測試資料）"""
import io
import re

from docx import Document

from app.models import AdmissionProgram, User
from app.services import package_service
from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401


def _text(app, with_draft=True):
    client = login(app)
    choose_target(app, client)
    if with_draft:
        client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        document = Document(io.BytesIO(package_service.build_package_docx(student, prog).read()))
        return "\n".join(p.text for p in document.paragraphs)


def test_toc_lists_specific_evidence_under_chapters(app):
    """12-01 使用者決定照組員新設計：目錄只列章名與配分（不列各章細項）；佐證仍放在章節內文。"""
    text = _text(app)
    end = text.index("其他有利審查資料") if "其他有利審查資料" in text else text.index("\n簡歷表", text.index("四、其他"))
    toc = text[text.index("目錄"):end]
    assert "二、學習能力　30%" in toc and "2-2　自傳" in toc      # 12-17：照簡章項目分組，配分只寫一次
    assert not re.search(r"\d\.1　", toc)
    assert "校園黑客松" in text[end:]


def test_autobiography_headings_are_printed_and_plan_is_its_own_chapter(app):
    """11-26 使用者規則：紙面只有章名、不放段落小標題；「未來規劃」段仍歸讀書計畫章。"""
    text = _text(app)
    plan_at = text.rindex("　讀書計畫")
    assert "想學資料分析" in text[plan_at:]


def test_without_draft_both_chapters_keep_writing_hints(app):
    text = _text(app, with_draft=False)
    assert "請在此撰寫" in text and "請在此撰寫讀書計畫" in text
