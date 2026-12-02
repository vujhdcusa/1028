"""12-02 使用者照建議決定的規則（代理找到、要使用者決定的項目）。測試資料都是假的，僅為測試資料。"""
from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentTarget, User
from tests.test_autobiography import app, login, program  # noqa: F401
from tests.test_autobiography_suggestions import setup  # noqa: F401


def _teacher(app):
    client = app.test_client()
    client.post("/staff/login", data={"username": "tea", "password": "pw"})
    return client


def _pending_review(app):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        review = PackageReview(student_id=stu.id, rule_version_id=program(app), status="pending")
        db.session.add(review)
        db.session.commit()
        return review.id


def test_teacher_cannot_decide_review_after_target_moved_to_favorite(app, setup):
    """第 3 項：學生把送審中的校系移回收藏後，導師不能再確認那份送審。"""
    review_id = _pending_review(app)
    assert setup.post(f"/student/targets/{program(app)}/to-favorite").status_code == 302
    teacher = _teacher(app)
    res = teacher.post(f"/teacher/package-reviews/{review_id}", data={"decision": "confirmed"})
    assert res.status_code == 302
    with teacher.session_transaction() as session:
        assert "移出志願序" in " ".join(message for _category, message in session.get("_flashes", []))
    with app.app_context():
        assert db.session.get(PackageReview, review_id).status == "pending"


def test_teacher_is_not_blocked_by_new_rule_when_target_is_in_preferences(app, setup):
    """還在志願序就照原本流程（之後的「自傳有沒有改過」檢查照舊），不會出現「移出志願序」的提示。"""
    review_id = _pending_review(app)
    teacher = _teacher(app)
    teacher.post(f"/teacher/package-reviews/{review_id}", data={"decision": "confirmed"})
    with teacher.session_transaction() as session:
        flashes = " ".join(message for _category, message in session.get("_flashes", []))
    assert "移出志願序" not in flashes


def test_teacher_cannot_remind_a_favorite_by_editing_url(app, setup):
    """第 4 項：導師「提醒學生（校系）」只能提醒志願序裡的校系。"""
    assert setup.post(f"/student/targets/{program(app)}/to-favorite").status_code == 302
    with app.app_context():
        stu_id = User.query.filter_by(username="stu").one().id
    res = _teacher(app).post(f"/teacher/students/{stu_id}/targets/{program(app)}/remind", data={"message": "記得補件"})
    assert res.status_code == 404


def test_schedule_lists_preferences_not_favorites(app, setup):
    """第 1 項：招生時程頁「我的目標校系看哪一份時程」只列志願序，和同頁月曆一致。"""
    page = setup.get("/student/schedule").get_data(as_text=True)
    with app.app_context():
        prog = db.session.get(AdmissionProgram, program(app))
        name = f"{prog.school_name} {prog.department_name}"
    block = page[page.index('id="my-school-schedules"'):]
    assert name in block[:block.index("</section>")]
    assert setup.post(f"/student/targets/{program(app)}/to-favorite").status_code == 302
    page = setup.get("/student/schedule").get_data(as_text=True)
    block = page[page.index('id="my-school-schedules"'):]
    assert name not in block[:block.index("</section>")]


def test_ai_settings_refuse_to_save_with_nothing_checked(app):
    """第 8 項：AI 設定全部取消勾選不能儲存（原本照存，畫面還說「之後會照這個順序」）。"""
    from app.services import ai_gateway
    with app.app_context():
        admin = User(username="adm1202", display_name="管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    app.config["ADMIN_TWO_FACTOR_REQUIRED"] = False
    client = app.test_client()
    client.post("/staff/login", data={"username": "adm1202", "password": "pw"})
    with app.app_context():
        before = ai_gateway.status()
    res = client.post("/admin/ai", data={})
    assert res.status_code == 400 and "至少要勾選一家" in res.get_data(as_text=True)
    with app.app_context():
        assert ai_gateway.status() == before
