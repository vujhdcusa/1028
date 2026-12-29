"""12-28 大測試剩下的小瑕疵（管理員端）：A-13、A-14、A-15、A-16、A-17、A-18、A-19、A-20。假資料僅為測試資料。"""
import io
import re
from pathlib import Path
from urllib.parse import quote

import pytest

from app.extensions import db
from app.models import StudentProfile, User
from app.services import check_dates, staff_accounts, student_batch_import
from tests.test_admin_walkthrough_1126 import login, make_app

ROOT = Path(__file__).resolve().parents[1]


def _add_student(number, name, year, deferred=False):
    user = User(username=number, display_name=name, role="student")
    user.set_password("test-password-1")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=number, class_name="資管科測試班",
                                  admission_year=year, deferred_graduation=deferred))


# A-13：學生總數和五條年級長條加起來對不上時，圖下要寫出差的幾位
def test_a13_dashboard_says_how_many_students_are_outside_the_five_grades():
    app = make_app()
    client = login(app)
    assert "data-grade-other" not in client.get("/admin/dashboard").get_data(as_text=True)  # 對得起來就不寫
    with app.app_context():
        _add_student("199534902", "測試延畢生（僅為測試資料）", 108, deferred=True)
        _add_student("199534903", "測試延畢生二（僅為測試資料）", 107, deferred=True)
        db.session.commit()
    html = client.get("/admin/dashboard").get_data(as_text=True)
    note = re.search(r"<p[^>]*data-grade-other[^>]*>(.*?)</p>", html, re.S).group(1)
    assert "另有 2 位學生" in note and "五條加起來是 1 位，不是 3 位" in note


# A-14：折線圖最大值的數字不再和最上面那條線的右端疊在一起（圖往下讓出一排）
def test_a14_line_chart_max_label_sits_above_the_plot():
    html = login(make_app()).get("/admin/dashboard").get_data(as_text=True)
    svg = re.search(r'<svg class="achart__line".*?</svg>', html, re.S).group(0)
    label_y = int(re.search(r'<text class="achart__axis" x="290" y="(\d+)" text-anchor="end">最高', svg).group(1))
    top_line = min(int(y) for y in re.findall(r'<line class="achart__gridline"[^>]*y1="(\d+)"', svg))
    points = [float(p.split(",")[1]) for points in re.findall(r'points="([^"]*)"', svg) for p in points.split()]
    assert label_y <= top_line - 8          # 數字的底線在最上面那條線之上，中間留得下圓點
    assert min(points) >= top_line and max(points) <= 100   # 線不會畫進數字那一排


# A-15：同一頁統一叫「導師」
def test_a15_accounts_page_says_advisor_not_teacher():
    app = make_app()
    client = login(app)
    with app.app_context():
        with pytest.raises(ValueError) as error:
            staff_accounts.create(User.query.filter_by(username="wk-admin").one(), {"role": "nobody"}, "@example.test")
    assert "導師" in str(error.value) and "老師" not in str(error.value)
    html = client.get("/admin/accounts").get_data(as_text=True)
    assert "給老師身分" not in html and '<option value="teacher">導師</option>' in html
    assert "給導師身分" in (ROOT / "app/templates/admin_accounts.html").read_text(encoding="utf-8")


# A-16：搜尋框輸入 % 或 _ 當成一般文字，不是「任何字」
@pytest.mark.parametrize("q", ["%", "_", "%%", "\\"])
def test_a16_account_search_treats_wildcards_as_plain_text(q):
    client = login(make_app())
    html = client.get("/admin/accounts?q=" + quote(q)).get_data(as_text=True)
    assert "199534901" not in re.sub(r"<head.*?</head>", "", html, flags=re.S).replace(f'value="{q}"', "")


def test_a16_account_search_still_finds_by_part_of_text_and_literal_underscore():
    app = make_app()
    with app.app_context():
        user = User(username="wk_under", display_name="測試底線帳號（僅為測試資料）", role="staff")
        user.set_password("test-password-1")
        db.session.add(user)
        db.session.commit()
    client = login(app)
    assert "199534901" in client.get("/admin/accounts?q=9953").get_data(as_text=True)
    html = client.get("/admin/accounts?q=k_u").get_data(as_text=True)
    assert "wk_under" in html and "wk-teacher" not in html


