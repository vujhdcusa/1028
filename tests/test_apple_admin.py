"""管理員後台照蘋果規範修的七項（蘋果規範現況檢查第八節）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_apple_contrast import inject
from tests.test_apple_spacing import MIN_GAP
from tests.test_cloud_storage_routes import make_app

LONG_URI = "http://127.0.0.1:5021/auth/google/callback-for-a-very-long-school-domain-example"


def admin(tmp_path):
    app = make_app(tmp_path, ADMIN_TWO_FACTOR_REQUIRED=False, TWO_FACTOR_REQUIRED=False,
                   GOOGLE_OAUTH_CLIENT_ID="cid", GOOGLE_OAUTH_CLIENT_SECRET="secret",
                   GOOGLE_LOGIN_REDIRECT_URI=LONG_URI)
    client = app.test_client()
    client.post("/admin/login", data={"username": "admin_syn", "password": "pw"})
    return client


def box(page, selector):
    return page.locator(selector).first.bounding_box()


def gap(page, selector):
    result = page.evaluate(MIN_GAP, selector)
    assert result["count"] >= 2, (selector, result)
    return result["min"]


@pytest.mark.parametrize("width", [320, 375])
def test_1_google_redirect_address_is_not_cut(browser, tmp_path, width):
    with open_page(browser, admin(tmp_path), "/admin/google-workspace", width=width) as page:
        cut = page.evaluate("""uri => { const el = [...document.querySelectorAll('main p, main li, main code')]
              .filter(e => e.textContent.includes(uri.slice(-20))).pop();
          const range = document.createRange(); range.selectNodeContents(el);
          return Math.max(...[...range.getClientRects()].map(r => r.right)) - el.closest('.work-panel').getBoundingClientRect().right; }""", LONG_URI)
        assert cut <= 0, cut


@pytest.mark.parametrize("width", [320, 375])
def test_2_account_buttons_stay_on_one_line_and_apart(browser, tmp_path, width):
    with open_page(browser, admin(tmp_path), "/admin/accounts", width=width) as page:
        heights = page.evaluate("""() => [...document.querySelectorAll('.admin-action button')]
          .filter(b => /重設密碼|停用/.test(b.textContent)).map(b => Math.round(b.getBoundingClientRect().height))""")
        assert heights and max(heights) <= 48, heights
        first = page.locator(".admin-action", has=page.locator("button", has_text="停用")).first
        assert first.evaluate("""row => { const b = [...row.querySelectorAll('button')].map(x => x.getBoundingClientRect());
          return b.length < 2 || (Math.max(b[1].left - b[0].right, b[1].top - b[0].bottom) >= 11.9); }""")


@pytest.mark.parametrize("width", [320, 375])
def test_3_heading_help_buttons_share_the_title_area(browser, tmp_path, width):
    with open_page(browser, admin(tmp_path), "/admin/ai-runs", width=width) as page:
        page.wait_for_timeout(600)
        tour, tip, title = box(page, "h1 [data-tour-heading]"), box(page, ".work-heading .info-tip__btn"), box(page, ".work-heading h1")
        assert tour["width"] < width * 0.6, "「這頁怎麼用」不能撐成整排"
        assert tip["y"] - title["y"] < 20, "問號要在標題那一列，不能掉到按鈕下面"


def test_4_decision_buttons_are_apart(browser, tmp_path):
    with open_page(browser, admin(tmp_path), "/admin/curriculum") as page:
        inject(page, '<div class="mt-1" id="decide"><form style="display:inline"><button class="button button--small">確認，畢業門檻改用這一版</button></form>'
                     '<form style="display:inline"><button class="button button--line button--small">不採用</button></form></div>')
        assert gap(page, "#decide button") >= 11.9


@pytest.mark.parametrize("width", [320, 375])
@pytest.mark.parametrize("path", ["/admin/curriculum", "/admin/google-workspace", "/admin/ai-runs"])
def test_5_title_help_buttons_do_not_touch(browser, tmp_path, path, width):
    with open_page(browser, admin(tmp_path), path, width=width) as page:
        page.wait_for_timeout(600)
        assert gap(page, ".work-heading [data-tour-heading], .work-heading .info-tip__btn") >= 11.9


@pytest.mark.parametrize("width", [375, 1280])
def test_6_ai_run_controls_are_big_and_apart(browser, tmp_path, width):
    with open_page(browser, admin(tmp_path), "/admin/ai-runs", width=width) as page:
        inject(page, '<nav class="pager"><a href="#">1</a><a href="#">2</a><a href="#">3</a></nav>')
        page.evaluate("document.querySelector('.run-filter').open = true")  # 篩選 11-30 起收成一列，展開才量
        assert gap(page, "a.pick") >= 11.9
        assert gap(page, ".work-heading__actions a") >= 11.9
        sizes = page.evaluate("""() => [...document.querySelectorAll('.range-bar__seg a, .range-bar__seg button')]
          .map(e => Math.round(e.getBoundingClientRect().height))""")
        if width < 900:
            assert sizes and min(sizes) >= 44, sizes
        narrow = page.evaluate("""() => [...document.querySelectorAll('.pager a')]
          .map(a => a.getBoundingClientRect().width).filter(w => w < 43.9)""")
        assert narrow == []


def test_7_file_picker_and_source_link_are_tappable(browser, tmp_path):
    with open_page(browser, admin(tmp_path), "/admin/accounts/batch-students") as page:
        assert box(page, "input[type=file]")["height"] >= 43.9
        inject(page, '<div class="work-panel__head"><div><h2>113 學年度</h2></div><a class="small" id="pdf" href="#">原始 PDF</a></div>')
        assert box(page, "#pdf")["height"] >= 43.9


def test_8_remaining_small_controls(browser, tmp_path):
    with open_page(browser, admin(tmp_path), "/admin/schools") as page:
        assert box(page, "input[type=file]")["height"] >= 43.9
        inject(page, '<div class="check-row" id="exports"><a class="button button--line">匯出學校（CSV）</a>'
                     '<a class="button button--line">匯出科系網址（CSV）</a><button class="button button--quiet">檢查連結</button></div>')
        assert gap(page, "#exports .button") >= 11.9
        inject(page, '<table class="data-table"><tbody><tr><td class="mono"><a href="#" id="uid">3</a></td></tr></tbody></table>')
        assert box(page, "#uid")["width"] >= 43.9
