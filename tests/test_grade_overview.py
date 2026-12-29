"""年級總覽（評審意見 5b，2026-11-10）：科辦與管理員看專一到專五，只算已確認資料。合成假資料。"""
from datetime import date

from app import create_app
from app.extensions import db
from app.models import CredentialRecord, LearningCourseRecord, Portfolio, SourceDocument, StudentProfile, User
from app.services import grade_overview

TODAY = date(2026, 11, 10)  # 115 學年度：111 入學是專五、115 入學是專一


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for username, role in (("staff", "staff"), ("adm", "admin"), ("tea", "teacher")):
            user = User(username=username, display_name=username, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app


def student(no, year):
    user = User(username=no, display_name=no, role="student")
    user.set_password("pw")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=no, admission_year=year))
    db.session.flush()
    return user


def course(user, score, credits=3, status="confirmed"):
    db.session.add(LearningCourseRecord(student_id=user.id, course_name="國文", normalized_course_name="國文",
                                        credits=credits, score=score, confirmation_status=status))


def test_counts_by_grade_only_confirmed():
    app = make_app()
    with app.app_context():
        senior_a, senior_b = student("111000001", 111), student("111000002", 111)
        freshman = student("115000001", 115)
        student("000000009", None)  # 沒有入學學年度
        course(senior_a, 80)
        course(senior_a, 50)  # 不及格：算平均、不算學分
        course(senior_b, 90)
        course(senior_b, 100, status="draft")  # 未確認不算
        course(freshman, 70, credits=2)
        db.session.add(CredentialRecord(student_id=senior_a.id, credential_name="電腦軟體應用丙級",
                                        confirmation_status="confirmed"))
        db.session.add(CredentialRecord(student_id=senior_b.id, credential_name="網頁設計丙級",
                                        confirmation_status="pending"))
        db.session.add(Portfolio(student_id=senior_a.id, title="資訊競賽佳作", category="competition", status="confirmed"))
        db.session.add(Portfolio(student_id=senior_a.id, title="迎新服務", category="service", status="confirmed"))
        db.session.add(Portfolio(student_id=senior_b.id, title="草稿競賽", category="competition", status="draft"))
        db.session.add(SourceDocument(owner_id=freshman.id, document_type="credential", display_name="a.jpg",
                                      file_path="x", sha256="0" * 64, status="confirmed"))
        db.session.commit()
        result = grade_overview.build(TODAY)
        rows = {row["grade"]: row for row in result["rows"]}
        assert result["total"] == 4 and result["unknown_grade"] == 1
        assert rows[5]["students"] == 2 and rows[5]["average_score"] == round((80 + 50 + 90) / 3, 1)
        assert rows[5]["average_credits"] == 3.0  # 及格 6 學分 / 2 人
        assert rows[5]["credentials"] == 1 and rows[5]["awards"] == 1 and rows[5]["experiences"] == 1
        assert rows[1]["students"] == 1 and rows[1]["uploads"] == 1 and rows[1]["average_score"] == 70
        assert rows[3]["students"] == 0 and rows[3]["average_score"] is None


def test_page_for_staff_and_admin_only():
    app = make_app()
    for username in ("staff", "adm"):
        client = app.test_client()
        client.post("/login", data={"username": username, "password": "pw"})
        page = client.get("/grade-overview")
        assert page.status_code == 200 and "data-grade-overview" in page.get_data(as_text=True)
        assert 'href="/grade-overview"' in client.get("/grade-overview").get_data(as_text=True)
    teacher = app.test_client()
    teacher.post("/login", data={"username": "tea", "password": "pw"})
    assert teacher.get("/grade-overview").status_code == 403


def test_award_category_counts_as_awards():
    app = make_app()
    with app.app_context():
        senior = student("111000001", 111)
        db.session.add(Portfolio(student_id=senior.id, title="測試獎狀", category="award", status="confirmed"))
        db.session.commit()
        rows = {row["grade"]: row for row in grade_overview.build(TODAY)["rows"]}
        assert rows[5]["awards"] == 1 and rows[5]["experiences"] == 0


# ---- 12-28 每欄最高格與頁首一句重點（畫面檔裡算；以下皆僅為測試資料） ----
import re


