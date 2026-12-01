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
    for data in ({"title": long}, {"description": long}, {"stage": "hack"}, {"sort_order": "-1"}):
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
