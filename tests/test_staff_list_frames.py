"""科主任「全年級學生」與科辦「轉學生」套用固定外框：狀態篩選加件數、空資料提示（2026-11-24 第 6 項）。僅為測試資料。"""
import re

from app.extensions import db
from app.models import TransferCreditRecord
from tests.test_chief_all_students import app, login  # noqa: F401  （沿用既有的假資料與登入）


def bar_of(html):
    start = html.index('class="statusbar"')
    return html[start:html.index("</nav>", start)]


def counts_of(bar):
    return {re.sub(r"<[^>]+>", "", label).strip(): int(n)
            for label, n in re.findall(r'class="statusbar__item[^"]*"[^>]*>(.*?)\s*<b>(\d+)</b>', bar, re.S)}


def test_chief_students_status_filter_counts_add_up_and_filter_rows(app):  # noqa: F811
    app_, _ = app
    chief = login(app_, "chief")
    html = chief.get("/staff/students").get_data(as_text=True)
    counts = counts_of(bar_of(html))
    # 12-02 篩選連動：0 位的狀態不列（目前選的保留）
    assert "全部" in counts and set(counts) <= {"全部", "有缺口", "已達門檻", "資料待確認", "修課中"}
    assert all(counts[name] for name in counts)
    assert counts["全部"] == 3 == sum(counts.get(name, 0) for name in ("有缺口", "已達門檻", "資料待確認", "修課中"))
    assert f"共 {counts['全部']} 位" in html
    for label, key in (("有缺口", "gap"), ("已達門檻", "ok"), ("資料待確認", "check"), ("修課中", "progress")):
        page = chief.get(f"/staff/students?status={key}").get_data(as_text=True)
        assert re.search(rf'is-current"[^>]*aria-current="true"[^>]*>{label}', bar_of(page))
        assert f"共 {counts.get(label, 0)} 位" in page
    # 其他條件保留在連結裡；件數依目前的班級篩選重算
    page = chief.get("/staff/students?class_name=甲班").get_data(as_text=True)
    assert counts_of(bar_of(page))["全部"] == 2 and "class_name=" in bar_of(page)


def test_chief_students_empty_result_explains_and_offers_a_way_back(app):  # noqa: F811
    app_, _ = app
    html = login(app_, "chief").get("/staff/students?q=不存在的人").get_data(as_text=True)
    # 12-02 篩選連動：說清楚是哪個條件（搜尋）造成 0 位、怎麼放寬
    assert 'class="empty-state"' in html and "找不到「不存在的人」" in html and "清除搜尋" in html
    assert "empty-row" not in html


def test_transfer_students_status_filter_and_empty_state(app):  # noqa: F811
    app_, ids = app
    assist = login(app_, "assist")
    empty = assist.get("/staff/transfer-students").get_data(as_text=True)
    assert 'class="empty-state"' in empty and "還沒有轉學生" in empty and "empty-row" not in empty
    with app_.app_context():
        # 12-02 走查第 33 項：「待確認」只算學生已申請、還沒確認的
        db.session.add(TransferCreditRecord(student_id=ids["s1"], status="submitted"))
        db.session.add(TransferCreditRecord(student_id=ids["s2"], status="submitted", teacher_confirmed=True))
        db.session.commit()
    html = assist.get("/staff/transfer-students").get_data(as_text=True)
    assert counts_of(bar_of(html)) == {"全部": 2, "待確認": 1, "已確認": 1}
    pending = assist.get("/staff/transfer-students?status=pending").get_data(as_text=True)
    assert re.search(r'is-current"[^>]*aria-current="true"[^>]*>待確認', bar_of(pending))
    # 只比對學號欄：整段 HTML 含隨機的 CSRF 權杖，可能剛好出現 "S1"／"S2" 字樣（11-25 完整回歸偶發失敗）
    def student_nos(page):
        return re.findall(r'<td class="mono">([^<]+)</td>', page.split("<tbody>")[1])
    assert student_nos(pending) == ["S1"]
    confirmed = assist.get("/staff/transfer-students?status=confirmed").get_data(as_text=True)
    assert student_nos(confirmed) == ["S2"]


def _log_app():
    from app import create_app
    from app.models import AuditLog, User
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        people = {}
        for name, role, title in (("adm", "admin", None), ("stu", "student", None), ("chief", "staff", "主任"), ("assist", "staff", "科助")):
            u = User(username=name, display_name=name, role=role, job_title=title)
            u.set_password("pw")
            db.session.add(u)
            people[name] = u
        db.session.flush()
        for who, action in (("stu", "student.login"), ("stu", "student.login"), ("stu", "file.upload"), ("assist", "form.publish")):
            db.session.add(AuditLog(user_id=people[who].id, action=action, target_type="x", target_id=1))
        db.session.add(AuditLog(user_id=None, action="system.backup", target_type=None, target_id=None))
        db.session.commit()
    return app


def test_admin_audit_logs_role_filter_with_counts_and_empty_state():
    app = _log_app()
    client = app.test_client()
    client.post("/admin/login", data={"username": "adm", "password": "pw"})
    html = client.get("/admin/audit-logs").get_data(as_text=True)
    counts = counts_of(bar_of(html))
    # 管理員自己登入也會留一筆紀錄
    # 12-02 篩選連動：0 筆的角色（導師）不列；網址直接帶 role=teacher 時仍保留並說明原因
    assert counts == {"全部": 6, "學生": 3, "科辦": 1, "管理者": 1, "系統": 1}
    only_students = client.get("/admin/audit-logs?role=student").get_data(as_text=True)
    assert re.search(r'is-current"[^>]*aria-current="true"[^>]*>學生', bar_of(only_students))
    body = only_students.split("<tbody>")[1]
    assert body.count("<tr>") == 3 and "form.publish" not in body
    system = client.get("/admin/audit-logs?role=system").get_data(as_text=True)
    body = system.split("<tbody>")[1]
    assert "system.backup" in body and "student.login" not in body
    nothing = client.get("/admin/audit-logs?role=teacher").get_data(as_text=True)
    assert 'class="empty-state"' in nothing and "empty-row" not in nothing


def test_staff_activity_empty_state(app):  # noqa: F811
    app_, ids = app
    html = login(app_, "chief").get(f"/staff/activity?person={ids['clerk']}").get_data(as_text=True)  # 這位科辦還沒有任何動作
    assert 'class="empty-state"' in html and "還沒有操作紀錄" in html and "empty-row" not in html
