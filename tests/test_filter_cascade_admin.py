"""12-02 篩選連動（管理員端）：上層改了下一層只列成立的選項；網址帶矛盾條件就改回全部並說明，0 筆時說清楚原因。僅為測試資料。"""
import re
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, School, StudentProfile, User


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        rows = [("fc-admin", "admin", "測試管理員", None), ("fc-teacher", "teacher", "測試導師甲", None),
                ("fc-staff1", "staff", "測試科辦乙", "科助"), ("fc-staff2", "staff", "測試科辦丙", "主任"),
                ("fc-stu1", "student", "測試學生一", None), ("fc-stu2", "student", "測試學生二", None)]
        for name, role, display, title in rows:
            user = User(username=name, display_name=display, role=role, job_title=title)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.flush()
        for name, class_name, no in (("fc-stu1", "五資三孝", "990000001"), ("fc-stu2", "五資一孝", "990000002")):
            user = User.query.filter_by(username=name).first()
            db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=class_name, admission_year=113))
        db.session.commit()
    return app


def login(app):
    client = app.test_client()
    client.post("/login", data={"username": "fc-admin", "password": "pw-Test-1234"})
    return client


def flashes(html):
    return " ".join(re.findall(r'class="flash[^"]*"[^>]*>(.*?)</p>', html, re.S))


# ---- 帳號管理：身分→職稱、班級 ----

def test_accounts_subfilters_follow_role_and_carry_parent_attribute(app):
    client = login(app)
    staff = client.get("/admin/accounts?role=staff").get_data(as_text=True)
    assert 'name="job_title" data-cascade-parent="role"' in staff
    assert re.search(r'<option value="科助" data-p-role="staff">科助（1）</option>', staff)
    assert 'name="class_name" data-cascade-parent="role"' not in staff
    students = client.get("/admin/accounts?role=student").get_data(as_text=True)
    # 班級依年級數字排：一年級在三年級前面
    assert students.index('data-p-role="student">五資一孝（1）') < students.index('data-p-role="student">五資三孝（1）')
    picked = client.get("/admin/accounts?role=student&class_name=五資三孝").get_data(as_text=True)
    assert "測試學生一" in picked and "測試學生二" not in picked


def test_accounts_contradiction_is_reset_with_explanation(app):
    client = login(app)
    html = client.get("/admin/accounts?role=teacher&job_title=科助").get_data(as_text=True)
    assert "職稱已改回「全部」：「科助」不在「導師」裡" in flashes(html)
    assert "測試導師甲" in html


def test_accounts_zero_rows_with_search_and_role_says_why(app):
    client = login(app)
    html = client.get("/admin/accounts?role=teacher&q=學生一").get_data(as_text=True)
    assert "導師裡沒有符合「學生一」的帳號" in html and "全部身分裡有 1 筆" in html
    assert "改回全部身分" in html
    # 0 筆的身分不列（管理員、導師都有；搜尋「學生」時只剩學生）
    searched = client.get("/admin/accounts?q=測試學生").get_data(as_text=True)
    assert "role=teacher" not in searched.split('aria-label="依角色篩選"')[1].split("</nav>")[0]


# ---- 操作紀錄：期間→動作 ----

def test_audit_action_options_carry_periods_and_bad_action_is_reset(app):
    client = login(app)
    html = client.get("/admin/audit-logs").get_data(as_text=True)
    assert 'name="action" data-cascade-parent="days"' in html
    assert re.search(r'data-p-days="7\|30\|0"', html)  # 剛登入的紀錄三個期間都有
    bad = client.get("/admin/audit-logs?action=no.such.action").get_data(as_text=True)
    assert "動作已改回「全部」" in flashes(bad)
    empty = client.get("/admin/audit-logs?role=student").get_data(as_text=True)
    assert "學生在最近 7 天沒有操作紀錄" in empty and "改回全部角色" in empty


# ---- AI 執行紀錄：功能→結果 ----

def test_ai_runs_feature_with_no_runs_is_reset(app):
    client = login(app)
    html = client.get("/admin/ai-runs?feature=transcript&result=failed").get_data(as_text=True)
    assert "功能已改回「全部」" in flashes(html)
    assert "data-run-empty" in html


# ---- 使用者回報：狀態 ----

def test_feedback_unknown_status_is_reset(app):
    client = login(app)
    html = client.get("/admin/feedback?status=不存在的狀態").get_data(as_text=True)
    assert "狀態已改回「全部」" in flashes(html)


# ---- 系統維護：分類→搜尋 ----

