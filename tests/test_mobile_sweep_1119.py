"""手機版說明按鈕應有足夠觸控範圍。"""
from pathlib import Path


def test_info_tip_touch_target_is_at_least_44_pixels():
    css = (Path(__file__).resolve().parents[1] / 'app/static/css/student-v2/shell.css').read_text(encoding='utf-8')
    rule = css.split('.info-tip__btn {', 1)[1].split('}', 1)[0]
    assert 'min-width: 44px' in rule
    assert 'min-height: 44px' in rule
