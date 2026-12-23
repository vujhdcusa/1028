"""2026-12-24 上線前檢查找到的問題。全部假資料，僅為測試資料。"""
from types import SimpleNamespace

import pytest

from app.services import assistant_agent_service as agent
from app.services import certificate_name_check as names
from app.services import ocr_pipeline
from app.services.autobiography_review import unsupported_sentences


def word(text, x=0, y=0, w=60):
    return {"text": text, "bbox": [x, y, x + w, y + 20]}


@pytest.mark.parametrize("question", [
    "報名中科大資管系需要幾個證照？", "中科大資管系備審報告最多幾頁？", "報名費最多可以減免多少？", "北商報名時間最多可以延長幾天？",
    "二技統測和四技統測考的科目有什麼不同？", "證照傳錯張了怎麼辦？", "證照掉了怎麼辦，會影響畢業嗎？",
    "證照顯示待導師確認，還沒算進畢業門檻怎麼辦？",
])
def test_fixed_answers_do_not_grab_other_questions(monkeypatch, question):
    from app.services import assistant_service
    monkeypatch.setattr(assistant_service, "mentioned_programs", lambda *_: pytest.fail("不該進到報名限制"))
    assert agent.rule_answer(SimpleNamespace(role="student"), question) is None


def test_transcript_without_table_lines_keeps_no_name_or_number():
    student = SimpleNamespace(display_name="王小明", username="111000001", student_profile=SimpleNamespace(student_no="111000001"))
    words = [word("姓名：陳大文"), word("學號：", 0, 40), word("111999999", 70, 40), word("會計學 3 80", 0, 80)]
    sealed = names.seal_identity({"document_type": "transcript", "identity_words": [words], "raw_text": "姓名：陳大文\n學號：111999999\n會計學 3 80",
                                  "ocr_evidence": [{"words": words}]}, student)
    assert sealed["name_check"] == "mismatch"
    assert "陳大文" not in str(sealed) and "111999999" not in str(sealed) and "會計學" in sealed["raw_text"]


def test_number_with_letters_is_unclear_not_someone_else():
    student = SimpleNamespace(display_name="王小明", username="u", student_profile=SimpleNamespace(student_no="111534501"))
    assert names.compare_transcript([word("姓名：王小明"), word("學號：111S34S01", 0, 40)], student) == "match"


def test_cumulative_average_is_not_credits_and_integers_work():
    row = lambda *texts: [word(t, i * 80) for i, t in enumerate(texts)]  # noqa: E731
    assert ocr_pipeline.printed_cumulative_credits(row("累計學分", "48.0", "累計平均", "82.5")) == 48
    assert ocr_pipeline.printed_cumulative_credits(row("累計學分", "48")) == 48
    waived = [{"credits": 45, "score": 80}, {"credits": 3, "score": None}]
    assert "沒有讀到分數" in ocr_pipeline.missing_credit_warning(48, waived)
    assert "漏讀" in ocr_pipeline.missing_credit_warning(60, waived)


def test_feelings_in_other_words_are_allowed_but_invented_ones_are_not():
    facts, answers = [{"text": "幹部：系學會活動長"}], {"q": "跟組員分工，學到怎麼溝通"}
    assert unsupported_sentences("我是系學會的一員。", facts, answers) == []
    assert unsupported_sentences("分工之後，我學會溝通。", facts, answers) == []
    assert unsupported_sentences("我學會快速判斷問題。", facts, answers)
