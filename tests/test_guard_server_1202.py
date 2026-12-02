"""12-02 夜間走查修正（F2，伺服器端防呆）。所有帳號、名稱都是僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User


def _app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
    return app


def _user(app, username, role, **extra):
    with app.app_context():
        user = User(username=username, display_name=f"測試{role}", role=role, **extra)
        user.set_password("pw")
        db.session.add(user)
        db.session.commit()
        return user.id


def _login(app, username, role):
    client = app.test_client()
    path = {"admin": "/admin/login", "staff": "/staff/login", "teacher": "/staff/login"}.get(role, "/login")
    client.post(path, data={"username": username, "password": "pw"})
    return client


# 第 12 項（S1-18）與第 4 項（實習履歷信箱）
@pytest.mark.parametrize("address, ok", [
    ("name@gmail.com", True), ("a.b+c_d%e-f@mail.school.edu.tw", True),
    ("<b>x</b>@e.test", False), ("abc", False), ("a@b", False), ("a b@c.com", False),
    ("x@e.t", False), ('"x"@e.test', False), ("x@-<i>.com", False),
    # 12-02 使用者收到退信：兩百多個 a＋@x.com 也被當成合法信箱寄驗證信。@ 前最多 64 字、網域每段 63 字、整個 254 字。
    ("a" * 200 + "@x.com", False), ("a" * 65 + "@gmail.com", False), ("a" * 64 + "@gmail.com", True),
    ("name@" + "b" * 64 + ".com", False), ("n@" + ("b" * 60 + ".") * 5 + "com", False),
])
def test_backup_email_rule(address, ok):
    from app.services import backup_email
    assert backup_email.is_valid_address(address) is ok


def test_internship_resume_email_uses_same_rule():
    from app.services import internship_resume_draft as drafts
    drafts.check_email({"email": ""})
    drafts.check_email({"email": "student@gmail.com"})
    for bad in ("abc", "<b>x</b>@e.test", "a" * 75 + "@gmail.com"):
        with pytest.raises(ValueError):
            drafts.check_email({"email": bad})
    with pytest.raises(ValueError, match="信箱"):
        drafts.check_dates({"email": "abc"})


def _with_class(app, class_name="測試甲班"):
    from app.models import StudentProfile
    with app.app_context():
        student = User(username="199000001", display_name="測試學生", role="student")
        student.set_password("pw")
        db.session.add(student)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="199000001", class_name=class_name, admission_year=113))
        db.session.commit()


# 第 7 項（CHF-04）：新增單一學生
def test_single_student_needs_existing_class_and_reasonable_year():
    from app.models import StudentProfile
    from app.services.student_batch_import import latest_admission_year
    app = _app()
    _user(app, "guard-admin", "admin")
    _with_class(app)
    client = _login(app, "guard-admin", "admin")
    base = {"student_no": "199000002", "display_name": "測試新生", "class_name": "測試甲班", "admission_year": "113"}
    client.post("/admin/accounts/student", data={**base, "class_name": "<b>不存在班</b>"})
    page = client.get("/admin/accounts").get_data(as_text=True)
    assert "不在系統裡" in page and "199000002" in page  # 填的內容留著
    client.post("/admin/accounts/student", data={**base, "admission_year": "200"})
    assert f"90～{latest_admission_year()}" in client.get("/admin/accounts").get_data(as_text=True)
    with app.app_context():
        assert StudentProfile.query.filter_by(student_no="199000002").count() == 0
    client.post("/admin/accounts/student", data=base)
    with app.app_context():
        assert StudentProfile.query.filter_by(student_no="199000002").one().class_name == "測試甲班"


# 第 8 項（CHF-05、S1-11）：指派導師的班級
@pytest.mark.parametrize("path, role", [("/admin/classes", "admin"), ("/staff/classes", "staff")])
def test_class_assignment_needs_existing_class(path, role):
    from app.models import ClassAdvisor
    app = _app()
    kwargs = {"job_title": "主任"} if role == "staff" else {}
    _user(app, "guard-boss", role, **kwargs)
    teacher_id = _user(app, "guard-teacher", "teacher")
    _with_class(app)
    client = _login(app, "guard-boss", role)
    for bad, hint in (("<b>測試不存在班</b>", "目前沒有學生"), ("長" * 5000, "最多 50 個字")):
        response = client.post(path, data={"teacher_id": teacher_id, "class_name": bad, "school_year": 115})
        assert response.status_code == 400 and hint in response.get_data(as_text=True)
    assert client.post(path, data={"teacher_id": teacher_id, "class_name": "測試甲班", "school_year": 115}).status_code == 302
    with app.app_context():
        assert [a.class_name for a in ClassAdvisor.query.all()] == ["測試甲班"]


# 第 9 項（CHF-06、S1-15、S1-16）與第 11 項（S1-12～S1-14）：管理員與主任的設定表單
def test_admin_sort_orders_lengths_and_stage():
    from app.models import CourseRule, MatchFilterOption, ProjectType, RequirementItem, RequirementTemplate
    app = _app()
    _user(app, "guard-admin", "admin")
    client = _login(app, "guard-admin", "admin")
    for bad in ("-1", "999999999", "abc", "1.5"):
        response = client.post("/admin/match-filters", data={"category": "level", "label": "測試", "value": f"v{bad}", "sort_order": bad})
        assert response.status_code == 400 and "0～999" in response.get_data(as_text=True)
    assert client.post("/admin/match-filters", data={"category": "level", "label": "測試", "value": "ok", "sort_order": "5"}).status_code == 302
    with app.app_context():
        option_id = MatchFilterOption.query.one().id
    assert client.post(f"/admin/match-filters/{option_id}/edit", data={"label": "測試", "sort_order": "-5"}).status_code == 400

    long = "長" * 5000
    for data, hint in (({"course_name": long, "category": "專業必修"}, "課程名稱最多 150"),
                       ({"course_name": "測試課", "category": long}, "分類最多 50")):
        response = client.post("/admin/course-rules", data={"school_year": "115", "requirement_type": "required", **data})
        assert response.status_code == 400 and hint in response.get_data(as_text=True)
    for data in ({"code": "x" * 51, "name": "測試"}, {"code": "guard", "name": long}):
        assert client.post("/admin/project-types", data={"school_year": "115", **data}).status_code == 400
    assert client.post("/admin/project-types", data={"school_year": "115", "code": "guard", "name": "測試"}).status_code == 302
    with app.app_context():
        type_id = ProjectType.query.one().id
    assert client.post(f"/admin/project-types/{type_id}/templates", data={"name": long, "version": "1"}).status_code == 400
    assert client.post(f"/admin/project-types/{type_id}/templates", data={"name": "測試清單", "version": "1"}).status_code == 302
    with app.app_context():
        template_id = RequirementTemplate.query.one().id
    item = {"title": "測試項目", "stage": "midterm", "sort_order": "0"}
    for data in ({"title": long}, {"description": long}, {"stage": "hack"}, {"sort_order": "-1"}, {"is_required": "maybe"}):
        assert client.post(f"/admin/templates/{template_id}/items", data={**item, **data}).status_code == 400
    assert client.post(f"/admin/templates/{template_id}/items", data=item).status_code == 302
    with app.app_context():
        assert CourseRule.query.count() == 0 and RequirementItem.query.count() == 1


def test_form_category_sort_order_and_long_names():
    from app.models import FormCategory
    app = _app()
    _user(app, "guard-chief", "staff", job_title="主任")
    client = _login(app, "guard-chief", "staff")
    for bad in ("-5", "999999999999", "abc", "1.5"):
        response = client.post("/staff/forms/categories", data={"name": f"測試{bad}", "sort_order": bad})
        assert response.status_code == 400 and "0～999" in response.get_data(as_text=True)
    assert client.post("/staff/forms/categories", data={"name": "長" * 51}).status_code == 400
    assert client.post("/staff/forms/categories", data={"name": "測試分類", "sort_order": "3"}).status_code == 302
    with app.app_context():
        category = FormCategory.query.one()
        assert category.sort_order == 3
    response = client.post(f"/staff/forms/categories/{category.id}", data={"name": "測試分類", "sort_order": "-1", "is_active": "1"})
    assert response.status_code == 400
    response = client.post("/staff/forms", data={"category_id": category.id, "title": "長" * 101, "open_to_students": "1"})
    assert response.status_code == 400 and "最多 100 個字" in response.get_data(as_text=True)


# 第 10 項（S1-03）：第二次畢業檢核日要晚於第一次
def test_second_graduation_check_must_be_after_first():
    from app.services import check_dates
    app = _app()
    admin_id = _user(app, "guard-admin", "admin")
    with app.app_context():
        admin = db.session.get(User, admin_id)
        for second in ("2027-03-01", "2027-06-01"):
            with pytest.raises(ValueError, match="要晚於"):
                check_dates.save(admin, {"first": "2027-06-01", "second": second, "today": "2026-12-01"})
            db.session.rollback()
        check_dates.save(admin, {"first": "2027-06-01", "second": "2027-12-01", "today": "2026-12-01"})
        assert check_dates.dates()["second"].isoformat() == "2027-12-01"


# 第 11 項（S1-08、S1-09、S1-10）與第 38 項（S2-05、S2-06）：證明書、畢業檢核詢問
def test_certificate_issue_rejects_bad_semester_and_long_text(tmp_path):
    from app.models import AwardCertificate
    from tests.test_award_certificates import cert_app, client_for
    app = cert_app(tmp_path, awards_enabled=True)
    client = client_for(app, "assistant")
    base = {"student_no": "111534995", "kind": "service", "event": "協助資管科資訊週", "school_year": "114", "semester": "1"}
    for data, hint in (({"semester": "3"}, "學期只能選"), ({"semester": "-1"}, "學期只能選"),
                       ({"body": "長" * 1001}, "最多 1000 個字"), ({"event": "長" * 61}, "最多 60 個字")):
        response = client.post("/staff/certificates/new", data={**base, **data})
        text = response.get_data(as_text=True)
        assert response.status_code == 400 and hint in text
        assert "event" in data or "協助資管科資訊週" in text  # 填的內容留著
    with app.app_context():
        assert AwardCertificate.query.filter_by(kind="service").count() == 0


def test_certificate_review_blank_or_long_text_is_not_saved(tmp_path):
    from app.models import AwardCertificate
    from tests.test_award_certificates import _apply, cert_app, client_for
    app = cert_app(tmp_path)
    _, cert = _apply(app)
    staff = client_for(app, "staff")
    url = f"/staff/certificates/{cert.id}"
    for data, hint in (({"title": " ", "body": " ", "issuer": " "}, "不能空白"),
                       ({"title": "測試", "body": "長" * 20000, "issuer": "資管科"}, "最多 1000 個字"),
                       ({"title": "長" * 51, "body": "內文", "issuer": "資管科"}, "最多 50 個字")):
        response = staff.post(url, data={"action": "save", **data})
        assert response.status_code == 400 and hint in response.get_data(as_text=True)
        assert "已儲存" not in response.get_data(as_text=True)
    response = staff.post(url, data={"action": "return", "return_reason": "長" * 501, "body": cert.body})
    assert response.status_code == 400
    response = staff.post(url, data={"action": "hack", "body": cert.body})
    assert response.status_code == 400 and "不認得這個動作" in response.get_data(as_text=True)
    with app.app_context():
        saved = db.session.get(AwardCertificate, cert.id)
        assert saved.body == cert.body and saved.status == "pending"


def test_graduation_inquiry_over_1000_is_rejected(tmp_path):
    from app.models import GraduationCase
    from tests.test_graduation_case_pages import as_user, pages_app
    app = pages_app(tmp_path)
    client = as_user(app, "stu")
    assert client.post("/student/graduation-check/inquiry", data={"note": "長" * 1001}).status_code == 400
    with app.app_context():
        assert GraduationCase.query.filter_by(case_type="inquiry").count() == 0


# 第 11 項（S1-07）：導師送審修改建議最多 1000 字
from tests.test_assistant_confirm_versions import app  # noqa: E402,F401  pytest 固定物（送審流程的測試資料）


def test_review_comment_over_1000_is_rejected(app):
    review_app = app
    from app.models import PackageReview
    from tests.test_assistant_confirm_versions import choose_and_send, latest_review_row, login, teacher_form
    choose_and_send(review_app, login(review_app))
    review_id = latest_review_row(review_app)["id"]
    response = login(review_app, "teacher").post(f"/teacher/package-reviews/{review_id}", data={
        "decision": "needs_revision", "comment": "長" * 1001, "taken_at": teacher_form(review_app, review_id)})
    assert response.status_code == 400 and "最多 1000 個字" in response.get_data(as_text=True)
    with review_app.app_context():
        assert db.session.get(PackageReview, review_id).status == "pending"


# 第 13 項（S1-19，伺服器端請求偽造）：簡章來源網址擋本機、內網、保留位址
@pytest.mark.parametrize("url", ["http://127.0.0.1:5000/admin", "http://localhost/admin", "http://10.0.0.5/",
                                 "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data/",
                                 "http://[::1]/", "http://0.0.0.0/", "http://[::ffff:127.0.0.1]/"])
def test_agent_source_rejects_private_addresses(url):
    from app.services import admission_agent_service as agent
    app = _app()
    with app.app_context():
        with pytest.raises(ValueError, match="本機、內部網路"):
            agent.add_source("測試來源", url=url)
        with pytest.raises(ValueError):
            agent.fetch_url(url)


def test_agent_check_now_blocks_old_private_source_and_redirects(monkeypatch):
    """新增檢查之前就存進去的內網來源，「立即檢查」也不連線；公開網站轉址到內網也擋。"""
    import urllib.request
    from app.models import PublicSource
    from app.services import admission_agent_service as agent
    opened = []
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda self, *a, **k: opened.append(a) or 1 / 0)
    app = _app()
    _user(app, "guard-admin", "admin")
    with app.app_context():
        db.session.add(PublicSource(name="舊的內網來源", url="http://127.0.0.1:5000/admin", source_type="url"))
        db.session.commit()
        source_id = PublicSource.query.one().id
    client = _login(app, "guard-admin", "admin")
    response = client.post(f"/admin/agent/sources/{source_id}/check")
    assert response.status_code == 302 and opened == []
    response = client.post("/admin/agent/sources", data={"name": "測試", "url": "http://127.0.0.1:5000/admin"})
    assert "error=" in response.headers["Location"]
    with app.app_context():
        assert PublicSource.query.count() == 1
    monkeypatch.setattr(agent, "_addresses", lambda host, port: ["8.8.8.8"] if host == "public.example.edu.tw" else ["127.0.0.1"])
    handler = agent._PublicOnlyRedirect()
    request = urllib.request.Request("https://public.example.edu.tw/a")
    with pytest.raises(ValueError):
        handler.redirect_request(request, None, 302, "Found", {}, "http://internal.example.edu.tw/admin")
