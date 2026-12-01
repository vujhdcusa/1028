"""身分組與切換目前身分（2026-11-28）：一個人可以同時是導師與代理主任，用選單切換。全部用合成假資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, ClassAdvisor, StudentProfile, User, UserIdentity
from app.services import identities, staff_roles


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False,
                      "ADMIN_TWO_FACTOR_REQUIRED": False, "SECRET_KEY": "test-identities"})
    with app.app_context():
        db.create_all()
        for username, role, title in (("adm", "admin", None), ("tea", "teacher", None),
                                      ("stf", "staff", "科助"), ("stu", "student", None)):
            user = User(username=username, display_name=f"{username}（僅為測試資料）", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
        yield app


def get(username):
    return User.query.filter_by(username=username).one()


def actions():
    return [row.action for row in AuditLog.query.order_by(AuditLog.id)]


def test_legacy_user_without_rows_has_single_identity(app):
    assert identities.available(get("tea")) == [("teacher", None)]
    assert identities.available(get("adm")) == []


def test_grant_staff_identity_to_teacher_keeps_teacher(app):
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    db.session.commit()
    teacher = get("tea")
    assert set(identities.available(teacher)) == {("teacher", None), ("staff", "代理主任")}
    assert teacher.role == "teacher"  # 給身分不會順便切換
    assert identities.has_role(teacher, "staff") and identities.has_role(teacher, "teacher")
    assert "identity.add" in actions()


def test_grant_again_updates_title(app):
    identities.grant(get("adm"), get("tea"), "staff", "科助")
    identities.grant(get("adm"), get("tea"), "staff", "主任")
    db.session.commit()
    assert UserIdentity.query.filter_by(user_id=get("tea").id, role="staff").one().job_title == "主任"


def test_grant_teacher_again_keeps_teacher_rank(app):
    """11-29 檢視：老師的 job_title 是職級（例如副教授，名單灌入時寫的）；再給一次老師身分不能把它清掉。"""
    teacher = get("tea")
    teacher.job_title = "副教授"
    identities.record_new_account(teacher)
    identities.grant(get("adm"), teacher, "staff", "代理主任")
    identities.grant(get("adm"), teacher, "teacher")
    db.session.commit()
    teacher = get("tea")
    assert teacher.job_title == "副教授"
    assert ("teacher", "副教授") in identities.available(teacher)
    identities.switch(teacher, "staff")
    identities.switch(teacher, "teacher")
    assert teacher.job_title == "副教授"


@pytest.mark.parametrize("role", ["admin", "student"])
def test_cannot_grant_admin_or_student(app, role):
    with pytest.raises(ValueError):
        identities.grant(get("adm"), get("tea"), role)


@pytest.mark.parametrize("username", ["stu", "adm"])
def test_cannot_grant_to_student_or_admin_account(app, username):
    with pytest.raises(ValueError):
        identities.grant(get("adm"), get(username), "staff", "科助")


def test_staff_title_must_be_valid(app):
    with pytest.raises(ValueError):
        identities.grant(get("adm"), get("tea"), "staff", "校長")


def test_switch_changes_current_role_and_title(app):
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    identities.switch(get("tea"), "staff")
    db.session.commit()
    teacher = get("tea")
    assert (teacher.role, teacher.job_title) == ("staff", "代理主任")
    assert staff_roles.is_chief(teacher)
    identities.switch(teacher, "teacher")
    db.session.commit()
    assert (get("tea").role, get("tea").job_title) == ("teacher", None)
    assert actions().count("identity.switch") == 2


@pytest.mark.parametrize("role", ["staff", "admin", "student"])
def test_switch_to_ungranted_role_rejected(app, role):
    with pytest.raises(ValueError):
        identities.switch(get("tea"), role)
    assert get("tea").role == "teacher"


def test_revoke_current_identity_falls_back(app):
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    identities.switch(get("tea"), "staff")
    identities.revoke(get("adm"), get("tea"), "staff")
    db.session.commit()
    teacher = get("tea")
    assert (teacher.role, teacher.job_title) == ("teacher", None)
    assert identities.available(teacher) == [("teacher", None)]
    assert "identity.remove" in actions()


def test_revoke_last_identity_rejected(app):
    with pytest.raises(ValueError):
        identities.revoke(get("adm"), get("tea"), "teacher")


def test_acting_chief_is_chief(app):
    staff = get("stf")
    staff.job_title = "代理主任"
    assert staff_roles.is_chief(staff)


def test_acting_chief_nav_same_as_chief(app):
    """2026-11-29 檢視：側欄原本寫死 ("主任", "副主任", "科助")，代理主任少了達成率、轉科案件、校內公告。"""
    from app.services.staff_nav import staff_nav_groups
    staff = get("stf")
    with app.test_request_context():
        staff.job_title = "主任"
        chief_labels = [label for _, _, items in staff_nav_groups(staff) for label, _, _ in items]
        staff.job_title = "代理主任"
        acting_labels = [label for _, _, items in staff_nav_groups(staff) for label, _, _ in items]
    assert acting_labels == chief_labels
    assert {"達成率與預警", "轉科案件", "發布公告", "全年級學生"} <= set(acting_labels)


def test_acting_chief_sees_meeting_link_on_grade_overview(app):
    staff = get("stf")
    staff.job_title = "代理主任"
    db.session.commit()
    client = app.test_client()
    client.post("/staff/login", data={"username": "stf", "password": "pw"})
    html = client.get("/grade-overview").get_data(as_text=True)
    assert "data-meeting-link" in html


def test_staff_account_create_writes_identity(app):
    from app.services import staff_accounts
    user = staff_accounts.create(get("adm"), {"role": "staff", "username": "newstaff", "display_name": "新科辦（僅為測試資料）",
                                              "job_title": "代理主任", "password": "Abcdefg12345!"}, "ukn.edu.tw")
    db.session.commit()
    assert UserIdentity.query.filter_by(user_id=user.id).one().job_title == "代理主任"


# ---- 任務 2：目前身分是科辦時，仍然是導師 ----

def _advise(app):
    student = get("stu")
    db.session.add(StudentProfile(user_id=student.id, student_no="115534910", class_name="五資三孝",
                                  admission_year=113))
    from app.services.teacher_scope import effective_school_year
    db.session.add(ClassAdvisor(teacher_id=get("tea").id, class_name="五資三孝", school_year=effective_school_year()))
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    db.session.commit()


def test_advisor_still_found_while_switched_to_staff(app):
    from app.services import teacher_scope
    _advise(app)
    identities.switch(get("tea"), "staff")
    db.session.commit()
    assert [u.username for u in teacher_scope.advisors_for_student(get("stu"))] == ["tea"]
    assert teacher_scope.advised_classes(get("tea")) == ["五資三孝"]


def test_class_assignment_accepts_teacher_identity_while_staff(app):
    from app.services import class_assignment_service
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    identities.switch(get("tea"), "staff")
    # 12-02 起只能指派系統裡已有學生的班級：放一位僅為測試資料的學生
    from app.models import StudentProfile, User
    pupil = User(username="identity-class-student", display_name="測試學生", role="student")
    pupil.set_password("pw")
    db.session.add(pupil)
    db.session.flush()
    db.session.add(StudentProfile(user_id=pupil.id, student_no="DEMO-ID", class_name="五資三忠", admission_year=113))
    db.session.commit()
    class_assignment_service.add(get("adm"), get("tea").id, "五資三忠", 115)
    assert get("tea") in class_assignment_service.page_data()["teachers"]
    with pytest.raises(class_assignment_service.AssignmentError):
        class_assignment_service.add(get("adm"), get("stf").id, "五資三忠", 115)


# ---- 任務 3：管理員畫面與切換選單 ----

def login(app, username):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = get(username).id
    return client


def test_admin_grants_and_removes_identity(app):
    client = login(app, "adm")
    tea_id = get("tea").id
    page = client.get(f"/admin/accounts?uid={tea_id}").get_data(as_text=True)
    assert "data-identity-groups" in page
    response = client.post(f"/admin/accounts/{tea_id}/identities", data={"role": "staff", "job_title": "代理主任"})
    assert response.status_code == 302
    assert ("staff", "代理主任") in identities.available(get("tea"))
    assert "科辦：代理主任" in client.get(f"/admin/accounts?uid={tea_id}").get_data(as_text=True)
    assert client.post(f"/admin/accounts/{tea_id}/identities/staff/remove").status_code == 302
    assert identities.available(get("tea")) == [("teacher", None)]


def test_admin_cannot_grant_admin_role(app):
    client = login(app, "adm")
    assert client.post(f"/admin/accounts/{get('tea').id}/identities", data={"role": "admin"}).status_code == 400
    assert get("tea").role == "teacher"


def test_non_admin_cannot_grant(app):
    client = login(app, "tea")
    response = client.post(f"/admin/accounts/{get('tea').id}/identities", data={"role": "staff", "job_title": "主任"})
    assert response.status_code == 403
    assert identities.available(get("tea")) == [("teacher", None)]


def test_switch_route_redirects_to_role_dashboard(app):
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    db.session.commit()
    client = login(app, "tea")
    response = client.post("/account/identity", data={"role": "staff"})
    assert response.headers["Location"].endswith("/staff/dashboard")
    assert client.get("/staff/dashboard").status_code == 200
    assert client.get("/teacher/dashboard").status_code != 200  # 科辦身分進不了導師首頁（會被導走）
    response = client.post("/account/identity", data={"role": "teacher"})
    assert response.headers["Location"].endswith("/teacher/dashboard")
    assert client.get("/teacher/dashboard").status_code == 200


@pytest.mark.parametrize("role", ["admin", "student", "staff"])
def test_forged_switch_forbidden(app, role):
    client = login(app, "tea")
    assert client.post("/account/identity", data={"role": role}).status_code == 403
    assert get("tea").role == "teacher"


def test_student_cannot_use_switch(app):
    assert login(app, "stu").post("/account/identity", data={"role": "teacher"}).status_code == 403


def test_menu_shows_switch_only_with_two_identities(app):
    client = login(app, "tea")
    assert "data-identity-switch" not in client.get("/teacher/dashboard").get_data(as_text=True)
    identities.grant(get("adm"), get("tea"), "staff", "代理主任")
    db.session.commit()
    page = client.get("/teacher/dashboard").get_data(as_text=True)
    assert "data-identity-switch" in page and "科辦：代理主任" in page


def test_admin_quick_login_only_on_local_direct(app):
    app.config["DEMO_ACCOUNTS"] = [{"role": "student", "label": "學生", "username": "stu", "password": "pw", "name": "s"}]
    app.config["DEMO_ADMIN_QUICK_PASSWORD"] = "demo-pw"
    client = app.test_client()
    local = client.get("/admin/login", base_url="http://localhost").get_data(as_text=True)
    # 12-01 使用者：管理者快速登入整個拿掉，連在伺服器電腦上直接開也不列
    assert "只在本機顯示" not in local and "demo-pw" not in local
    remote = client.get("/admin/login", base_url="http://localhost",
                        headers={"X-Forwarded-For": "203.0.113.5"}).get_data(as_text=True)
    assert "只在本機顯示" not in remote and "demo-pw" not in remote
    app.config["DEMO_ADMIN_QUICK_PASSWORD"] = None
    assert "只在本機顯示" not in client.get("/admin/login", base_url="http://localhost").get_data(as_text=True)


def test_batch_students_paste_text_without_header():
    from app.services import student_batch_import as batch
    rows = batch.read_text("113534901\t測試生甲（僅為測試資料）\t五資三忠\t113\n113534902,測試生乙（僅為測試資料）,五資三忠,113\n")
    assert [r["學號"] for r in rows] == ["113534901", "113534902"]
    assert rows[0]["班級"] == "五資三忠" and rows[0]["學校信箱"] == ""


def test_batch_students_paste_text_with_header_and_preview(app):
    from app.services import student_batch_import as batch
    rows = batch.read_text("學號\t姓名\t班級\t入學學年度\n113534911\t測試生丙（僅為測試資料）\t五資三孝\t113")
    assert rows[0]["姓名"].startswith("測試生丙")
    client = login(app, "adm")
    page = client.post("/admin/accounts/batch-students/preview",
                       data={"rows_text": "113534912\t測試生丁（僅為測試資料）\t五資三孝\t113"}).get_data(as_text=True)
    assert "1 列正確" in page and "（自動產生）" in page
