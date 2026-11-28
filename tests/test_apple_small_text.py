"""任何字都不小於 11px（蘋果規範 #11）。資料僅為合成資料。
例外：實習履歷 A4 預覽是紙本縮圖；公開首頁動畫裡飛起來的小檔案是裝飾（首頁是視覺基準，不放大）。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_apple_contrast import inject
from tests.test_cloud_storage_routes import login, make_app

SMALL = """() => [...document.querySelectorAll('body *')]
  .filter(e => !e.closest('svg, .visually-hidden, .bg-squares, .brand__mark, [hidden], .film__file')
    && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())
    && e.checkVisibility({checkVisibilityCSS: true}) && e.getBoundingClientRect().width > 1
    && parseFloat(getComputedStyle(e).fontSize) < 10.99)
  .map(e => e.tagName + '.' + String(e.className).slice(0, 30) + ' ' + e.textContent.trim().slice(0, 8) + ' ' + getComputedStyle(e).fontSize)
  .slice(0, 8)"""

# 展示資料裡才會出現的元件，這裡放一份一樣的標記
PARTS = {
    "/student/dashboard": ('<div class="desk"><button class="dsheet"><span class="dsheet__face">'
                           '<span class="dsheet__kind">競賽</span></span></button></div>'
                           '<p class="small">說明<span><small>小字<a href="#">連結</a></small></span></p>'
                           '<span class="tag tag--info">標籤</span>'),
    "/student/schedule": ('<span class="smonth__next-date"><small class="smonth__year">2026</small><small>12 月</small>9</span>'
                          '<span class="smonth__agenda-date"><small class="smonth__year">2026</small></span>'
                          '<a class="smonth__chip is-past" href="#">技優簡章</a>'),
    "/student/portfolio/new": '<label class="field">名稱 <small>說明</small></label><span class="gd-mini"><i>3/4</i></span>',
}


@pytest.mark.parametrize("storage", [{}, {"ui-fs": "14"}])
@pytest.mark.parametrize("width", [320, 768, 1280])
@pytest.mark.parametrize("path", list(PARTS))
def test_student_pages(browser, tmp_path, path, width, storage):
    client = login(make_app(tmp_path))
    with open_page(browser, client, path, width=width, storage=storage) as page:
        inject(page, PARTS[path])
        assert page.evaluate(SMALL) == []


@pytest.mark.parametrize("width", [320, 600, 1280])
def test_public_home(browser, tmp_path, width):
    with open_page(browser, make_app(tmp_path).test_client(), "/", width=width) as page:
        assert page.evaluate(SMALL) == []


def test_tab_bar_badge(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", storage={"ui-fs": "14"}) as page:
        size = page.evaluate("""() => { const dot = document.createElement('i'); dot.className = 'sv2-dot'; dot.textContent = '2';
          document.querySelector('.sv2-tab').appendChild(dot); return parseFloat(getComputedStyle(dot).fontSize); }""")
        assert size >= 11
        assert page.evaluate(SMALL) == []
