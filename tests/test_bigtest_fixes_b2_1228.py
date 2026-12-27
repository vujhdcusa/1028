"""12-28 大測試後的修正（B2 組）：登入 next 夾換行不再 500、導師工作台頁名、幾處小字與手機點擊區。僅為測試資料。"""
import re
from pathlib import Path

import pytest

from app.services.flow import safe_next
from tests.test_assistant import app  # noqa: F401

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css"
TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "templates"


def css(name):
    return (CSS / name).read_text(encoding="utf-8")


def rule(text, selector):
    """回傳某個選擇器每一次出現時大括號裡的內容。"""
    return re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", text)


# X-02
@pytest.mark.parametrize("value", ["/student/welcome\r\nX-Injected: 1", "/student/welcome\nX: 1",
                                   "/student/\x00welcome", "/student/wel\x7fcome", "/a\x1fb"])
def test_safe_next_drops_control_characters(value):
    assert safe_next(value) is None


def test_safe_next_keeps_normal_paths():
    assert safe_next("/student/targets/3?tab=1#top") == "/student/targets/3?tab=1#top"
    assert safe_next("  /student/welcome  ") == "/student/welcome"


def test_login_with_newline_in_next_goes_home_instead_of_500(app):  # noqa: F811
    client = app.test_client()
    response = client.post("/login?next=/student/welcome%0D%0AX-Injected:%201",
                           data={"username": "stu", "password": "pw"})
    assert response.status_code == 302
    assert "X-Injected" not in response.headers
    assert "\n" not in response.headers["Location"] and "Injected" not in response.headers["Location"]


# E-17
def test_teacher_home_title_is_the_page_name(app):  # noqa: F811
    client = app.test_client()
    client.post("/login", data={"username": "teacher", "password": "pw"})
    page = client.get("/teacher/dashboard").get_data(as_text=True)
    assert "<h1>導師工作台</h1>" in page
    heading = page[page.index('class="work-heading"'):page.index("</header>", page.index('class="work-heading"'))]
    assert "teacher" in heading  # 姓名（測試帳號的顯示名稱）移到頁名下面那一句


def test_first_todo_line_stands_out():
    first = rule(css("today-todo.css"), ".today-todo li:first-child a")
    assert first and "border: 2px solid var(--accent)" in first[0] and "background: var(--accent-soft)" in first[0]


# E-21
def test_heat_table_notes_and_mobile_tap_area():
    text = css("staff-meeting.css")
    sizes = [re.search(r"font-size:\s*([.\d]+)rem", body).group(1) for body in rule(text, ".mchart table.mchart__heat tbody th small")]
    assert sizes == [".875", ".8"]  # 桌面 14px、手機 12.8px（原本 12.8／11.2）
    # 每個選擇器最後一次出現的是手機寬度那一條
    link = rule(text, ".mchart table.mchart__heat td.mchart__cell a")[-1]
    pad = float(re.search(r"padding:\s*([.\d]+)rem", link).group(1))
    font = float(re.search(r"font-size:\s*([.\d]+)rem", rule(text, ".mchart table.mchart__heat th, .mchart table.mchart__heat td")[-1]).group(1))
    assert (pad, font) == (.85, .82)
    assert (pad * 2 + font * 1.3) * 16 >= 44  # 上下留白＋一行字高，至少 44px


# E-22
def test_class_cert_note_and_meeting_count_are_not_tiny():
    page = (TEMPLATES / "staff_credential_classes.html").read_text(encoding="utf-8")
    assert float(re.search(r"\.cert-note \{[^}]*font-size:\s*([.\d]+)rem", page).group(1)) * 16 >= 13.6
    assert "font-size: var(--fs-sm)" in rule(css("staff-meeting.css"), ".meeting-count")[0]


# E-24
def test_admin_line_chart_axis_text_is_readable():
    assert "font-size: 11px" in rule(css("admin-chart.css"), ".achart__axis")[0]  # 12-28 補：10px 在手機只有 11.4px，改 11px


# E-01
def test_private_link_gets_its_own_line_on_phones():
    text = css("staff-lists.css")
    mobile = text[text.index("@media (max-width: 640px)"):]
    assert "flex-wrap: wrap" in rule(mobile, ".list-table tr:has(.list-table__private)")[0]
    assert "flex: 1 0 100%" in rule(mobile, ".list-table .list-table__private")[0]
    assert "min-height: 44px" in rule(mobile, ".list-table__private a")[0]
