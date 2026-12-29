"""頂端列固定與導師專心模式（12-02 使用者）。
1. 頂端列往下滑會不見：body 的 overflow-x: hidden 讓 position: sticky 失效，改用 clip。
2. 導師看學生自傳、履歷時收起頂端列，留「退出」鈕；其他頁不出現。
這裡只檢查樣式檔、模板和腳本的寫法；實際畫面在測試站用手機與電腦寬度看過。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"
STAFF_CSS = (ROOT / "static" / "css" / "student-v2" / "staff.css").read_text(encoding="utf-8")
SHELL_CSS = (ROOT / "static" / "css" / "staff-shell.css").read_text(encoding="utf-8")
SHELL_HTML = (ROOT / "templates" / "partials" / "staff_shell.html").read_text(encoding="utf-8")
SHELL_JS = (ROOT / "static" / "js" / "staff-shell.js").read_text(encoding="utf-8")


def test_body_overflow_uses_clip_so_sticky_topbar_works():
    block = STAFF_CSS.split("@supports (overflow: clip)", 1)[1][:200]
    assert "html[data-staff-ui] body" in block and "overflow-x: clip !important" in block
    assert "position: sticky" in SHELL_CSS.split("\n.topbar {", 1)[1].split("}", 1)[0]


def test_focus_bar_only_on_teacher_autobiography_and_resume_pages():
    mapping = SHELL_HTML.split("{% set focus_kind = {", 1)[1].split("}", 1)[0]
    assert '"teacher.autobiography_edit": "自傳"' in mapping
    assert '"teacher.portfolio_preview": "自傳"' in mapping
    assert '"teacher.internship_resume_view": "履歷"' in mapping
    assert mapping.count("teacher.") == 3  # 其他頁（工作台、名單、學生頁）不進專心模式
    assert 'if user.role == "teacher" else none' in SHELL_HTML
    bar = SHELL_HTML.split("data-focus-bar", 1)[1].split("</nav>", 1)[0]
    assert "url_for('teacher.student_detail', student_id=request.view_args.student_id)" in bar  # 退出回學生頁
    assert "退出{{ focus_kind }}" in bar and "data-focus-menu" in bar
    assert SHELL_HTML.index("data-focus-bar") < SHELL_HTML.index('<header class="topbar"')


def test_focus_mode_hides_topbar_until_teacher_asks_for_it():
    assert "html:has([data-focus-bar]):not([data-focus-menu]) .topbar { display: none; }" in SHELL_CSS
    assert 'toggleAttribute("data-focus-menu"' in SHELL_JS and "收起選單列" in SHELL_JS
