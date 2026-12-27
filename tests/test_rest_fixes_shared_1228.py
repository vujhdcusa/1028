"""12-28 大測試（共用樣式組）：E-02 展開字、E-03 登出固定在選單底、E-04 Aa 鈕、E-06 問號、E-07 登入卡小字、E-11 下一步按鈕。合成假資料，僅為測試資料。"""
import re

import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app
from tests.test_staff_shell import login as staff_login, shell_app

ACCOUNTS = [{"role": role, "label": label, "username": f"demo{i:02d}", "password": "pw", "name": "合成帳號", "note": "僅為測試資料"}
            for i, (role, label) in enumerate([("student", "學生")] * 4 + [("teacher", "導師")] * 4 + [("staff", "科辦主任"), ("staff", "科辦")])]
CONTRAST = """selector => {
  const parse = s => s.match(/[\\d.]+/g).map(Number);
  const lum = c => { const a = c.slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * a[0] + .7152 * a[1] + .0722 * a[2]; };
  return Math.min(...[...document.querySelectorAll(selector)].map(el => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); layers.push(c); if (c.length < 4) break; }
    let bg = [255, 255, 255];
    while (layers.length) { const c = layers.pop(), a = c.length < 4 ? 1 : c[3]; bg = bg.map((v, i) => v * (1 - a) + c[i] * a); }
    const x = lum(parse(getComputedStyle(el).color)), y = lum(bg);
    return (Math.max(x, y) + .05) / (Math.min(x, y) + .05);
  }));
}"""


@pytest.mark.parametrize("width", [375, 768])
def test_e02_expand_hint_stays_on_one_line(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=width) as page:
        box = page.evaluate("""() => {
          document.querySelector('main').insertAdjacentHTML('beforeend', '<details class="target-program"><summary class="target-program__summary target-row"><span>合成科技大學很長的校名與系名（僅為測試資料）</span><span>說明說明說明說明說明說明說明說明</span><span class="target-program__hint">展開 ↓</span></summary></details>');
          const e = document.querySelector('.target-program__hint'), r = e.getBoundingClientRect();
          return [r.width, r.height, parseFloat(getComputedStyle(e).lineHeight) || 24];
        }""")
        assert box[0] >= 40 and box[1] < box[2] * 1.6, box


@pytest.mark.parametrize("username,path", [("st-teacher", "/teacher/dashboard"), ("st-chief", "/staff/dashboard"), ("st-admin", "/admin/dashboard")])
@pytest.mark.parametrize("width,height", [(1366, 500), (375, 560)])
def test_e03_e04_font_button_opens_menu_and_logout_is_visible(browser, username, path, width, height):
    client = staff_login(shell_app().test_client(), username)
    with open_page(browser, client, path, width=width, height=height) as page:
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("[data-font-open]")
        page.wait_for_timeout(400)
        state = page.evaluate("""() => {
          const panel = document.getElementById('account-menu-panel'), out = panel.querySelector('.account-menu__item--out'), r = out.getBoundingClientRect();
          const form = out.closest('form').getBoundingClientRect(), box = panel.getBoundingClientRect();
          return {open: !panel.hidden, scrolls: panel.scrollHeight > panel.clientHeight, hit: out.contains(document.elementFromPoint(r.left + 20, r.top + r.height / 2)),
                  gap: box.bottom - form.bottom, focus: document.activeElement.getAttribute('aria-label')};
        }""")
        assert state["open"] and state["scrolls"] and state["hit"], state
        assert state["gap"] <= 2, state  # 登出下面不能再露出別的項目
        assert state["focus"] == "字體大小"
        before = page.evaluate("getComputedStyle(document.documentElement).fontSize")
        page.keyboard.press("ArrowRight")
        assert page.evaluate("getComputedStyle(document.documentElement).fontSize") != before
        page.keyboard.press("Escape")
        assert page.evaluate("document.getElementById('account-menu-panel').hidden")


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [375, 768, 1366])
def test_e06_e07_login_cards_readable(browser, tmp_path, width, theme):
    client = make_app(tmp_path, DEMO_ACCOUNTS=ACCOUNTS).test_client()
    with open_page(browser, client, "/login", width=width, height=768, storage={"ui-theme": theme}) as page:
        cards = page.evaluate("""() => ({
          sizes: [...document.querySelectorAll('.demo-login__role, .demo-login__who small, .demo-login__cred')].map(e => parseFloat(getComputedStyle(e).fontSize)),
          heights: [...document.querySelectorAll('.demo-login__account')].map(e => e.getBoundingClientRect().height),
          bottom: Math.max(...[...document.querySelectorAll('.demo-login__account')].map(e => e.getBoundingClientRect().bottom)),
          over: document.documentElement.scrollWidth - innerWidth})""")
        assert min(cards["sizes"]) >= 14 and cards["over"] <= 0
        assert max(cards["heights"]) <= 150, cards["heights"]  # 768 寬原本姓名欄剩 31px，一張卡高 240px
        if width == 1366:
            assert cards["bottom"] <= 768, cards["bottom"]
        for selector in (".auth__side .info-tip__btn", ".demo-login__role", ".demo-login__who small", ".demo-login__cred"):
            if page.query_selector(selector):
                assert page.evaluate(CONTRAST, selector) >= 4.5, selector


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_e11_next_step_is_a_solid_button(browser, tmp_path, theme):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=1366, height=768, storage={"ui-theme": theme}) as page:
        color, bottom = page.evaluate("""() => { const e = document.querySelector('.guide-next .next-card__text');
          return [getComputedStyle(e).backgroundColor, e.getBoundingClientRect().bottom]; }""")
        assert color != "rgba(0, 0, 0, 0)" and bottom < 768
        assert page.evaluate(CONTRAST, ".guide-next .next-card__text") >= 4.5


def test_e11_zero_pending_is_not_shown(tmp_path):
    html = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    stats = html.split('class="today__stats"', 1)[1].split("</p>", 1)[0]
    count = re.search(r"待確認 <b>(\d+)</b>", stats)
    assert count is None or int(count.group(1)) > 0
