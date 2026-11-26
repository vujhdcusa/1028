"""11-26 指導老師問「怎麼判斷是資管科」：學號第 4～6 碼是科別代碼（資管科 534）。僅為測試資料。"""
from app.extensions import db
from app.models import User
from tests.test_google_workspace_login import add_user, claims, google_callback
from tests.test_school_google_login import school_app


def test_mis_student_534_is_created():
    app, _ = school_app()
    response, logged_in, _ = google_callback(app, claims("112534001@stu.ukn.edu.tw"))
    assert response.status_code == 302 and logged_in


def test_other_department_is_not_auto_created():
    app, _ = school_app()
    response, logged_in, _ = google_callback(app, claims("112512001@stu.ukn.edu.tw"))
    assert response.status_code == 403 and not logged_in
    assert "不是資管科（534）" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="112512001").first() is None


def test_admin_precreated_other_department_student_can_still_bind():
    """轉科等特殊情況：管理員事先建好的學生帳號，照常可以用學校 Google 綁定。"""
    app, _ = school_app()
    add_user(app, "112512002", "student")
    response, logged_in, _ = google_callback(app, claims("112512002@stu.ukn.edu.tw"))
    assert logged_in


def test_department_codes_are_configurable():
    app, _ = school_app()
    app.config["STUDENT_DEPARTMENT_CODES"] = "534, 512"
    _, logged_in, _ = google_callback(app, claims("112512003@stu.ukn.edu.tw"))
    assert logged_in
