"""減少動態效果時，程式指定的平滑捲動也改成直接跳（蘋果規範 #23）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

# 呼叫「平滑捲動」後馬上讀位置：直接跳的話已經到了，播動畫的話還在原地
MOVED = """how => {
  document.querySelector('main').style.minHeight = '3000px';
  const mark = document.createElement('div'); mark.textContent = '目標'; mark.style.marginTop = '2000px';
  document.querySelector('main').appendChild(mark);
  window.scrollTo({top: 0, behavior: 'instant'});
  if (how === 'into-view') mark.scrollIntoView({block: 'center', behavior: 'smooth'});
  if (how === 'window') window.scrollTo({top: 1200, behavior: 'smooth'});
  if (how === 'element') document.scrollingElement.scrollBy({top: 1200, behavior: 'smooth'});
  return window.scrollY > 1000;
}"""


@pytest.mark.parametrize("how", ["into-view", "window", "element"])
def test_reduced_motion_jumps_instead_of_scrolling(browser, tmp_path, how):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", reduced_motion="reduce") as page:
        assert page.evaluate(MOVED, how) is True


def test_smooth_scrolling_is_kept_otherwise(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", reduced_motion="no-preference") as page:
        assert page.evaluate(MOVED, "into-view") is False
