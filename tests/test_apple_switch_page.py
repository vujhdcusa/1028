"""功能開關頁：方向一致、看得出開與關的差別（使用者 11-28）。資料僅為合成資料。"""
import pytest

from app.services import feature_switches
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app


def admin_client(tmp_path):
    app = make_app(tmp_path, ADMIN_TWO_FACTOR_REQUIRED=False, TWO_FACTOR_REQUIRED=False)
    client = app.test_client()
    client.post("/admin/login", data={"username": "admin_syn", "password": "pw"})
    return app, client


def switch_html(html, name):
    return html.split(f'id="switch-{name}"', 1)[1].split("</section>", 1)[0]


def test_every_switch_means_on_equals_working(tmp_path):
    """預設一般模式：「背景動畫與毛玻璃」要顯示開啟；按一下是關掉效果（打開省效能）。"""
    app, client = admin_client(tmp_path)
    block = switch_html(client.get("/admin/feature-switches").get_data(as_text=True), "perf_saver")
    assert "背景動畫與毛玻璃" in block and "省效能模式（平衡靜態版）" not in block
    assert 'aria-checked="true"' in block and "目前開啟，按一下關閉" in block
    assert 'name="enabled" value="1"' in block
    client.post("/admin/feature-switches", data={"feature": "perf_saver", "enabled": "1"})
    with app.app_context():
        assert feature_switches.is_enabled("perf_saver") is True
    html = client.get("/admin/feature-switches?saved=perf_saver").get_data(as_text=True)
    block = switch_html(html, "perf_saver")
    assert 'aria-checked="false"' in block and 'name="enabled" value="0"' in block
    assert "已關閉背景動畫與毛玻璃" in block


def test_switches_are_grouped_and_say_both_states_briefly(tmp_path):
    _, client = admin_client(tmp_path)
    html = client.get("/admin/feature-switches").get_data(as_text=True)
    assert html.index(">功能</h2>") < html.index('id="switch-e_certificate"') < html.index('id="switch-my_data_overview"') \
        < html.index(">畫面效果</h2>") < html.index('id="switch-perf_saver"')
    for name, spec in feature_switches.SWITCHES.items():
        block = switch_html(html, name)
        assert spec["on_text"] in block and spec["off_text"] in block
        assert len(spec["on_text"]) <= 34 and len(spec["off_text"]) <= 34
        assert block.count("is-current") == 1 and block.count("目前") >= 2


@pytest.mark.parametrize("width", [320, 375, 1280])
def test_name_and_switch_share_a_row(browser, tmp_path, width):
    _, client = admin_client(tmp_path)
    with open_page(browser, client, "/admin/feature-switches", width=width) as page:
        rows = page.evaluate("""() => [...document.querySelectorAll('[data-feature-switch]')].map(card => {
          const t = card.querySelector('h3').getBoundingClientRect(), s = card.querySelector('.pill-switch').getBoundingClientRect();
          return {same: s.top < t.bottom && s.bottom > t.top, right: s.left >= t.right - 1};
        })""")
        assert len(rows) == len(feature_switches.SWITCHES) and all(r == {"same": True, "right": True} for r in rows), rows
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
