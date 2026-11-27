"""相鄰按鈕至少間隔 12px（蘋果規範 #16）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_apple_contrast import inject
from tests.test_cloud_storage_routes import login, make_app

# 同一個容器裡看得到的按鈕，兩兩之間（同一列看左右、同一欄看上下）最小的距離
MIN_GAP = """selector => {
  const boxes = [...document.querySelectorAll(selector)].map(e => e.getBoundingClientRect()).filter(r => r.width > 1 && r.height > 1);
  let min = 999;
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (oy > 8 && ox <= 0) min = Math.min(min, -ox); else if (ox > 8 && oy <= 0) min = Math.min(min, -oy);
  }
  return {count: boxes.length, min: Math.round(min * 10) / 10};
}"""


def check(page, selector):
    result = page.evaluate(MIN_GAP, selector)
    assert result["count"] >= 2 and result["min"] >= 11.9, (selector, result)


@pytest.mark.parametrize("width", [320, 375, 768])
@pytest.mark.parametrize("storage", [{}, {"ui-fs": "14"}])
def test_home_buttons(browser, tmp_path, width, storage):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=width, storage=storage) as page:
        check(page, ".maker-row .button")
        check(page, ".desk-actions .button")


@pytest.mark.parametrize("width", [320, 375, 1280])
def test_file_row_actions(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width) as page:
        inject(page, '<div class="my-files"><details class="file-actions" data-sync open><summary>⋯</summary>'
                     '<div class="file-actions__body"><a class="button button--small" id="a1">修改</a>'
                     '<button class="button button--small">重新辨識</button>'
                     '<form class="inline-form"><button class="button button--small">刪除</button></form></div></details></div>')
        check(page, ".file-actions__body .button")


@pytest.mark.parametrize("width", [320, 375, 1280])
def test_workbench_stage_tabs(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width) as page:
        stages = "".join(f'<li class="wb__stage"><a href="#">{label}</a></li>' for label in ("備齊資料", "寫自傳", "預覽 A4"))
        inject(page, f'<nav class="wb__stages"><ol>{stages}</ol></nav>', "/static/css/workbench.css")
        check(page, ".wb__stage a")


@pytest.mark.parametrize("width", [320, 375])
def test_demo_login_accounts(browser, tmp_path, width):
    accounts = [{"role": "student", "label": "學生", "username": f"s{i}", "password": "pw", "name": "合成", "note": "測試"}
                for i in range(3)]
    app = make_app(tmp_path, DEMO_ACCOUNTS=accounts)
    with open_page(browser, app.test_client(), "/login", width=width) as page:
        check(page, ".demo-login__account")


def test_help_mark_next_to_a_button(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files") as page:
        inject(page, '<div><button class="button button--small" type="button">這頁怎麼用</button> '
                     '<button class="info-tip__btn" type="button">?</button></div>')
        check(page, "main > div:last-child button")
