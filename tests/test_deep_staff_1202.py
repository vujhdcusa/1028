"""12-02 報告前深度測試（教職員組）找到的問題。測試資料都是假的，僅為測試資料。"""
from app.models import User
from tests.test_autobiography import app, login, program  # noqa: F401
from tests.test_autobiography_suggestions import setup  # noqa: F401
from tests.test_rules_1202_choices import _pending_review, _teacher


def test_teacher_page_hides_decision_form_after_target_moved_to_favorite(app, setup):
    """學生把送審中的校系移回收藏後，學生詳細頁不再攤開「確認／請學生修改」表單（按了也只會被擋），改說明原因。"""
    review_id = _pending_review(app)
    assert setup.post(f"/student/targets/{program(app)}/to-favorite").status_code == 302
    with app.app_context():
        stu_id = User.query.filter_by(username="stu").one().id
    page = _teacher(app).get(f"/teacher/students/{stu_id}").get_data(as_text=True)
    assert f"/teacher/package-reviews/{review_id}\"" not in page
    assert "移出志願序" in page


def test_teacher_page_keeps_decision_form_when_target_is_in_preferences(app, setup):
    review_id = _pending_review(app)
    with app.app_context():
        stu_id = User.query.filter_by(username="stu").one().id
    page = _teacher(app).get(f"/teacher/students/{stu_id}").get_data(as_text=True)
    assert f"/teacher/package-reviews/{review_id}\"" in page


def test_chief_list_says_deferred_students_are_not_counted():
    """全年級學生「全部 374」和達成率「380 位」差的是延畢生：名單沒選班級時要寫出不含延畢生幾位、去哪裡看。"""
    from tests.test_deferred_graduation import app as deferred_app, login as deferred_login  # noqa: F401
    import tempfile
    from pathlib import Path
    app_, _ids = deferred_app.__wrapped__(Path(tempfile.mkdtemp()))  # 直接用延畢生測試的建資料函式
    client = deferred_login(app_, "chief")
    html = client.get("/staff/students").get_data(as_text=True)
    assert "不含延畢生 1 位" in html
    only = client.get("/staff/students?class_name=延畢").get_data(as_text=True)
    assert "不含延畢生" not in only
