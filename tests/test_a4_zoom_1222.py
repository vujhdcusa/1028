"""2026-12-22 使用者回報：自傳 A4「整頁／100%」不明顯、調不了大小、手機整組不見。
改成任何寬度都有「－ 百分比 ＋ 整頁」；窄螢幕浮在左下角。（僅為測試資料）"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app/static/js/a4-fit.js").read_text(encoding="utf-8")
HTML = (ROOT / "app/templates/student_autobiography.html").read_text(encoding="utf-8")
FOCUS = (ROOT / "app/static/css/bio-focus.css").read_text(encoding="utf-8")


def test_zoom_group_has_step_buttons_and_is_not_hidden_at_start():
    group = re.search(r'<div class="seg bio-a4-zoom"[^>]*>.*?</div>', HTML, re.S).group(0)
    assert " hidden" not in group.split(">", 1)[0]
    assert 'data-a4-step="-1"' in group and 'data-a4-step="1"' in group
    assert "data-a4-pct" in group and 'data-a4-mode-set="fit"' in group and 'data-a4-mode-set="actual"' in group
    assert 'aria-label="縮小"' in group and 'aria-label="放大"' in group


def test_script_never_hides_the_group_and_steps_between_50_and_200_percent():
    assert "seg.hidden = false" in JS and "seg.hidden = !small" not in JS
    steps = [float(v) for v in re.search(r"var STEPS = \[([^\]]+)\]", JS).group(1).split(",")]
    assert steps == sorted(steps) and steps[0] == 0.5 and steps[-1] == 2 and 1 in steps
    assert "data-a4-step" in JS and "b.disabled" in JS


def test_zoom_group_floats_at_every_width_and_old_hiding_rules_are_overridden():
    scroll = (ROOT / "app/static/css/autobiography-scroll.css").read_text(encoding="utf-8")
    assert not re.search(r"\.bio-a4-zoom\s*\{\s*display:\s*none", FOCUS)   # 手機不再整組拿掉
    block = scroll[scroll.index("html body #bio-a4-panel .f5 .f5-top .bio-a4-zoom {"):]
    head = block[:block.index("}")]
    # 舊規則在 ≥1100px 和 ≤420px 會藏掉，這裡要壓過去
    assert "display: flex !important" in head and "position: fixed" in head and "--a4-zoom-left" in head
    assert "--a4-zoom-left" in JS


def test_narrow_phone_toolbar_last_resort_steps():
    """很窄的手機：工具列全部縮完還放不下，才把「復原」「目錄」收進「⋯」；儲存、送出、退出不收。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app"
    js = (root / "static/js/bio-fusion5.js").read_text(encoding="utf-8")
    html = (root / "templates/student_autobiography.html").read_text(encoding="utf-8")
    css = (root / "static/css/autobiography-scroll.css").read_text(encoding="utf-8")
    assert '"f5-top--tightest", "f5-top--narrow-icons"' in js
    assert "[data-f5-last]" in js and "f5-more--open-right" in js
    assert html.count("data-f5-last=") == 2
    for keep in ("data-inline-save", "data-bio-exit-a4"):
        line = next(l for l in html.splitlines() if keep in l and "f5-" in l)
        assert "data-f5-last" not in line
    assert "f5-top--narrow-icons" in css and "f5-more--open-right" in css


def test_jump_button_sits_above_assistant_on_phone():
    """12-24 回報：手機上小助手圓鈕蓋住「到最底」，改疊在圓鈕上方。"""
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "app/static/css/autobiography-scroll.css").read_text(encoding="utf-8")
    assert ".f5 .f5-jump { inset-block-end: calc(80px + env(safe-area-inset-bottom)) !important; }" in css


def test_added_program_card_is_scrolled_into_view():
    """12-24 回報：加入志願序後畫面停在頁首，看不到「已加入」。"""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/static/js/target-views.js").read_text(encoding="utf-8")
    assert 'detail.scrollIntoView({block: "start", behavior: "instant"})' in js
