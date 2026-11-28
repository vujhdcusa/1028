"""鎖住的按鈕直接寫出原因（蘋果規範 #31）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app


@pytest.mark.parametrize("width", [320, 375, 1280])
def test_home_locked_reasons_are_visible_without_tapping(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=width) as page:
        result = page.evaluate("""() => [...document.querySelectorAll('.desk-action-locked')].map(box => {
          const button = box.querySelector('button'), tip = box.querySelector('.desk-action-tip');
          const b = button.getBoundingClientRect(), t = tip.getBoundingClientRect();
          return {visible: tip.checkVisibility({checkVisibilityCSS: true}), text: tip.textContent.trim().length > 0,
                  below: t.top >= b.bottom - 1, described: button.getAttribute('aria-describedby') === tip.id};
        })""")
        assert result, "合成學生沒有資料，至少有一顆鎖住的按鈕"
        for item in result:
            assert item == {"visible": True, "text": True, "below": True, "described": True}
