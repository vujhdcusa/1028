"""12-28 複評前修的兩個全站版面問題（資料僅為合成資料，不連線）：
1. 往下捲時，內容的字從頂端列後面透出來、字疊字 → 頂端列後面要有不透明的底。
2. 右下角浮動鈕蓋住頁面上的按鈕 → 窄一點的電腦寬度縮成小方鈕（＋ 和「檔案」兩個字），頁尾留空間；
   校系篩選卡右邊留一欄，「搜尋」「清除篩選」不會被壓住；打開選單時先藏起導覽提示泡泡。
"""
import re
from pathlib import Path

import pytest

from tests.mobile_browser import browser, open_page, scroll_down  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login
from tests.test_student_sidebar_v3 import _app

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css"

BACKING = """() => {
  const bar = document.querySelector('.topbar'), s = getComputedStyle(bar, '::before'), r = bar.getBoundingClientRect();
  return {content: s.content, position: s.position, z: s.zIndex, color: s.backgroundColor, events: s.pointerEvents,
          top: r.top + parseFloat(s.top), bottom: r.bottom - parseFloat(s.bottom),
          left: r.left + parseFloat(s.left), right: r.right - parseFloat(s.right), barBottom: r.bottom, width: innerWidth,
          docWidth: document.documentElement.scrollWidth};
}"""


def _block(css, selector):
    start = css.index(selector + " {")
    return css[start:css.index("}", start)]


@pytest.mark.parametrize("name, selector", [
    ("staff-topbar-fade.css", 'html[data-staff-ui]:not([data-layout="v3"]) .topbar::before'),
    ("layout-v3/student-sidebar.css", 'html[data-staff-ui][data-layout="v3"] .topbar::before'),
])
def test_topbar_backing_is_opaque_in_both_themes(name, selector):
    css = (CSS / name).read_text(encoding="utf-8")
    light = _block(css, selector)
    dark = _block(css, selector.replace("html[", 'html[data-theme="dark"][', 1))
    for block in (light, dark):
        layers = block[block.index("background:"):].split(";")[0]
        assert re.search(r",\s*var\(--surface, #[0-9a-f]{6}\)$", layers)   # 最底下一層是和頁面同色的實心底
        assert "color-mix" not in block
    assert "position: absolute" in light and "z-index: -1" in light and "pointer-events: none" in light
    assert "backdrop-filter" not in light             # 不再靠模糊，模糊關掉時字一樣不會透出來


def test_staff_pages_leave_room_for_the_floating_button_and_anchor_jumps():
    css = (CSS / "staff-shell.css").read_text(encoding="utf-8")
    bottom = re.search(r'html\[data-staff-ui\]:not\(\[data-layout="v3"\]\) body main#main-content \{ padding-bottom: (\d+)px; \}', css)
    assert bottom and int(bottom.group(1)) >= 96      # 小幫手鈕最高到離底 76px（手機 52 + 24）
    assert re.search(r":where\(html\[data-staff-ui\]\) :where\(main \[id\], main :target\) \{ scroll-margin-top: calc\(", css)


@pytest.mark.parametrize("width", [375, 1203])
def test_student_topbar_has_solid_backing_when_scrolled(browser, tmp_path, width):
    client = login(_app(tmp_path, grade=2))
    with open_page(browser, client, "/student/dashboard", width=width, height=800) as page:
        scroll_down(page)
        got = page.evaluate(BACKING)
        assert got["content"] != "none" and got["position"] == "absolute" and got["z"] == "-1" and got["events"] == "none", got
        alpha = re.match(r"rgba?\((.*)\)", got["color"]).group(1).split(",")
        assert len(alpha) == 3 or float(alpha[3]) == 1, got           # 底色不透明
        assert got["top"] <= 0 and got["left"] <= (0 if width < 901 else 281), got   # 從畫面最上緣蓋起
        assert got["right"] >= got["width"] - 1 and got["docWidth"] <= got["width"], got   # 蓋到右邊，且不撐出橫向捲軸
        assert 0 < got["bottom"] - got["barBottom"] <= 20, got        # 只比頂端列多一小段淡出，不蓋內容
        margin = page.evaluate("""() => { const el = document.createElement('h2'); el.id = 'jump-probe';
            document.querySelector('main').append(el); return parseFloat(getComputedStyle(el).scrollMarginTop); }""")
        assert margin >= got["barBottom"], (margin, got)             # 頁內跳轉時標題不會躲到頂端列後面


def test_my_files_button_shrinks_on_narrow_desktop_and_keeps_label_on_wide(browser, tmp_path):
    client = login(_app(tmp_path, grade=2))
    box = "(() => { const r = document.querySelector('.v3-files').getBoundingClientRect(); return [r.width, innerWidth - r.right, innerHeight - r.bottom]; })()"
    with open_page(browser, client, "/student/dashboard", width=1203, height=800) as page:
        page.wait_for_timeout(300)
        page.mouse.move(400, 300)
        width, right, bottom = page.evaluate(box)
        assert width <= 52 and right < 40 and bottom < 40, (width, right, bottom)   # 小方鈕，仍在右下角
        label = "getComputedStyle(document.querySelector('.v3-files__face'), '::after')"
        assert page.evaluate(label + ".content") == '"檔案"'            # 不是只有一個＋，看得出是檔案
        assert page.evaluate(label + ".position") == "static" and page.evaluate("parseFloat(" + label + ".fontSize)") >= 12
        # 校系篩選卡右邊留一欄給兩顆浮動鈕（實際頁面上卡片右緣離畫面 20px，浮動鈕那一欄從離畫面 64px 開始）
        gutter = "(() => { const card = document.createElement('form'); card.className = 'target-filter'; document.querySelector('main').append(card); const v = parseFloat(getComputedStyle(card).paddingRight); card.remove(); return v; })()"
        assert page.evaluate(gutter) >= 56
        assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom)") >= 140
        page.focus(".v3-files")
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Tab")                                    # 鍵盤選到時展開文字
        assert page.evaluate(box)[0] > 100
        page.evaluate("document.body.insertAdjacentHTML('beforeend', '<div class=\"tour-invite\">提示</div>')")
        shown = "getComputedStyle(document.querySelector('.tour-invite')).visibility"
        assert page.evaluate(shown) == "visible"
        page.click(".v3-files")
        assert page.is_visible("#v3-bubbles") and page.evaluate(box)[0] > 100
        assert page.evaluate(shown) == "hidden"                       # 選單開著時提示泡泡不蓋住選單
        page.keyboard.press("Escape")
        page.wait_for_function("document.querySelector('.v3-files').getAttribute('aria-expanded') === 'false'")
        assert page.evaluate(shown) == "visible"                      # 選單關掉泡泡就回來
    with open_page(browser, client, "/student/dashboard", width=1920, height=900) as page:
        page.wait_for_timeout(300)
        page.mouse.move(400, 300)
        assert page.evaluate(box)[0] > 100                            # 寬螢幕維持「＋ 我的檔案」
        assert page.evaluate("getComputedStyle(document.querySelector('.v3-files__face'), '::after').content") == "none"
        assert page.evaluate(gutter) < 30                             # 寬螢幕篩選卡不多留
