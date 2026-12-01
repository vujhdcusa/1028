"""自傳寫作輔助（2026-11-25 使用者決定先改自傳生成；合成假資料，不呼叫 AI）：
- 材料不夠時草稿留【請補：…】空格；學生送審前提醒、導師頁看得到「還有 N 處待補」。
- 套話用固定詞表比對；自傳頁每段下面用黃底列出。
- 生成規則：從最具體的一件事開始、不規定開頭公式、不准編對方課名、保留學生原句。
"""
from types import SimpleNamespace

from app import create_app
from app.services import autobiography_style as style
from app.services.autobiography_service import QUESTIONS, _demo_paragraphs


def test_count_blanks_counts_new_and_old_placeholders():
    content = {"paragraphs": [{"text": "我做了借用系統。【請補：一學期記了幾筆？】"},
                              {"text": "（請補上：為什麼想讀這個系？）"}, {"text": "沒有空格。"}]}
    assert style.count_blanks(content) == 2
    assert style.count_blanks({}) == 0


def test_cliche_hits_flag_template_sentences_only():
    text = "從小就對電腦有濃厚的興趣。我寫的借用系統，一學期記了 312 筆。這段經驗不僅讓我成長，更讓我學會負責。【請補：卡在哪？】"
    hits = style.cliche_hits(text)
    assert [h["phrase"] for h in hits] == ["從小就對", "不僅…更…"]
    assert all("312" not in h["sentence"] for h in hits)


def test_questions_ask_for_one_concrete_thing_and_keep_old_keys():
    keys = [key for key, _text, _hint in QUESTIONS]
    assert keys == ["motivation", "proud", "challenge", "future"]   # 舊回答照樣沿用
    texts = "".join(text + hint for _key, text, hint in QUESTIONS)
    assert "數字" in texts and "卡在哪裡" in texts and "不會幫你編" in texts


def test_demo_draft_leaves_blanks_instead_of_filler():
    paragraphs = _demo_paragraphs({"items": []}, {}, ())
    assert style.count_blanks(paragraphs) == len(paragraphs)
    assert all(p["text"].startswith("【請補") for p in paragraphs)


def _render_track(viewer, text):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.test_request_context():
        from flask import render_template_string
        draft = SimpleNamespace(id=1, content_json={"paragraphs": [{"text": text}]})
        program = SimpleNamespace(id=7)
        return render_template_string(
            '{% from "partials/review_track.html" import review_track with context %}{{ review_track(none, draft, program, viewer=viewer) }}',
            draft=draft, program=program, viewer=viewer, csrf_token=lambda: "x")


def test_review_track_warns_student_and_tells_teacher_how_many_blanks():
    student = _render_track("student", "我做了系統。【請補：幾筆？】【請補：卡在哪？】")
    assert 'data-bio-blanks="2"' in student and "data-confirm=" in student
    teacher = _render_track("teacher", "我做了系統。【請補：幾筆？】")
    assert "還有 <b>1</b> 處待補" in teacher
    clean = _render_track("student", "我寫的借用系統，一學期記了 312 筆。")
    # 12-02 走查第 27 項：沒有【請補】時不再提醒待補，但備審頁（next 不是 bio）仍先確認一次再送導師
    assert "data-bio-blanks" not in clean and "處【請補】沒填" not in clean and "的備審送給導師確認嗎" in clean
