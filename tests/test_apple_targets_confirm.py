"""點擊範圍（#15）與不能還原的動作要先確認（#30）。資料僅為合成資料。"""
import re
from pathlib import Path

import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_apple_contrast import inject
from tests.test_cloud_storage_routes import login, make_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("width", [320, 375, 768])
def test_footer_privacy_link_is_tappable(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width) as page:
        box = page.locator("footer a", has_text="個人資料蒐集告知").bounding_box()
        assert box["height"] >= 43.9 and box["width"] >= 43.9, box


def test_preview_contents_links_have_a_taller_hit_area(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files") as page:
        page.evaluate("document.body.dataset.page = 'student-portfolio-view'")
        # 預覽是整張 A4 縮小顯示，手機上大約縮到四成
        inject(page, '<div style="transform:scale(.41);transform-origin:top left;margin:60px 0">'
                     '<ol class="pv-toc__list"><li><a class="pv-toc__link" href="#" id="toc">01 簡歷表</a></li></ol></div>',
               "/static/css/portfolio-view.css")
        hit = page.evaluate("""() => { const a = document.querySelector('#toc'); a.scrollIntoView({block: 'center'});
          const r = a.getBoundingClientRect(), x = r.left + 4, mid = (r.top + r.bottom) / 2;
          return [-13.5, 13.5].every(d => document.elementFromPoint(x, mid + d) === a); }""")
        assert hit, "上下至少合計 28px 點得到"


def test_reset_calendar_address_asks_first(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/schedule") as page:
        asked = []
        page.on("dialog", lambda dialog: (asked.append(dialog.message), dialog.dismiss()))
        form = page.locator("form[action$='calendar/reset']")
        form.evaluate("f => { for (let p = f; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true; }")
        form.locator("button").evaluate("b => b.click()")
        assert asked and "舊網址" in asked[0], asked


def test_every_calendar_delete_form_asks_first():
    templates = [ROOT / "app/templates/student_schedule.html", ROOT / "app/templates/partials/schedule_month.html"]
    forms = [tag for path in templates for tag in re.findall(
        r"<form[^\n]*(?:calendar_event_delete|calendar_delete|calendar_reset)[^\n]*>", path.read_text(encoding="utf-8"))]
    assert len(forms) >= 3
    assert [f for f in forms if "data-confirm" not in f] == []
