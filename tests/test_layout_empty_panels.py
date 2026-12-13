"""2026-12-13 全站巡檢抓到的三個版面問題，不讓它們回來。"""
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def _read(path):
    return (APP / path).read_text(encoding="utf-8")


def test_only_paragraph_in_a_panel_is_not_collected_into_the_tip():
    """「還沒有學期回顧草稿」是框裡唯一的一段話，收進「?」會剩一個空白框。"""
    js = _read("static/js/components.js")
    guard = js.index('p.parentElement.matches(".work-panel, .panel, .card") && p.parentElement.children.length === 1')
    assert js.index("main.querySelectorAll(sectionNotes)") < guard < js.index("// 往前、往上找最近的區塊標題")


def test_resume_basic_styles_load_on_the_teacher_page():
    """導師頁只載入共用樣式；寫在學生首頁專用的檔案裡老師就吃不到。"""
    assert ".resume-basic {" in _read("static/css/design-system.css")
    assert ".resume-basic" not in _read("static/css/student-v2/home-desk.css")


def test_done_brick_has_its_own_dark_background():
    """已達成的積木是反白字，底色不能等進度動畫長滿才出現。"""
    css = _read("static/css/student-v2/graduation.css")
    rule = css.split(".gb-brick--done {", 1)[1].split("}", 1)[0]
    assert "background:" in rule and "var(--accent)" in rule
