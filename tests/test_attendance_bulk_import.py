"""科辦一次匯入全班缺曠（使用者 2026-12-03）。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AttendanceSummary, AuditLog, StudentProfile, User

TAB = chr(9)


def table(*rows):
    return chr(10).join(TAB.join(str(cell) for cell in row) for row in rows)


@pytest.fixture
def setup():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        rows = [("chief", "staff", "主任"), ("assist", "staff", "科助"), ("other_staff", "staff", "其他行政人員"),
                ("t1", "teacher", None), ("s1", "student", None), ("s2", "student", None), ("s3", "student", None)]
        for name, role, title in rows:
            user = User(username=name, display_name={"s1": "王小明", "s2": "林小美", "s3": "張小華"}.get(name, name),
                        role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        ids = {u.username: u.id for u in User.query.all()}
        db.session.add(StudentProfile(user_id=ids["s1"], student_no="113534901", class_name="測試甲班", admission_year=113))
        db.session.add(StudentProfile(user_id=ids["s2"], student_no="113534902", class_name="測試甲班", admission_year=113))
        db.session.add(StudentProfile(user_id=ids["s3"], student_no="113534903", class_name="測試乙班", admission_year=113))
        db.session.commit()
    return app, ids


def login(app, username):
    client = app.test_client()
    path = "/login" if username.startswith("s") else "/staff/login"
    client.post(path, data={"username": username, "password": "pw"})
    return client


GOOD = table(("學號", "姓名", "曠課", "遲到", "事假", "病假"),
             ("113534901", "王小明", 2, 1, 0, 3),
             ("113534902", "林小美", 0, 0, 4, 0))


def test_preview_saves_nothing_and_confirm_saves_whole_class(setup):
    app, ids = setup
    chief = login(app, "chief")
    data = {"pasted": GOOD, "school_year": "114", "semester": "1", "class_name": "測試甲班"}
    page = chief.post("/staff/attendance-import", data={**data, "step": "preview"})
    html = page.get_data(as_text=True)
    assert page.status_code == 200 and "data-attendance-preview" in html and "王小明" in html and "林小美" in html
    with app.app_context():
        assert AttendanceSummary.query.count() == 0  # 預覽不存
    assert chief.post("/staff/attendance-import", data={**data, "step": "confirm"}).status_code == 302
    with app.app_context():
        first = AttendanceSummary.query.filter_by(student_id=ids["s1"], school_year=114, semester=1).one()
        assert first.totals == {"曠課": 2, "遲到": 1, "事假": 0, "病假": 3}
        assert AttendanceSummary.query.filter_by(student_id=ids["s2"]).one().totals["事假"] == 4
        log = AuditLog.query.filter_by(action="attendance.bulk_import").one()
        assert log.detail_json == {"students": 2, "rows": 2, "class_filter": True}  # 不記學號、姓名、數字


def test_bad_rows_are_listed_and_good_rows_still_save(setup):
    app, ids = setup
    chief = login(app, "chief")
    pasted = table(("學號", "姓名", "學年度", "學期", "曠課"),
                   ("113534901", "王小明", 114, "上", 2),
                   ("999999999", "不存在", 114, "上", 1),       # 沒有這個學號
                   ("113534902", "打錯名字", 114, "上", 1),     # 姓名對不上
                   ("113534903", "張小華", 114, "上", 1),       # 不是這個班
                   ("113534901", "王小明", 114, "上", 5),       # 同一人同學期重複
                   ("113534902", "林小美", 114, "下", "很多"))  # 不是數字
    data = {"pasted": pasted, "class_name": "測試甲班", "school_year": "", "semester": ""}
    html = chief.post("/staff/attendance-import", data={**data, "step": "preview"}).get_data(as_text=True)
    assert html.count("<li>第 ") == 5 and "找不到這個學號" in html and "姓名和系統不一樣" in html
    assert "不在「測試甲班」" in html and "出現兩次" in html
    assert "data-attendance-missing" in html and "林小美" in html  # 這個班還有誰沒在表格裡
    chief.post("/staff/attendance-import", data={**data, "step": "confirm"})
    with app.app_context():
        saved = AttendanceSummary.query.all()
        assert [(row.student_id, row.totals) for row in saved] == [(ids["s1"], {"曠課": 2})]


def test_existing_term_is_updated_and_other_labels_kept(setup):
    app, ids = setup
    with app.app_context():
        db.session.add(AttendanceSummary(student_id=ids["s1"], school_year=114, semester=1,
                                         totals={"曠課": 9, "至今缺課總時數": 30}))
        db.session.commit()
    chief = login(app, "chief")
    pasted = table(("學號", "曠課", "事假"), ("113534901", 1, 2))
    chief.post("/staff/attendance-import", data={"pasted": pasted, "school_year": "114", "semester": "1", "step": "confirm"})
    with app.app_context():
        row = AttendanceSummary.query.filter_by(student_id=ids["s1"]).one()
        assert row.totals == {"曠課": 1, "事假": 2, "至今缺課總時數": 30}


def test_missing_header_or_term_is_explained(setup):
    app, ids = setup
    chief = login(app, "chief")
    no_header = chief.post("/staff/attendance-import", data={"pasted": table(("113534901", 2)), "step": "preview"})
    assert no_header.status_code == 400 and "找不到標題列" in no_header.get_data(as_text=True)
    no_term = chief.post("/staff/attendance-import",
                         data={"pasted": table(("學號", "曠課"), ("113534901", 2)), "school_year": "114", "step": "preview"})
    assert no_term.status_code == 400 and "學期" in no_term.get_data(as_text=True)
    with app.app_context():
        assert AttendanceSummary.query.count() == 0


def test_comma_separated_text_also_works_and_template_downloads(setup):
    app, ids = setup
    chief = login(app, "chief")
    template = chief.get("/staff/attendance-import/template.csv")
    assert template.status_code == 200 and "學號,姓名,學年度,學期,曠課" in template.get_data(as_text=True)
    pasted = chr(10).join(["學號,學年度,學期,病假", "113534902,114,2,6"])
    chief.post("/staff/attendance-import", data={"pasted": pasted, "step": "confirm"})
    with app.app_context():
        row = AttendanceSummary.query.one()
        assert (row.student_id, row.school_year, row.semester, row.totals) == (ids["s2"], 114, 2, {"病假": 6})


def test_who_can_use_it(setup):
    app, ids = setup
    assert login(app, "assist").get("/staff/attendance-import").status_code == 200   # 科助預設可看全年級學生
    assert "匯入全班缺曠" in login(app, "chief").get("/staff/attendance-import").get_data(as_text=True)
    assert login(app, "other_staff").get("/staff/attendance-import").status_code == 403
    for name in ("t1", "s1"):
        response = login(app, name).post("/staff/attendance-import", data={"pasted": GOOD, "step": "confirm",
                                                                           "school_year": "114", "semester": "1"})
        assert response.status_code in (302, 401, 403)
    with app.app_context():
        assert AttendanceSummary.query.count() == 0


def test_source_label_tells_who_imported():
    """12-27：缺曠要看得出是誰匯入的；沒記的舊資料當成學生自己匯入。"""
    assert AttendanceSummary(source="staff").source_label == "科辦匯入"
    assert AttendanceSummary(source="student").source_label == AttendanceSummary().source_label == "學生自己匯入，未經學校核對"
