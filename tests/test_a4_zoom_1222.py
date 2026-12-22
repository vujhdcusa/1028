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