def _page(app, username="staff"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client.get("/grade-overview").get_data(as_text=True)


def _cells(html, grade):
    """回傳某年級那一列的每一格：（是不是最高格, 格子裡的字）。"""
    row = re.search(r'<tr data-grade="%d">(.*?)</tr>' % grade, html, re.S).group(1)
    return [("data-top" in attrs, re.sub(r"<[^>]+>", "", body).strip())
            for attrs, body in re.findall(r"<td([^>]*)>(.*?)</td>", row, re.S)]


def _seed_two_grades():
    """專五 2 人 3 張證照、平均 80 分；專一 1 人 1 張證照、平均 90 分、1 個上傳檔。僅為測試資料。"""
    senior_a, senior_b = student("111000001", 111), student("111000002", 111)
    freshman = student("115000001", 115)
    course(senior_a, 70)
    course(senior_b, 90)
    course(freshman, 90, credits=2)
    for owner, name in ((senior_a, "測試證照甲"), (senior_a, "測試證照乙"), (senior_b, "測試證照丙"), (freshman, "測試證照丁")):
        db.session.add(CredentialRecord(student_id=owner.id, credential_name=name, confirmation_status="confirmed"))
    db.session.add(SourceDocument(owner_id=freshman.id, document_type="credential", display_name="a.jpg",
                                  file_path="x", sha256="0" * 64, status="confirmed"))
    db.session.commit()


def test_top_cells_and_lead_sentence_match_numbers(monkeypatch):
    app = make_app()
    with app.app_context():
        _seed_two_grades()
        expected = {row["grade"]: row for row in grade_overview.build(TODAY)["rows"]}
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert expected[5]["credentials"] == 3 and expected[5]["credentials_per_student"] == 1.5
    lead = re.sub(r"<[^>]+>", "", re.search(r"<p class=\"go-lead\" data-grade-lead>(.*?)</p>", html, re.S).group(1))
    assert "證照最多：專五（2 人共 3 張，平均每人 1.5 張）" in lead
    assert "平均成績最高" not in html  # 12-28 驗收後拿掉：同分時看不出誰領先
    senior, freshman = _cells(html, 5), _cells(html, 1)
    # 欄位順序：人數、平均成績、每人平均及格學分、證照、獎項、其他經歷、已確認上傳檔案
    assert senior[0] == (False, "2 人")  # 人數不標最高
    assert senior[1][0] is False and freshman[1] == (True, "90.0最高")
    assert senior[2] == (False, "3.0") and freshman[2] == (False, "2.0")  # 每人平均及格學分一定高年級高，不標
    assert senior[3] == (True, "3（1.5）最高") and freshman[3] == (False, "1（1.0）")
    assert senior[4] == (False, "0") and freshman[4] == (False, "0")  # 整欄都是 0 不標
    assert freshman[6] == (True, "1最高") and senior[6] == (False, "0")
    # 沒有學生的年級不會被標
    assert not any(top for top, _ in _cells(html, 3))
    assert html.count("data-top") == 3
    # 圖例那一行要留在畫面上（共用腳本會把小字說明收進「?」，加 data-no-tip 才不會被藏）
    legend = re.search(r"<p[^>]*data-grade-legend[^>]*>", html).group(0)
    assert "data-no-tip" in legend and "有兩個以上年級相同時不標" in html
    assert "延畢生也算在這裡" in re.search(r'<tr data-grade="5">(.*?)</th>', html, re.S).group(1)
    assert "data-grade5-note" not in re.search(r'<tr data-grade="1">(.*?)</tr>', html, re.S).group(1)


def test_tie_marks_no_grade_and_lead_says_same(monkeypatch):
    app = make_app()
    with app.app_context():
        for owner in (student("111000001", 111), student("115000001", 115)):
            db.session.add(CredentialRecord(student_id=owner.id, credential_name="測試證照", confirmation_status="confirmed"))
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert not _cells(html, 5)[3][0] and not _cells(html, 1)[3][0]  # 同分都不標
    assert "data-top" not in html and "淡色底粗體" not in html.split("</style>")[1]
    lead = re.sub(r"<[^>]+>", "", re.search(r"data-lead-credentials>(.*?)</span>", html, re.S).group(1))
    assert lead == "證照最多：專一、專五 2 個年級相同（各 1 張），表格裡不另外標「最高」"
    assert "data-lead-score" not in html  # 沒有成績就不寫成績那半句


def test_empty_data_shows_plain_sentence_and_no_lead():
    app = make_app()
    html = _page(app)
    assert "data-grade-lead" not in html and "data-top" not in html and "go-top__tag" not in html.split("</style>")[1]
    assert "data-grade-empty" in html and "目前沒有可以分年級的在學學生" in html
    assert "淡色底粗體" not in html.split("</style>")[1]


def test_students_without_confirmed_data_get_second_empty_sentence(monkeypatch):
    app = make_app()
    with app.app_context():
        student("111000001", 111)
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert "data-grade-lead" not in html and "data-top" not in html
    assert "各年級都還沒有學生確認過的證照" in html


def test_grade_links_only_for_chief(monkeypatch):
    app = make_app()
    with app.app_context():
        _seed_two_grades()
        chief = User(username="chief", display_name="測試主任（僅為測試資料）", role="staff", job_title="主任")
        chief.set_password("pw")
        db.session.add(chief)
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app, "chief")
    assert 'href="/staff/students?grade=1" data-grade-link' in html
    assert "grade=3" not in html  # 沒有學生的年級不給連結
    # 12-28 大測試 F-29：專五改成也給連結，旁邊註明名單不含延畢生（原本怕人數對不上所以不連）
    assert 'href="/staff/students?grade=5" data-grade-link' in html
    assert html.count("data-grade-link>") == 2
    hint = re.search(r"<p[^>]*data-grade-link-hint[^>]*>(.*?)</p>", html, re.S).group(1)
    assert "點年級名稱" in hint and "點進去的名單不含" in hint
    assert "名單不含延畢生" in re.search(r"<span[^>]*data-grade5-note>(.*?)</span>", html, re.S).group(1)
    assert "名單不含延畢生" not in _page(app, "staff")  # 不能進名單頁的人只寫「延畢生也算在這裡」
    assert "data-grade-link-hint" not in _page(app, "staff")  # 不能點的人不寫這一句
    assert "data-grade-link" not in _page(app, "adm")  # 管理員進不去那一頁，不給連結


