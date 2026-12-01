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


def test_transfer_not_started_cannot_be_confirmed():
    """第 33 項：學生「尚未申請」不能確認（按鈕停用並寫原因、後端也擋）；可確認時先跳確認框。"""
    from app.extensions import db
    from app.models import TransferCreditRecord
    from tests.test_transfer_credit import signed_in, transfer_app
    app = transfer_app()
    with app.app_context():
        db.session.add(TransferCreditRecord(student_id=1))  # 預設 not_started（僅為測試資料）
        db.session.commit()
    staff = signed_in(app, "transfer-staff")
    page = staff.get("/staff/transfer-students").get_data(as_text=True)
    assert "學生還沒申請，沒有資料可確認" in page and "disabled" in page
    staff.post("/staff/transfer-students/1/confirm", data={"confirmed": "1"})
    with app.app_context():
        assert TransferCreditRecord.query.one().teacher_confirmed is False
    signed_in(app, "transfer-student").post("/student/transfer-credit", data={"status": "submitted"})
    page = staff.get("/staff/transfer-students").get_data(as_text=True)
    assert 'data-confirm="確認 ' in page


def test_maintenance_switch_asks_first():
    """第 37 項：切成維護中前先確認。"""
    from tests.test_admin_maintenance import login
    from app import create_app
    from app.extensions import db
    from app.models import User
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        user = User(username="mt-admin", display_name="測試管理員", role="admin")
        user.set_password("pw-Test-1234")
        db.session.add(user)
        db.session.commit()
    html = login(app, "mt-admin").get("/admin/maintenance").get_data(as_text=True)
    assert 'data-confirm="切換成系統維護中？' in html


def test_withdraw_disables_announcement_notifications(tmp_path):
    """第 35 項：下架後，那則公告的站內通知拿掉連結、標「已下架」，點了回通知頁，不會 404。"""
    from app.extensions import db
    from app.models import Announcement, Notification
    from app.services import announcement_service as svc
    from tests.test_announcements import _app, _client, _published, _user
    app = _app(tmp_path)
    announcement_id = _published(app)
    with app.app_context():
        svc.withdraw(db.session.get(Announcement, announcement_id), _user("admin"))
        notes = Notification.query.all()
        assert notes and all(n.link is None and n.message.startswith("（已下架）") and n.read_at for n in notes)
        note_id = Notification.query.filter_by(recipient_id=_user("s5").id).one().id
    response = _client(app, "s5").get(f"/notifications/{note_id}/open")
    assert response.status_code == 302 and "/announcements/" not in response.headers["Location"]


def test_admin_cannot_list_edit_or_withdraw_dept_announcement(tmp_path):
    """第 35 項：管理員「二技公告管理」不列、不能編輯或下架主任的校內公告。"""
    from app.extensions import db
    from app.models import Announcement
    from app.services import announcement_service as svc
    from tests.test_announcements import _app, _client, _user
    app = _app(tmp_path)
    with app.app_context():
        dept = Announcement(kind=svc.DEPT, title="測試校內公告（僅為測試資料）", body="內容", audience="student",
                            created_by=_user("staff").id)
        db.session.add(dept)
        db.session.commit()
        dept_id = dept.id
    admin = _client(app, "admin")
    assert "測試校內公告" not in admin.get("/admin/announcements").get_data(as_text=True)
    assert admin.get(f"/admin/announcements/{dept_id}/edit").status_code == 404
    assert admin.post(f"/admin/announcements/{dept_id}/withdraw").status_code == 404


def test_dashboard_and_meeting_share_one_facts_source(app, monkeypatch):
    """第 36 項：主任工作台與「達成率與預警」共用同一份逐人資料（同一個快取），預警人數不會一頁 34、一頁 35。"""
    from app.services import meeting_stats
    calls = []
    monkeypatch.setattr(meeting_stats, "_collect_now", lambda *a, **k: calls.append(a) or [])
    monkeypatch.setattr(meeting_stats, "_FACTS_CACHE", {})
    with app.app_context():
        app.testing = False
        try:
            meeting_stats._collect(True)          # 工作台
            meeting_stats._collect(True)          # 達成率與預警頁
        finally:
            app.testing = True
    assert len(calls) == 1
    import inspect
    from app.routes import main
    assert "_MEETING_CHART_CACHE.get(user.id)" not in inspect.getsource(main._dashboard_meeting_chart)


def test_help_points_excel_export_to_roster(app):
    """第 29 項：說明頁的「匯出 Excel」要指到真的有按鈕的學生名單頁。"""
    client = as_user(app, "tea")
    html = client.get("/help").get_data(as_text=True)
    assert "工作台班級表上方" not in html and "在「學生名單」頁搜尋框旁按「匯出 Excel」" in html
    assert "匯出 Excel" in client.get("/teacher/roster").get_data(as_text=True)


def test_guide_collapses_repeated_hints_for_staff_only(tmp_path, monkeypatch):
    """第 41 項：教職員操作說明裡同一句出現 3 次以上只在頁首說一次；「主要功能在這裡」這種空話不列；學生版不動。"""
    import json
    from app.services import menu_guide
    same = "先選班級（測試）"
    rows = [{"role": "teacher", "no": i, "group": "班級照護", "label": f"頁{i}", "href": f"/t/{i}", "title": "t",
             "hints": [f"第{i}頁重點", same], "gif": f"teacher/0{i}.gif"} for i in range(1, 4)]
    rows.append({"role": "teacher", "no": 4, "group": "資源", "label": "行事曆", "href": "/calendar", "title": "行事曆",
                 "hints": ["「行事曆」的主要功能在這裡"], "gif": "teacher/04.gif"})
    rows += [{"role": "student", "no": i, "group": "我的", "label": f"s{i}", "href": f"/s/{i}", "title": "s",
              "hints": [same], "gif": f"student/0{i}.gif"} for i in range(1, 4)]
    (tmp_path / "manifest.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(menu_guide, "GUIDE_DIR", tmp_path)
    menu_guide._cache.clear()
    try:
        assert menu_guide.common_hints("teacher") == [same]
        hints = [h for _g, rs in menu_guide.groups("teacher") for r in rs for h in r["hints"]]
        assert same not in hints and "第1頁重點" in hints and not any("主要功能在這裡" in h for h in hints)
        student_hints = [h for _g, rs in menu_guide.groups("student") for r in rs for h in r["hints"]]
        assert student_hints.count(same) == 3 and menu_guide.common_hints("student") == []
    finally:
        menu_guide._cache.clear()


def test_attention_basis_folded_and_meeting_rules_short():
    """第 41 項：「班上誰需要關心」判斷依據收進點開；「數字怎麼算」4 行內、不給主任看開發中註記。"""
    from app.services import meeting_stats
    html = (ROOT / "app/templates/partials/teacher_attention.html").read_text(encoding="utf-8")
    assert '<details class="attention-more"><summary>判斷依據與提醒</summary>' in html
    assert len(meeting_stats.RULES) <= 4 and not any("提議值" in r for r in meeting_stats.RULES)
