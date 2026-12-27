"""教職員表格在手機寬度要看得到全部內容，不必橫向拉（2026-12-14）。假資料，僅為測試資料。"""
from app.extensions import db
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_meeting_stats import setup  # noqa: F401（setup 是 fixture）

WIDER = """(selector) => {
  const table = document.querySelector(selector);
  const wrap = table.closest('.table-wrap');
  return wrap.scrollWidth - wrap.clientWidth;
}"""


def test_meeting_target_table_fits_phone(browser, setup):  # noqa: F811
    app = setup[0] if isinstance(setup, tuple) else setup
    with app.app_context():
        from app.models import AdmissionProgram
        AdmissionProgram.query.filter_by(program_code="T1").one().department_name = "資訊管理系（臺北校區）四年制進修部二年級"
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "chief", "password": "pw"})
    with open_page(browser, client, "/staff/meeting") as page:
        assert page.evaluate(WIDER, "[data-meeting-targets]") <= 1
    with open_page(browser, client, "/staff/meeting", width=1280, height=800) as page:
        assert page.evaluate(WIDER, "[data-meeting-targets]") <= 1
