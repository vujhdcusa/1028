"""12-02 夜間走查 F5：教職員端修正（僅為測試資料）。"""
from pathlib import Path

import pytest

from tests.test_graduation_case_pages import as_user, pages_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    return pages_app(tmp_path)


def test_roster_filter_can_be_seen_and_cleared(app):
    """第 6 項：件數卡篩選要顯示「目前篩選」並能清除；只有上一頁或重新整理才還原記憶。"""
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "data-roster-filter-note" in html and "data-roster-filter-clear" in html
    js = (ROOT / "app/static/js/teacher-roster-expand.js").read_text(encoding="utf-8")
    assert '"back_forward"' in js and "restoring ? load() : {}" in js


def test_audit_labels_all_chinese():
    """第 30 項：程式裡寫進操作紀錄的動作代碼都要有中文名稱；漏登記也不秀英文代碼。"""
    import re
    from app.services import audit_service
    found = set()
    for p in (ROOT / "app").rglob("*.py"):
        s = p.read_text(encoding="utf-8")
        found |= set(re.findall(r'action\s*=\s*"([a-z_0-9]+(?:\.[a-z_0-9]+)+)"', s))
        found |= set(re.findall(r'(?:record|_log)\(\s*[^,()]+,\s*"([a-z_0-9]+(?:\.[a-z_0-9]+)+)"', s))
    missing = sorted(a for a in found if a not in audit_service.ACTION_LABELS)
    assert missing == []
    assert audit_service.label("announcement.publish") == "發布公告"
    assert audit_service.label("not.registered.code") == "其他操作"


def test_transfer_credit_unconfirm_logged_as_unconfirm(app):
    """第 30 項：取消確認抵免要記成「取消確認」，不是第二筆「確認」。"""
    from app.extensions import db
    from app.models import AuditLog, TransferCreditRecord, User
    from app.services import transfer_student_service as service
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        staff = User.query.filter_by(username="sta").one()
        db.session.add(TransferCreditRecord(student_id=stu.id))
        db.session.commit()
        service.confirm(staff, stu, True)
        service.confirm(staff, stu, False)
        db.session.commit()
        actions = [a.action for a in AuditLog.query.filter(AuditLog.action.like("staff.transfer_credit%")).order_by(AuditLog.id)]
    assert actions == ["staff.transfer_credit.confirm", "staff.transfer_credit.unconfirm"]
