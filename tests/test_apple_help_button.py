"""「?」說明按鈕和標題排在同一行，不要自己佔一行（HIG11）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app


@pytest.mark.parametrize("width", [375, 1280])
def test_files_page_help_button_sits_in_the_title(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width) as page:
        assert page.locator(".band h1 .info-tip__btn").count() == 1
        assert page.locator(".info-tip__row").count() == 0
        h1 = page.locator(".band h1").bounding_box()
        button = page.locator(".band h1 .info-tip__btn").bounding_box()
        assert h1["y"] - 1 <= button["y"] + button["height"] / 2 <= h1["y"] + h1["height"] + 1
        page.locator(".band h1 .info-tip__btn").click()
        assert page.locator("dialog.info-tip-dialog[open]").inner_text().find("上傳過的所有原始檔案") >= 0


@pytest.mark.parametrize("path", ["/notifications", "/account/password"])
def test_no_page_leaves_the_help_button_alone_on_a_line(browser, tmp_path, path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, path) as page:
        assert page.locator(".info-tip__row").count() == 0
