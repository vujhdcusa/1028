import re

from app import create_app
from app.extensions import db
from app.models import Portfolio, PortfolioSubmission, SubmissionAssignment, SystemSetting, User
from app.services.e_certificate_switch import KEY


def work_app(*, awards_enabled=False):
    app = create_app(
        {
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
        }
    )
    with app.app_context():
        db.create_all()
        if awards_enabled:
            db.session.add(SystemSetting(key=KEY, value="1"))
        student = User(username="work-student", display_name="Work Student", role="student")
        teacher = User(username="work-teacher", display_name="Work Teacher", role="teacher")
        staff = User(username="work-staff", display_name="Work Staff", role="staff")
        admin = User(username="work-admin", display_name="Work Admin", role="admin")
        for user in (student, teacher, staff, admin):
            user.set_password("test-password")
            db.session.add(user)
        db.session.flush()

        portfolio = Portfolio(
            student_id=student.id,
            title="Work layer submission",
            category="project",
        )
        db.session.add(portfolio)
        db.session.flush()
        submission = PortfolioSubmission(
            portfolio_id=portfolio.id,
            version_no=1,
            status="submitted",
        )
        db.session.add(submission)
        db.session.flush()
        db.session.add(SubmissionAssignment(submission_id=submission.id, teacher_id=teacher.id))
        db.session.commit()
    return app


def login(client, username):
    return client.post(
        "/login",
        data={"username": username, "password": "test-password"},
    )


def test_teacher_dashboard_hides_retired_project_review():
    # 2026-10-10 定案：專題共同審查不在本系統範圍。選單「我的審查」與首頁「專題審查指派」拿掉，
    # 舊指派資料與 review 路由保留（只藏畫面）。
    client = work_app().test_client()
    login(client, "work-teacher")

    response = client.get("/teacher/dashboard")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'data-page="work-dashboard"' in page
    assert 'data-work-role="teacher"' in page
    for retired in ('href="/teacher/reviews"', "我的審查", "專題審查指派", "Work layer submission", "給科辦參考的意見"):
        assert retired not in page
    side = page[page.index('<aside class="sidebar"'):page.index("</aside>")]
    labels = re.findall(r'<a class="sidebar__link[^"]*"[^>]*>(.*?)</a>', side, re.S)
    # 11-08 合併表單下載區（UC-28）；2026-11-21 工作台拆成四頁；2026-11-24 側欄改兩層分組；11-25 加行事曆、學期回顧入口
    assert [re.sub(r"<[^>]+>", "", label).strip() for label in labels] == ["工作台", "學生名單", "畢業門檻", "目標校系", "升學統計", "學期回顧", "學生自傳", "實習履歷", "表單下載", "查各校配分", "Agent 照什麼規則做", "行事曆"]  # 11-26 加「自傳與履歷」分組
    # 通知在右上工具列，帳號選單收怎麼操作、登出；字體大小在帳號選單內
    assert 'class="snav-bell"' in page and "account-menu__panel" in page
    assert client.get("/teacher/reviews").status_code == 200
    with client.application.app_context():
        assert SubmissionAssignment.query.count() == 1


def test_staff_dashboard_shows_only_staff_work_not_portfolio_submissions():
    # 2026-10-10 定案：科辦不看備審，「待處理送件／登錄共同結論」從畫面拿掉（舊資料保留）
    client = work_app(awards_enabled=True).test_client()
    login(client, "work-staff")

    response = client.get("/staff/dashboard")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'data-work-role="staff"' in page
    assert 'data-work-queue' in page
    assert "科辦工作台" in page
    # 12-02 走查第 31 項：「待核准電子獎狀」數字卡和清單重複已拿掉，清單本身還在
    assert 'id="staff-certificates"' in page and 'href="#staff-graduation"' not in page  # 11-09 畢業缺口改由教務處
    assert "Work layer submission" not in page
    assert "待處理送件" not in page and "共同結論" not in page


def test_admin_dashboard_exposes_system_overview():
    client = work_app().test_client()
    login(client, "work-admin")

    response = client.get("/admin/dashboard")

    assert response.status_code == 200
    assert b'data-page="admin-dashboard"' in response.data
    assert b'data-work-role="admin"' in response.data
    assert b'data-system-overview' in response.data
    page = response.get_data(as_text=True)
    assert 'data-admin-todos' in page
    # 舊送審流程（2026-10-10 拿掉）的字樣與英文狀態不能再出現
    for old in ("全部送件", "最近送件動態", "共同審查", "指派的審查", "Work layer submission", ">submitted<"):
        assert old not in page
    # 2026-11-30：電子獎狀改成預設開啟，科辦卡片會寫到它
    assert "科辦" in page and "表單" in page and "電子獎狀" in page


def test_staff_nav_has_workbench_and_no_e_certificate_even_when_switch_is_on():
    # 2026-11-24 使用者決定電子獎狀整個拿掉：開關打開，側欄也不列
    client = work_app(awards_enabled=True).test_client()
    login(client, 'work-staff')
    page = client.get('/staff/dashboard').get_data(as_text=True)
    side = page[page.index('<aside class="sidebar"'):page.index("</aside>")]
    assert '工作台' in side and '電子獎狀' not in side
    assert '登錄結果' not in page


def test_staff_and_admin_share_the_sidebar_shell():
    # 2026-11-24：老師、科辦、管理員同一套側欄＋上方細列；手機改抽屜
    for username, role in (("work-staff", "staff"), ("work-admin", "admin")):
        client = work_app().test_client()
        login(client, username)
        page = client.get(f"/{role}/dashboard").get_data(as_text=True)
        head = page[page.index("<header"):page.index("</header>")]
        assert 'class="topbar"' in head
        assert any(
            "data-sidebar-open" in button and 'aria-expanded="false"' in button and 'aria-controls="staff-sidebar"' in button
            for button in re.findall(r"<button[^>]+>", head)
        )
        assert 'id="account-menu-panel" hidden' in head and ">登出</button>" in head
