"""2026-12-24 回報信箱（F-158、F-253、F-257）的修正。全部假資料，僅為測試資料。"""
import pytest

from app.services import autobiography_service, knowledge_service
from app.services.autobiography_review import unsupported_sentences
from app.services.credential_analysis import _issuer_candidate
from app.services.document_analysis_service import _parse_transcript_text
from app.services.ocr_pipeline import split_course_mark


@pytest.mark.parametrize("question", ["成績單要去哪裡印", "成績單哪裡列印"])
def test_assistant_knows_where_to_print_transcript(question):
    assert any("繳費機" in str(item) for item in knowledge_service.search(question))


def test_copied_instruction_becomes_a_real_question_once():
    leak = "【請補：針對這裡缺的細節問一個具體問題】"
    text = autobiography_service._real_questions(f"我修過程式設計。{leak}後來{leak}", "困難與成長")
    assert "問一個具體問題" not in text and text.count("【請補") == 1 and "卡關" in text
    real = "【請補：你負責哪一塊？】"
    assert autobiography_service._real_questions(real, "困難與成長") == real


def test_made_up_feelings_are_flagged_unless_student_wrote_them():
    sentence = "過程中我學會快速判斷問題，也沒有放棄。"
    assert unsupported_sentences(sentence, [], {}) == [sentence]
    assert unsupported_sentences(sentence, [], {"q": "我學會快速判斷問題，而且沒有放棄"}) == []


@pytest.mark.parametrize("name, expected", [
    ("管理學必修", ("管理學", "必")), ("微電影製作(選修)", ("微電影製作", "選")),
    ("管理學", ("管理學", None)), ("必修", ("必修", None)),
])
def test_required_mark_is_split_from_course_name(name, expected):
    assert split_course_mark(name) == expected


def test_text_transcript_keeps_clean_name_and_mark():
    course = _parse_transcript_text("管理學必修 3 80")[0]
    assert (course["course_name"], course["course_mark"]) == ("管理學", "必")
