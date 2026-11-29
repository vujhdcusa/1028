"""巡檢腳本的「小按鈕」只算真的點得到、而且點擊範圍不到 40px 的元件（2026-11-30）。

專五實習履歷手機版量到 51 個，其中 33 個在鎖住（inert）的紙本預覽裡、18 個是整列 48px 可點的勾選框，
都不是使用者會按到的小按鈕。需要 Playwright 與 Chromium；沒裝就略過。
"""
import importlib.util
import os
from pathlib import Path

import pytest

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
sync_api = pytest.importorskip("playwright.sync_api")
pytest.importorskip("PIL")

SCRIPT = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "ui-tester" / "scripts" / "ui_audit.py"

PAGE = """<style>
body { margin: 0; font: 16px sans-serif }
input, button, select { margin: 0; padding: 0; height: 20px }
.row { display: flex; align-items: center; width: 200px; height: 48px }
.thin { display: block; width: 200px; height: 20px }
</style>
<div inert><input value="鎖住預覽裡的字"><button>鎖住的鈕</button></div>
<label class="row"><input type="checkbox" checked> 整列四十八</label>
<label class="row" for="far">分開寫的標籤</label><input type="radio" id="far">
<label class="thin"><input type="checkbox" id="small"> 標籤也太矮</label>
<button id="tiny">太小的鈕</button>
"""


def _measure():
    spec = importlib.util.spec_from_file_location("ui_audit_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # 沒下載瀏覽器的電腦
            pytest.skip(f"沒有 Chromium：{exc}")
        page = browser.new_page(viewport={"width": 375, "height": 812})
        page.set_content(PAGE)
        result = page.evaluate(module.MEASURE_JS)
        browser.close()
    return result


def test_small_targets_skip_inert_and_use_label_as_hit_area():
    # 只剩兩個真的太小：矮標籤裡的勾選框、小按鈕
    assert _measure()["smallTargets"] == 2