def test_maintenance_category_counts_follow_search_and_zero_explains(app):
    client = login(app)
    bad = client.get("/admin/maintenance?role=Z").get_data(as_text=True)
    assert "分類已改回「全部」" in flashes(bad)
    html = client.get("/admin/maintenance?q=帳號管理").get_data(as_text=True)
    counts = html.split('class="maint-counts"')[1].split("</p>")[0]
    assert "role=S" not in counts  # 學生分類沒有「帳號管理」，0 個不列
    assert "q=" in counts  # 點分類保留搜尋文字
    none = client.get("/admin/maintenance?role=S&q=帳號管理").get_data(as_text=True)
    assert "裡沒有符合「帳號管理」的頁面" in none and "改搜全部分類" in none


# ---- 學校資料：地區→縣市 ----

def test_schools_city_follows_region_and_contradiction_is_reset(app):
    with app.app_context():
        for name, region, city, lat, lon in (("測試北校", "北部", "臺北市", 25.0, 121.5),
                                             ("測試中校", "中部", "臺中市", 24.1, 120.6),
                                             ("測試北二校", "北部", "新北市", 25.0, 121.4),
                                             ("測試南校", "南部", "高雄市", 22.6, 120.3)):  # 超過 3 所才有篩選列
            db.session.add(School(name=name, region=region, city=city, latitude=lat, longitude=lon))
        db.session.commit()
    client = login(app)
    html = client.get("/admin/schools").get_data(as_text=True)
    assert 'name="city" data-school-city data-cascade-parent="region"' in html
    assert '<option value="臺中市" data-p-region="中部">臺中市（1）</option>' in html
    bad = client.get("/admin/schools?region=北部&city=臺中市").get_data(as_text=True)
    assert "縣市已改回「全部」：「臺中市」不在「北部」裡" in flashes(bad)
    assert '<option value="北部" selected>' in bad


# ---- 導師班級：班級依年級排 ----

def test_class_assignment_lists_classes_in_grade_order(app):
    client = login(app)
    html = client.get("/admin/classes").get_data(as_text=True)
    datalist = html.split('id="class-names"')[1].split("</datalist>")[0]
    assert datalist.index("五資一孝") < datalist.index("五資三孝")


# ---- 登入紀錄：件數依搜尋 ----

def test_login_log_counts_follow_search(app):
    client = login(app)
    html = client.get("/admin/login-logs?q=不存在的帳號zz").get_data(as_text=True)
    assert "沒有帳號含「不存在的帳號zz」的登入紀錄" in html


# ---- 12-03 使用者：班級下拉多一項「沒有班級」，列出還沒排班的學生 ----

def test_accounts_class_filter_lists_students_without_class(app):
    with app.app_context():
        for name, class_name, no in (("fc-stu3", None, "990000003"), ("fc-stu4", "", "990000004")):
            user = User(username=name, display_name=f"測試無班級{name[-1]}", role="student")
            user.set_password("pw-Test-1234")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=class_name, admission_year=113))
        db.session.commit()
    client = login(app)
    page = client.get("/admin/accounts?role=student").get_data(as_text=True)
    assert re.search(r'<option value="__none__"[^>]*data-no-class-option[^>]*>沒有班級（2）</option>', page)
    listed = client.get("/admin/accounts?role=student&class_name=__none__").get_data(as_text=True)
    assert "測試無班級3" in listed and "測試無班級4" in listed
    assert "測試學生一" not in listed and "測試學生二" not in listed
    assert "班級已改回" not in flashes(listed)
    assert re.search(r'<option value="__none__"[^>]*selected', listed)
    # 沒選學生身分時這個值不成立，改回全部並說明，不會默默列出別的東西
    other = client.get("/admin/accounts?role=teacher&class_name=__none__").get_data(as_text=True)
    assert "測試導師甲" in other
    # 每位學生「更多」裡的班級是下拉選單，只列現有班級（12-03 使用者：不用自己打字）
    block = re.search(r'(?s)<form[^>]*data-student-class>.*?</form>', listed).group(0)
    assert "data-student-class-select" in block and '<option value="五資三孝">五資三孝</option>' in block
    assert 'placeholder="例如 資管科三甲"' not in listed
    has_class = client.get("/admin/accounts?role=student&class_name=五資三孝").get_data(as_text=True)
    assert '<option value="五資三孝" selected>五資三孝</option>' in re.search(
        r'(?s)<form[^>]*data-student-class>.*?</form>', has_class).group(0)
