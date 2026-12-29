"""12-02 走查清單第 18～21、25～27 項：模板與腳本的回歸檢查（僅為測試資料）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_targets_remove_wording_is_the_same_for_all_grades():  # 第 18 項
    html = _read("templates", "student_targets.html")
    assert "移除志願" not in html and "移除目標" in html


def test_set_target_button_is_first_in_expanded_card():  # 第 19 項
    html = _read("templates", "partials", "target_explorer.html")
    detail = html[html.index('<div class="target-program__detail">'):]
    assert detail.index("target-program__actions--top") < detail.index('"採計項目" }}</h4>')  # 12-14：有總成績時標題改成「書面審查看哪些」
    assert "css/student-targets-card.css" in _read("templates", "student_targets.html")


def test_tips_say_which_brochure_year():  # 第 20 項
    html = _read("templates", "partials", "portfolio_tips.html")
    assert "學年度{% endif %}簡章這樣說" in html and "data-tips-year-note" in html


def test_empty_targets_point_to_find_school_tab():  # 第 21 項
    html = _read("templates", "student_targets.html")
    assert "從下方排行挑一所" not in html and "data-go-explore" in html


def test_resume_messages_float_and_leave_warning():  # 第 25 項
    html = _read("templates", "student_internship_resume.html")
    assert html.count("data-rz-msg") >= 2 and "js/student-resume-guard.js" in html
    js = _read("static", "js", "student-resume-guard.js")
    assert "beforeunload" in js and 'value="save"' in js


def test_enter_in_record_form_saves_draft_not_confirm():  # 第 26 項
    assert "js/student-record-enter.js" in _read("templates", "student_portfolio_form.html")
    js = _read("static", "js", "student-record-enter.js")
    assert "isComposing" in js and 'button[type="submit"]:not([name])' in js


def test_gap_page_review_button_asks_first():  # 第 27 項
    html = _read("templates", "partials", "review_track.html")
    assert '{% elif next != "bio" %} data-confirm="確定要把' in html
