"""本機免費 AI 找指定表件（2026-12-14 使用者）。AI 是假的；學校與簡章僅為測試資料。"""
from types import SimpleNamespace

from app.services import admission_forms_agent as forms
from app.services import admission_forms_reader as reader

PAGES = ["測試科技大學 二技進修部 招生簡章",
         "書面審查資料(選繳):(一)自傳(附表三)。(二)師長推薦函請老師上傳。\n成績計算方式 書面審查 100%",
         "附表一\n考生切結書\n本人切結以上資料屬實 簽名",
         "附表三\n測試科技大學二技進修部單獨招生 個人自傳\n姓名：      報名編號：",
         "附表四\n退費申請表\n姓名："]
PROGRAMS = [SimpleNamespace(school_name="測試科技大學", department_name=name, program_code="X", admission_category="進修部單獨招生")
            for name in ("資訊管理系", "企業管理系")]


def test_only_review_forms_are_candidates_and_uploaded_letters_are_not():
    assert [(row["name"], row["appendix"], row["start"], row["rule"]) for row in reader.candidates(PAGES)] == [("個人自傳", "附表三", 4, 2)]


def test_optional_wording_in_the_brochure_beats_the_ai():
    asked = []

    def generate(prompt, schema):
        asked.append(prompt)
        return {"answers": [{"number": 1, "kind": "備審要交的表", "required": True}]}
    raw = reader.read(PROGRAMS, PAGES, generate)
    form, reason = forms.check_form(raw[0], PAGES, PROGRAMS)

    assert reason is None and form["printed"] == (4, 4) and form["applies_to"] == [1, 2]
    assert form["is_required"] is False         # 簡章寫選繳
    assert "切結書" not in asked[0] and len(asked[0]) < 3000


def test_a_form_the_ai_rejects_is_kept_with_a_warning_when_its_name_is_clear():
    raw = reader.read(PROGRAMS, PAGES, lambda prompt, schema: {"answers": [{"number": 1, "kind": "不是要填的表", "required": False}]})
    assert "請人工看簡章" in raw[0]["note"]


def test_no_candidate_means_the_ai_is_not_asked():
    assert reader.read(PROGRAMS, PAGES[:3], lambda *args: 1 / 0) == []


def test_a_recheck_form_that_mentions_review_data_is_not_a_review_form():
    """2026-12-14 實測：開南的複查申請表欄位有「書面審查資料」、文化寫「經歷表現」，都被當成要交的表。"""
    pages = PAGES[:3] + ["附件五：複查成績申請表\n測試科技大學\n書面審查資料\n複查費", "自傳需含生長史以及其他經歷表現等"]
    assert reader.candidates(pages) == []


def test_brackets_in_a_form_name_stay_in_pairs():
    pages = [PAGES[0], "(四)自傳(含履歷)【附錄二】。", "【附錄二】自傳(含履歷)\n姓名"]
    assert [row["name"] for row in reader.candidates(pages)] == ["自傳(含履歷)"]