def test_scores_without_credentials_have_no_lead(monkeypatch):
    """只有成績、沒有證照：頁首不寫重點句，改寫白話說明；成績那一欄的最高格照標。僅為測試資料。"""
    app = make_app()
    with app.app_context():
        course(student("111000001", 111), 88)
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert "data-grade-lead" not in html and "各年級都還沒有學生確認過的證照" in html
    assert _cells(html, 5)[1] == (True, "88.0最高")
    note = re.search(r"<p[^>]*data-grade-note>(.*?)</p>", html, re.S).group(1)
    assert "標「最高」的是平均成績這1欄" in note and "data-grade-empty" not in html


def test_awards_only_lead_matches_table(monkeypatch):
    """有學生、沒有成績與證照、只有獎項：頁首要說表格標的是獎項，不能只寫「沒有寫哪個年級最多」。僅為測試資料。"""
    app = make_app()
    with app.app_context():
        senior = student("111000001", 111)
        student("115000001", 115)
        db.session.add(Portfolio(student_id=senior.id, title="測試獎狀", category="award", status="confirmed"))
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert _cells(html, 5)[4] == (True, "1最高") and html.count("data-top") == 1
    note = re.search(r"<p[^>]*data-grade-note>(.*?)</p>", html, re.S).group(1)
    assert "各年級都還沒有學生確認過的證照" in note and "標「最高」的是獎項這1欄" in note
    assert "data-grade-empty" not in html and "淡色底粗體" in html.split("</style>")[1]


def test_same_average_score_marks_nobody(monkeypatch):
    """三個年級平均成績四捨五入後相同：都不標最高，頁首也不寫。僅為測試資料。"""
    app = make_app()
    with app.app_context():
        for no, year, score in (("111000001", 111, 80.04), ("113000001", 113, 80.0), ("115000001", 115, 79.96)):
            course(student(no, year), score)
        db.session.commit()
    monkeypatch.setattr(grade_overview, "build", lambda today=None, _real=grade_overview.build: _real(TODAY))
    html = _page(app)
    assert [_cells(html, grade)[1] for grade in (5, 3, 1)] == [(False, "80.0")] * 3
    assert "data-top" not in html and "最高" not in re.search(r"<tbody>(.*?)</tbody>", html, re.S).group(1)
    assert "data-grade-note" not in html and "data-grade-empty" in html
