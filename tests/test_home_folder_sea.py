"""公開首頁第一幕的資料夾海：任何寬度、任何滑鼠位置，資料夾都不能疊在一起（2026-11-30 使用者：又連在一起了）。

用真的瀏覽器畫出首頁，量每一個資料夾（含上緣頁籤）在畫面上的位置；兩排之間有重疊就失敗。
電腦上沒有瀏覽器時略過。資料僅為合成資料。
"""
import pytest

from app import create_app
from app.extensions import db
from tests.mobile_browser import browser, open_page  # noqa: F401

SIZES = [(375, 812), (768, 1024), (1280, 800), (1366, 640), (1920, 1080)]

MEASURE = """() => {
  const boxes = [...document.querySelectorAll('.film__seafolder')].map(el => {
    const r = el.getBoundingClientRect();
    const tab = r.height * 0.11;  // 上緣頁籤
    return {x: r.left, y: r.top - tab, w: r.width, h: r.height + tab, z: el.style.transform};
  }).filter(b => b.w > 4 && b.y + b.h > 0 && b.y < innerHeight && b.x + b.w > 0 && b.x < innerWidth);
  let worst = 0, pair = null;
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
    const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (ox > 1 && oy > 1 && ox * oy > worst) { worst = ox * oy; pair = [a.z, b.z, Math.round(ox), Math.round(oy)]; }
  }
  return {count: boxes.length, worst: Math.round(worst), pair};
}"""


@pytest.fixture(scope="module")
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        yield app.test_client()


@pytest.mark.parametrize("width,height", SIZES)
def test_folders_never_overlap(browser, client, width, height):  # noqa: F811
    with open_page(browser, client, "/", width=width, height=height, reduced_motion="no-preference") as page:
        page.wait_for_timeout(400)
        for mx, my in ((0.5, 0.5), (0.5, 1.0), (0.0, 0.0), (1.0, 1.0)):  # 滑鼠在中間、最下、左上、右下
            page.mouse.move(width * mx - (1 if mx else 0), height * my - (1 if my else 0))
            page.wait_for_timeout(80)
            result = page.evaluate(MEASURE)
            assert result["count"] >= 20, result
            assert result["worst"] == 0, f"{width}x{height} 滑鼠({mx},{my}) 資料夾重疊：{result['pair']}"
