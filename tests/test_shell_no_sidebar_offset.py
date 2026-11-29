"""沒有側欄的頁面不能被推到右邊（11-29 使用者：「這個歡迎頁怎麼是歪的」）。

新版版面打開後，學生頁的 <html> 帶 data-staff-ui，staff-shell.css 會把 body 往右推一個側欄寬；
歡迎頁沒有側欄，內容卻一樣被推開，整頁偏右。改成頁面上真的有 #staff-sidebar 才讓出空間。
"""
import re
from pathlib import Path

from app.extensions import db
from app.models import SystemSetting
from tests.test_autobiography import app, login  # noqa: F401

CSS = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "staff-shell.css"


def _rules_with_body_padding():
    css = re.sub(r"/\*[\s\S]*?\*/", "", CSS.read_text(encoding="utf-8"))
    return [m.group(1).strip() for m in re.finditer(r"([^{}]+)\{[^{}]*padding-(?:left|right):\s*calc\(var\(--sb-w\)", css)]


def test_sidebar_space_only_when_sidebar_is_on_the_page():
    selectors = _rules_with_body_padding()
    assert selectors, "找不到讓出側欄空間的規則"
    for selector in selectors:
        assert ":has(#staff-sidebar)" in selector, selector


def test_welcome_page_has_no_sidebar_but_has_the_shell_marker(app):
    with app.app_context():
        db.session.add(SystemSetting(key="show_new_layout", value="1"))
        db.session.commit()
    client = login(app)
    page = client.get("/student/welcome?replay=1").get_data(as_text=True)
    assert 'data-staff-ui="student"' in page
    assert 'id="staff-sidebar"' not in page
