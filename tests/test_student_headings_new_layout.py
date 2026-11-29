"""新版版面（左側欄）打開時，學生頁的標題要跟其他頁一樣：路徑在上、大標在下、靠左；手機不能左右超出。
使用者 2026-11-29 回報畢業門檻的標題跑到右邊。資料僅為測試資料。"""
from datetime import date

import pytest

from app.extensions import db
from app.models import SystemSetting, User
from app.models.user import StudentProfile
from app.services.journey_service import academic_year_of
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app


def _client(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_new_layout", value="1"))
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="TEST0001",
                                      admission_year=academic_year_of(date.today()) - 4))
        db.session.commit()
    return login(app)


BOXES = """() => {
  const visible = e => e.checkVisibility() && e.getBoundingClientRect().width > 1;
  const h1 = [...document.querySelectorAll('main h1')].find(visible);
  const crumbs = [...document.querySelectorAll('main .band__crumbs, main .g2-crumbs')].find(visible);
  const box = e => e && (r => ({left: r.left, top: r.top, bottom: r.bottom}))(e.getBoundingClientRect());
  return {h1: box(h1), crumbs: box(crumbs)};
}"""


@pytest.mark.parametrize("width", [375, 1536])
@pytest.mark.parametrize("path", ["/student/graduation-check", "/student/transfer-credit"])
def test_title_sits_below_breadcrumbs_on_the_left(browser, tmp_path, path, width):
    with open_page(browser, _client(tmp_path), path, width=width, height=800) as page:
        boxes = page.evaluate(BOXES)
    assert boxes["crumbs"] and boxes["h1"], boxes
    assert boxes["h1"]["top"] >= boxes["crumbs"]["bottom"] - 1, boxes  # 大標在路徑下面
    assert abs(boxes["h1"]["left"] - boxes["crumbs"]["left"]) <= 24, boxes  # 和路徑一樣靠左


@pytest.mark.parametrize("width", [320, 375])
def test_transfer_plans_does_not_scroll_sideways(browser, tmp_path, width):
    with open_page(browser, _client(tmp_path), "/student/transfer-plans", width=width, height=800) as page:
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert page.locator("[data-example-picker]").count() == 1  # 範例選單要在，才測得到
    assert over <= 1, over


@pytest.mark.parametrize("width", [375, 1536])
@pytest.mark.parametrize("path", ["/student/graduation-check", "/student/transfer-credit"])
def test_title_is_as_big_as_other_student_pages(browser, tmp_path, path, width):
    client = _client(tmp_path)
    size = "() => parseFloat(getComputedStyle([...document.querySelectorAll('h1')].find(e => e.checkVisibility())).fontSize)"
    with open_page(browser, client, "/student/files", width=width, height=800) as page:
        usual = page.evaluate(size)
    with open_page(browser, client, path, width=width, height=800) as page:
        assert abs(page.evaluate(size) - usual) <= 1, (usual, page.evaluate(size))