# A-17：被擋的原因是拿「模擬今天」來比時，提示要講出模擬今天是哪一天
def test_a17_check_date_errors_name_the_simulated_today():
    app = make_app()
    with app.app_context():
        admin = User.query.filter_by(username="wk-admin").one()
        with pytest.raises(ValueError) as far:
            check_dates.save(admin, {"today": "2001-01-01", "first": "2027-03-01", "second": ""})
        assert "太遠了" in str(far.value) and "模擬今天" in str(far.value) and "2001-01-01" in str(far.value)
        with pytest.raises(ValueError) as past:
            check_dates.save(admin, {"today": "2035-01-01", "first": "2027-03-01", "second": ""})
        assert "已經過去" in str(past.value) and "2035-01-01" in str(past.value)
        with pytest.raises(ValueError) as plain:   # 沒設模擬今天：照原本的字，不多一句
            check_dates.save(admin, {"today": "", "first": "2020-03-01", "second": ""})
        assert "已經過去" in str(plain.value) and "模擬今天" not in str(plain.value)
        check_dates.save(admin, {"today": "2027-01-01", "first": "2027-03-01", "second": "2027-10-01"})  # 正常的照存


# A-18：提示只顯示一次，網址不帶字，也不能用網址塞字
def test_a18_settings_notice_shows_once_and_is_not_in_the_url():
    client = login(make_app())
    response = client.post("/admin/graduation/check-dates", data={"today": "", "first": "2020-03-01", "second": ""})
    assert response.status_code == 302 and "?" not in response.headers["Location"]
    assert "不能選已經過去的日子" in client.get("/admin/settings").get_data(as_text=True)
    assert "不能選已經過去的日子" not in client.get("/admin/settings").get_data(as_text=True)   # 重新整理就沒了
    for name in ("check_dates_error", "login_security_message", "login_security_error"):
        assert "網址塞的字" not in client.get(f"/admin/settings?{name}=" + quote("網址塞的字")).get_data(as_text=True)
    response = client.post("/admin/login-security", data={"networks": "10.9.9.0/24"})
    assert response.status_code == 302 and "?" not in response.headers["Location"]
    first, second = (client.get("/admin/settings").get_data(as_text=True) for _ in range(2))
    assert "不在這些網段裡" in first and "不在這些網段裡" not in second


def test_a18_curriculum_notice_shows_once_and_is_not_in_the_url():
    client = login(make_app())
    response = client.post("/admin/curriculum/upload", data={"year": "115", "file": (io.BytesIO(b"x"), "not-pdf.txt")},
                           content_type="multipart/form-data")
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/curriculum")
    assert "只接受 PDF" in client.get("/admin/curriculum").get_data(as_text=True)
    assert "只接受 PDF" not in client.get("/admin/curriculum").get_data(as_text=True)
    for name in ("error", "message"):
        assert "網址塞的字" not in client.get(f"/admin/curriculum?{name}=" + quote("網址塞的字")).get_data(as_text=True)


# A-19：編號是操作紀錄的流水號，清單上要寫清楚；還沒有回報時不寫
def test_a19_feedback_list_explains_why_numbers_do_not_start_from_one():
    client = login(make_app())
    assert "data-feedback-number-note" not in client.get("/admin/feedback").get_data(as_text=True)
    client.post("/feedback", data={"category": "建議", "text": "僅為測試資料"})
    html = client.get("/admin/feedback").get_data(as_text=True)
    assert "共 1 則" in html and "不是從 1 開始" in html


# A-20：全部是 0 的學號不能建帳號
def test_a20_all_zero_student_number_is_rejected():
    app = make_app()
    with app.app_context():
        row = {"學號": "000000000", "姓名": "測試學生（僅為測試資料）", "班級": "資管科測試班", "入學學年度": "113", "學校信箱": ""}
        assert "學號不能全部是 0" in student_batch_import._row_problems(row, {}, set(), set())
        row["學號"] = "100000000"
        assert student_batch_import._row_problems(row, {}, set(), set()) == []
