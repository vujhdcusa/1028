"""2026-11-26 管理員走查修正：重設密碼、停用確認、雙重驗證標籤、學校法人全名、安全檢查、導師班級、操作紀錄。
全部使用假資料（僅為測試資料）。"""
import re

from app import create_app
from app.extensions import db
from app.models import AuditLog, ClassAdvisor, School, StudentProfile, User


def make_app(**extra):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, **extra})
    with app.app_context():
        db.create_all()
        for username, role, name in (("wk-admin", "admin", "測試管理員"), ("wk-teacher", "teacher", "測試導師"),
                                     ("wk-staff", "staff", "測試科助"), ("199534901", "student", "測試學生")):
            user = User(username=username, display_name=name, role=role)
            user.set_password("test-password-1")
            db.session.add(user)
        db.session.flush()
        student = User.query.filter_by(username="199534901").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="199534901", class_name="資管科三甲",
                                      admission_year=113))
        db.session.commit()
    return app


def login(app, username="wk-admin", password="test-password-1"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": password})
    return client


def test_admin_resets_password_and_temp_password_works_once_shown():
    app = make_app()
    client = login(app)
    with app.app_context():
        student_id = User.query.filter_by(username="199534901").one().id
    response = client.post(f"/admin/accounts/{student_id}/reset-password")
    assert response.status_code == 302
    page = client.get("/admin/accounts").get_data(as_text=True)
    temp = re.search(r'data-temp-password[^>]*>([^<]+)<', page).group(1)
    assert len(temp) == 12
    # 只顯示一次
    assert "data-temp-password" not in client.get("/admin/accounts").get_data(as_text=True)
    # 舊密碼失效、臨時密碼可登入，並留操作紀錄（不記密碼）
    with app.app_context():
        student = db.session.get(User, student_id)
        assert not student.check_password("test-password-1") and student.check_password(temp)
        log = AuditLog.query.filter_by(action="account.reset_password").one()
        assert temp not in str(log.detail_json)


def test_admin_can_type_new_password_when_resetting():
    """12-03 使用者：重設密碼可以自己輸入；不合規則不改，留空照舊產生臨時密碼。"""
    app = make_app()
    client = login(app)
    with app.app_context():
        student_id = User.query.filter_by(username="199534901").one().id
    assert client.post(f"/admin/accounts/{student_id}/reset-password", data={"new_password": "短1a"}).status_code == 302
    page = client.get("/admin/accounts").get_data(as_text=True)
    assert "沒有重設" in page and "data-temp-password" not in page
    with app.app_context():
        assert db.session.get(User, student_id).check_password("test-password-1")
    client.post(f"/admin/accounts/{student_id}/reset-password", data={"new_password": "Kn-review-2026"})
    page = client.get("/admin/accounts").get_data(as_text=True)
    assert "新密碼：" in page and "Kn-review-2026" in page
    # 輸入框的提示要寫成 \n（真的換行會讓整段程式語法錯誤、輸入框跳不出來）
    assert "舊密碼會立刻失效。\\n\\n輸入新密碼" in page
    with app.app_context():
        assert db.session.get(User, student_id).check_password("Kn-review-2026")
        log = AuditLog.query.filter_by(action="account.reset_password").one()
        assert "Kn-review-2026" not in str(log.detail_json)


def test_admin_cannot_reset_own_password_and_others_cannot_reset():
    app = make_app()
    with app.app_context():
        admin_id = User.query.filter_by(username="wk-admin").one().id
        student_id = User.query.filter_by(username="199534901").one().id
    assert login(app).post(f"/admin/accounts/{admin_id}/reset-password").status_code == 400
    assert login(app, "wk-staff").post(f"/admin/accounts/{student_id}/reset-password").status_code in (302, 401, 403)


def test_account_list_shows_class_confirm_and_hides_two_factor_tag_when_switched_off():
    app = make_app()
    page = login(app).get("/admin/accounts").get_data(as_text=True)
    assert 'data-class-name>資管科三甲' in page
    assert "確定要停用" in page and "重設密碼" in page
    assert "data-two-factor-status" not in page  # 雙重驗證預設在功能開關隱藏
    # 角色依身分排序：管理員、科辦、導師、學生
    order = [page.index(name) for name in ("測試管理員", "測試科助", "測試導師", "測試學生")]
    assert order == sorted(order)
    # 導師帳號不再出現科辦職稱下拉
    teacher_block = page.split('測試導師')[1].split('</li>')[0]
    assert 'name="job_title"' not in teacher_block


def test_school_legal_name_matches_directory():
    from app.services import school_directory
    assert school_directory.canonical_name("慈濟學校財團法人慈濟大學") == "慈濟大學"
    assert school_directory.canonical_name("財團法人某某大學") == "某某大學"
    app = make_app()
    with app.app_context():
        db.session.add(School(name="慈濟大學", region="東部", city="花蓮縣"))
        db.session.commit()
        lookup = school_directory.by_name()
        assert lookup.get("慈濟學校財團法人慈濟大學").name == "慈濟大學"
        assert "慈濟學校財團法人慈濟大學" in lookup


def test_security_check_does_not_call_keyless_ai_enabled_and_merges_two_factor():
    from app.services import security_check
    app = make_app(AI_ENABLED=True, AI_PROVIDER="gemini", AI_API_KEY="", DEMO_ACCOUNTS=[("x", "y")])
    with app.app_context():
        items = {item["key"]: item for item in security_check.run()}
    assert items["external_ai"]["status"] == "ok" and "不會送出" in items["external_ai"]["text"]
    assert items["demo_mode"]["status"] == "bad"  # 有快速登入就是展示站
    assert "admin_two_factor" not in items and "雙重驗證" == items["two_factor_required"]["label"]
    app2 = make_app(AI_ENABLED=True, AI_PROVIDER="gemini", AI_API_KEY="fake-key-for-test")
    with app2.app_context():
        assert {i["key"]: i for i in security_check.run()}["external_ai"]["status"] == "warn"


def test_classes_page_shows_student_count_and_unassigned_classes():
    app = make_app()
    client = login(app)
    page = client.get("/admin/classes").get_data(as_text=True)
    assert "還沒有導師的班級：資管科三甲" in page
    with app.app_context():
        teacher = User.query.filter_by(username="wk-teacher").one()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科三乙", school_year=115))
        db.session.commit()
    page = client.get("/admin/classes").get_data(as_text=True)
    assert "data-class-empty" in page  # 打錯的班名沒有學生
    assert "確定" not in page or "移除" in page


def test_classes_page_marks_assignment_of_another_school_year():
    """12-03 使用者：指派時學年度填成入學年度（111），導師其實看不到學生、警告也還在，畫面要標出來。"""
    from datetime import date

    from app.services.journey_service import academic_year_of

    app = make_app()
    client = login(app)
    with app.app_context():
        year = academic_year_of(date.today())
        teacher = User.query.filter_by(username="wk-teacher").one()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科三甲", school_year=year - 4))
        db.session.commit()
    page = client.get("/admin/classes").get_data(as_text=True)
    assert "data-advisor-other-year" in page and "還沒有導師的班級：資管科三甲" in page
    assert "data-assign-year" in page and 'name="school_year"' not in page
    with app.app_context():
        teacher = User.query.filter_by(username="wk-teacher").one()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科三甲", school_year=year))
        db.session.commit()
    page = client.get("/admin/classes").get_data(as_text=True)
    assert "還沒有導師的班級：資管科三甲" not in page and page.count("data-advisor-other-year") == 1


def test_audit_log_links_user_and_shows_chinese_target():
    app = make_app()
    client = login(app)
    with app.app_context():
        student = User.query.filter_by(username="199534901").one()
        db.session.add(AuditLog(user_id=student.id, action="package_review.request",
                                target_type="package_review", target_id=1))
        db.session.commit()
        sid = student.id
    page = client.get("/admin/audit-logs").get_data(as_text=True)
    assert f"/admin/accounts?uid={sid}" in page
    assert "備審送審 #1" in page and ">package_review #1<" not in page
    filtered = client.get(f"/admin/accounts?uid={sid}").get_data(as_text=True)
    assert "測試學生" in filtered and "測試導師" not in filtered


def test_sidebar_highlights_batch_page_and_hides_unused_match_filters():
    app = make_app()
    page = login(app).get("/admin/accounts/batch-students").get_data(as_text=True)
    assert "/admin/match-filters" not in page
    assert 'href="/admin/accounts/batch-students" aria-current="page"' in page
    assert 'href="/admin/accounts" aria-current="page"' not in page


def test_admin_creates_single_student_with_temp_password():
    app = make_app()
    client = login(app)
    bad = client.post("/admin/accounts/student", data={"student_no": "12", "display_name": "", "class_name": "",
                                                       "admission_year": "113"})
    assert bad.status_code == 302
    page = client.get("/admin/accounts").get_data(as_text=True)
    assert "學號請填 9 碼數字" in page
    client.post("/admin/accounts/student", data={"student_no": "199534902", "display_name": "測試轉學生",
                                                 "class_name": "資管科三甲", "admission_year": "113"})
    page = client.get("/admin/accounts").get_data(as_text=True)
    temp = re.search(r'data-temp-password[^>]*>([^<]+)<', page).group(1)
    assert "已建立 測試轉學生" in page
    with app.app_context():
        user = User.query.filter_by(username="199534902").one()
        assert user.check_password(temp) and user.student_profile.class_name == "資管科三甲"
    # 重複學號擋下
    client.post("/admin/accounts/student", data={"student_no": "199534902", "display_name": "重複",
                                                 "class_name": "資管科三甲", "admission_year": "113"})
    assert "這個學號已經有帳號了" in client.get("/admin/accounts").get_data(as_text=True)


def test_settings_moved_off_dashboard_to_general_settings_page():
    app = make_app()
    client = login(app)
    dashboard = client.get("/admin/dashboard").get_data(as_text=True)
    assert "data-check-dates" not in dashboard and "/admin/settings" in dashboard
    settings = client.get("/admin/settings").get_data(as_text=True)
    assert "data-check-dates" in settings and "data-email-notify-admin" in settings and "data-login-security" in settings
    assert 'href="/admin/settings" aria-current="page"' in settings
    response = client.post("/admin/email-notify", data={})
    assert "/admin/settings" in response.headers["Location"]


def test_feature_switch_is_simple_switch_without_text():
    app = make_app()
    page = login(app).get("/admin/feature-switches").get_data(as_text=True)
    assert 'class="pill-switch" type="submit" role="switch"' in page
    assert "data-switch-hint" not in page


def test_curriculum_page_shows_builtin_credit_rules():
    app = make_app()
    page = login(app).get("/admin/curriculum").get_data(as_text=True)
    assert "data-builtin-curriculum" in page and "111 學年度入學：總學分 220" in page


def test_account_status_is_label_not_button_and_disable_is_danger():
    """「啟用中」原本用 queue-badge，看起來像按鈕（教師端對話轉交；做法沿用 e13fa9fd）。"""
    app = make_app()
    client = login(app)
    html = client.get("/admin/accounts").get_data(as_text=True)
    listing = html.split('class="work-list admin-account-list"', 1)[1]
    assert 'class="account-state account-state--on" data-account-active-status>啟用中' in listing
    assert "queue-badge" not in listing
    assert 'account-toggle--danger" type="submit">停用</button>' in listing


def test_ocr_page_does_not_show_dev_laptop_model():
    app = make_app()
    html = login(app).get("/admin/ocr").get_data(as_text=True)
    assert "RTX 4060" not in html and "開發筆電" not in html and "有獨立顯示卡時一頁約 6 秒" in html


def test_dashboard_has_start_here_guide_and_admin_pages_have_tour_steps():
    app = make_app()
    client = login(app)
    html = client.get("/admin/dashboard").get_data(as_text=True)
    assert "data-admin-guide" in html and "從這裡開始" in html
    assert "/admin/accounts/batch-students" in html and "/admin/classes" in html and "/admin/settings" in html
    for path in ("/admin/settings", "/admin/security-check", "/admin/login-logs", "/admin/ai-runs",
                 "/admin/accounts/batch-students"):
        assert 'data-tour="' in client.get(path).get_data(as_text=True), path


def test_tour_declined_is_remembered_on_server_for_every_role():
    app = make_app()
    for username in ("wk-admin", "199534901"):
        client = login(app, username)
        page = client.get("/admin/dashboard" if username == "wk-admin" else "/student/dashboard").get_data(as_text=True)
        assert "data-tour-declined-url" in page and "data-tour-quiet" not in page
        assert client.post("/assistant/tour-declined").get_json() == {"ok": True}
        client.post("/assistant/tour-declined")  # 按兩次也只存一筆
        page = client.get("/admin/dashboard" if username == "wk-admin" else "/student/dashboard").get_data(as_text=True)
        assert "data-tour-quiet" in page
    from app.models import SystemSetting
    with app.app_context():
        assert SystemSetting.query.filter(SystemSetting.key.like("tour_declined:%")).count() == 2
