"""導師自傳「建議」模式選字浮動工具列：拖曳選字不再抖動、按鈕深淺模式對比至少 4.5:1、不蓋住選取的字（2026-12-02 使用者截圖回報）。僅為測試資料。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "app/templates/teacher_autobiography_edit.html"


def _html():
    return TEMPLATE.read_text(encoding="utf-8")


def _script():
    html = _html()
    start = html.index('var popover = document.getElementById("text-popover")')
    return html[start:html.index("</script>", start)]


def test_popover_waits_until_pointer_released():
    """根本原因：拖曳中每次 selectionchange 都把工具列放到滑鼠底下，選取被延伸進工具列 → 隱藏 → 又出現。"""
    js = _script()
    assert js.count('addEventListener("selectionchange"') == 1  # 只綁一次
    handler = js[js.index('addEventListener("selectionchange"'):]
    handler = handler[:handler.index("});")]
    assert "if (pointerSelecting) return;" in handler  # 拖曳中不動工具列
    assert 'addEventListener("pointerdown"' in js and 'addEventListener("pointerup", endPointerSelect)' in js
    assert 'addEventListener("pointercancel", endPointerSelect)' in js
    assert "clearTimeout(popoverTimer)" in js  # 連續觸發只定位一次
    # 按工具列按鈕不要把選取清掉
    assert 'popover.addEventListener("mousedown", function (e) { e.preventDefault(); });' in js


def test_popover_is_placed_above_or_below_selection_not_over_it():
    js = _script()
    assert "rect.top - 44" not in js  # 舊算法：工具列有 150px 高，只往上移 44px 會蓋住字
    assert "var top = rect.top - h - gap;" in js
    assert "if (top < minTop) top = rect.bottom + gap;" in js
    assert "Math.min(left, vw - w - gap)" in js  # 窄螢幕不超出右邊
    html = _html()
    style = html[html.index("#text-popover {"):html.index("</style>", html.index("#text-popover {"))]
    assert "flex-direction: row" in style and "user-select: none" in style


def _luminance(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _vars(block):
    return dict(re.findall(r"--bio-pop-([a-z-]+):\s*(#[0-9a-fA-F]{6})", block))


def test_popover_button_colors_meet_contrast_in_both_themes():
    html = _html()
    light_start = html.index("#text-popover {")
    dark_start = html.index('html[data-theme="dark"] #text-popover {')
    light = _vars(html[light_start:html.index("}", light_start)])
    dark = _vars(html[dark_start:html.index("}", dark_start)])
    for theme in (light, dark):
        assert set(theme) >= {"suggest-bg", "suggest-fg", "ai-bg", "ai-fg", "comment-bg", "comment-fg"}
        for name in ("suggest", "ai", "comment"):
            assert _contrast(theme[name + "-fg"], theme[name + "-bg"]) >= 4.5, name
    # 按鈕真的用這些變數，不再寫死 var(--theme, #3b5998) 配深色字
    assert "var(--theme, #3b5998)" not in html
    for btn in ("suggest", "ai-rewrite", "comment"):
        assert f"#text-popover #popover-btn-{btn} {{" in html


def test_comment_button_targets_visible_textarea():
    js = _script()
    block = js[js.index('getElementById("popover-btn-comment")'):]
    block = block[:1200]
    assert "getClientRects().length > 0" in block
    assert 'closest("details")' in block and "foldBox.open = true" in block  # 收在摺疊區的先展開
