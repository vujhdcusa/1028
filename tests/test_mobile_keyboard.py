"""手機鍵盤（2026-11-30 手感巡檢）：觸控裝置輸入框至少 16px（iPhone 不自動放大）、點空白處收鍵盤。僅為合成資料。

用的是 Chromium 模擬觸控裝置；iPhone、iPad 的 WebKit 另用 scripts/mobile_feel_audit.py 實測。
"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

TOUCH = {"has_touch": True, "is_mobile": True}
PATH = "/account/password"
FIELD = "input[name=current_password]"
SMALL = """() => [...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=range]), select, textarea')]
  .filter(e => e.getClientRects().length && parseFloat(getComputedStyle(e).fontSize) < 16)
  .map(e => (e.name || e.id) + ' ' + getComputedStyle(e).fontSize)"""
FOCUSED = f"() => document.activeElement === document.querySelector('{FIELD}')"


@pytest.fixture()
def client(tmp_path):
    return login(make_app(tmp_path))


@pytest.mark.parametrize("width", [390, 820, 1180])
def test_touch_devices_never_use_small_input_text(browser, client, width):
    with open_page(browser, client, PATH, width=width, **TOUCH) as page:
        assert page.evaluate(SMALL) == []
        assert "user-scalable" not in page.content() and "maximum-scale" not in page.content()


def test_desktop_input_text_is_unchanged(browser, client):
    with open_page(browser, client, PATH, width=1280) as page:
        assert page.evaluate(f"parseFloat(getComputedStyle(document.querySelector('{FIELD}')).fontSize)") < 16


def test_tapping_blank_space_closes_the_keyboard(browser, client):
    # 送合成事件：Chromium 真的點空白本來就會收鍵盤（iPhone 不會），合成事件才測得到我們的腳本
    with open_page(browser, client, PATH, width=390, **TOUCH) as page:
        page.focus(FIELD)
        page.evaluate("""() => { const h = document.querySelector('h1');
          for (const type of ['pointerdown', 'pointerup']) h.dispatchEvent(new PointerEvent(type, {bubbles: true, pointerType: 'touch', isPrimary: true, clientX: 40, clientY: 100})); }""")
        assert page.evaluate(FOCUSED) is False


@pytest.mark.parametrize("selector", [f"label:has({FIELD}), label[for=current_password]", FIELD])
def test_tapping_the_field_or_its_label_keeps_the_keyboard(browser, client, selector):
    with open_page(browser, client, PATH, width=390, **TOUCH) as page:
        page.focus(FIELD)
        box = page.locator(selector).first.bounding_box()
        page.touchscreen.tap(box["x"] + 6, box["y"] + 6)
        assert page.evaluate(FOCUSED) is True


@pytest.mark.parametrize("end", ["pointercancel", "drag"])
def test_scrolling_or_dragging_keeps_the_keyboard(browser, client, end):
    with open_page(browser, client, PATH, width=390, **TOUCH) as page:
        page.focus(FIELD)
        page.evaluate("""(end) => {
          const h = document.querySelector('h1');
          const send = (type, y) => h.dispatchEvent(new PointerEvent(type, {bubbles: true, pointerType: 'touch', isPrimary: true, clientX: 40, clientY: y}));
          send('pointerdown', 100);
          if (end === 'drag') send('pointerup', 180); else { send('pointercancel', 100); send('pointerup', 100); }
        }""", end)
        assert page.evaluate(FOCUSED) is True


def test_mouse_click_on_blank_space_is_left_to_the_browser(browser, client):
    with open_page(browser, client, PATH, width=1280) as page:
        page.focus(FIELD)
        page.evaluate("""() => { const h = document.querySelector('h1');
          for (const type of ['pointerdown', 'pointerup']) h.dispatchEvent(new PointerEvent(type, {bubbles: true, pointerType: 'mouse', isPrimary: true})); }""")
        assert page.evaluate(FOCUSED) is True


def test_blank_tap_closes_even_when_the_field_text_is_selected(browser, client):
    with open_page(browser, client, PATH, width=390, **TOUCH) as page:
        page.fill(FIELD, "abc123")
        page.evaluate(f"() => {{ const e = document.querySelector('{FIELD}'); e.focus(); e.type = 'text'; e.select(); }}")
        assert page.evaluate("String(getSelection())") == "abc123"
        page.evaluate("""() => { const h = document.querySelector('h1');
          for (const type of ['pointerdown', 'pointerup']) h.dispatchEvent(new PointerEvent(type, {bubbles: true, pointerType: 'touch', isPrimary: true, clientX: 40, clientY: 100})); }""")
        assert page.evaluate(FOCUSED) is False
