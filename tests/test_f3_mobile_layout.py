"""12-02 走查清單第 15、43 項：手機鍵盤不被底部列擋住、iPhone 輸入框字級與可視高度（僅為測試資料）。"""
from pathlib import Path

from tests.test_cloud_storage_routes import login
from tests.test_student_sidebar_v3 import _app, _html

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css"
JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"


def test_student_pages_load_keyboard_safe_files_and_viewport_fit(tmp_path):
    html = _html(login(_app(tmp_path)))
    assert "css/student-keyboard-safe.css" in html and "js/student-keyboard-safe.js" in html
    assert 'content="width=device-width, initial-scale=1, viewport-fit=cover"' in html


def test_keyboard_safe_rules_hide_bottom_bar_and_pad_scrolling():
    css = (CSS / "student-keyboard-safe.css").read_text(encoding="utf-8")
    assert "scroll-padding-bottom" in css and "[data-kb-open] .v3-tabbar" in css
    js = (JS / "student-keyboard-safe.js").read_text(encoding="utf-8")
    assert "focusin" in js and "data-kb-open" in js
    assert "components.js" not in js


def test_dvh_only_on_three_places_with_vh_fallback():
    design = (CSS / "design-system.css").read_text(encoding="utf-8")
    assert ".welcome { min-height: 100vh; min-height: 100dvh;" in design
    assert "calc(100vh - 2.5rem)); height: min(620px, calc(100dvh - 2.5rem))" in design
    pop = (CSS / "notification-pop.css").read_text(encoding="utf-8")
    assert ".notif-pop { max-height: calc(100vh - 160px); max-height: calc(100dvh - 160px); }" in pop
    assert pop.count("100dvh") == 1  # design-system.css 原本就有其他 dvh，只檢查這三處


def test_resume_inputs_are_16px_on_screen_only():
    css = (CSS / "student-resume-input16.css").read_text(encoding="utf-8")
    assert "@media screen and (max-width: 899.98px)" in css and "font-size: 16px !important" in css
    assert "@media print" not in css
    template = (Path(__file__).resolve().parents[1] / "app" / "templates" / "student_internship_resume.html").read_text(encoding="utf-8")
    assert "css/student-resume-input16.css" in template
