"""教職員表格在手機寬度要看得到全部內容，不必橫向拉（2026-12-14）。假資料，僅為測試資料。"""
from app.extensions import db
from app.models import AwardCertificate
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_award_certificates import cert_app, client_for
from tests.test_certificate_staff_issue import issue
from tests.test_meeting_stats import setup  # noqa: F401（setup 是 fixture）

LONG = "1141學期協助資管科麗山國中社團課程擔任小老師並負責器材借用登記與教室整理工作"
WIDER = """(selector) => {
  const table = document.querySelector(selector);
  const wrap = table.closest('.table-wrap');
  return wrap.scrollWidth - wrap.clientWidth;
}"""


def test_pending_certificate_reason_wraps_on_phone(browser, tmp_path):  # noqa: F811
    app = cert_app(tmp_path)
    issue(app)
    with app.app_context():
        cert = AwardCertificate.query.one()
        cert.status = "pending"
        cert.portfolio.title = LONG
        db.session.commit()
    with open_page(browser, client_for(app, "staff"), "/staff/certificates") as page:
        assert LONG in page.inner_text("table.table--stack")
        assert page.evaluate(WIDER, "table.table--stack") <= 1
        # 卡片仍是「欄名｜內容」兩欄，不是變成直排
        cell = "table.table--stack td[data-label='獎懲事由']"
        assert len(page.evaluate("s => getComputedStyle(document.querySelector(s)).gridTemplateColumns", cell).split()) == 2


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
