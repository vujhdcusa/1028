"""2026-12-28 大測試（管理員端 A-01～A-12）修正後的回歸測試。

帳號、學號、校系都是假資料（僅為測試資料）。
"""
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AdmissionRequirementItem, AuditLog, StudentProfile, User)
from app.services import student_batch_import as batch


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="b0-admin", display_name="測試管理員", role="admin")
        admin.set_password("test-password")
        db.session.add(admin)
        # 既有學生：信箱欄是空的（舊資料），他的學校信箱照規則是「學號@stu.ukn.edu.tw」
        old = User(username="113599001", display_name="測試學生甲", role="student")
        old.set_unknown_password()
        db.session.add(old)
        db.session.flush()
        db.session.add(StudentProfile(user_id=old.id, student_no="113599001", class_name="測試班", admission_year=113))
        db.session.add(AdmissionProgram(program_code="999001", admission_year=116, school_name="測試科技大學",
                                        department_name="正式系", admission_category="管理類四", status="published"))
        db.session.add(AdmissionProgram(program_code="999002", admission_year=115, school_name="測試科技大學",
                                        department_name="候選空白系", admission_category="管理類四", status="candidate"))
        half = AdmissionProgram(program_code="999003", admission_year=115, school_name="測試科技大學",
                                department_name="候選半套系", admission_category="管理類四", status="candidate")
        db.session.add(half)
        db.session.flush()
        db.session.add(AdmissionRequirementItem(rule_version_id=half.id, source_item_name="書面審查", weight_percent=40,
                                                mapping_status="pending"))
        db.session.commit()
    return app


def admin_client(app):
    client = app.test_client()
    client.post("/login", data={"username": "b0-admin", "password": "test-password"})
    return client


def program_id(app, department):
    with app.app_context():
        return AdmissionProgram.query.filter_by(department_name=department).one().id


def cards(page):
    return page.count("data-program-card data-program-text")


# ---- A-01：待辦卡點進去直接看到候選

def test_candidate_filter_only_lists_candidates_and_dashboard_card_links_to_it():
    app = make_app()
    client = admin_client(app)
    everything = client.get("/admin/programs").get_data(as_text=True)
    assert cards(everything) == 3
    only = client.get("/admin/programs?status=candidate").get_data(as_text=True)
    assert cards(only) == 2 and "正式系" not in only and "候選空白系" in only
    assert '<option value="candidate" selected>' in only
    waiting = client.get("/admin/programs?status=pending").get_data(as_text=True)
    assert cards(waiting) == 1 and "候選半套系" in waiting
    assert cards(client.get("/admin/programs?status=亂填").get_data(as_text=True)) == 3   # 不認得的值當成沒篩選
    home = client.get("/admin/dashboard").get_data(as_text=True)
    assert 'href="/admin/programs?status=candidate"' in home
    assert 'href="/admin/programs?status=pending"' in home


def test_candidate_filter_picks_year_with_most_candidates_when_list_is_too_long(monkeypatch):
    from app.routes import admin as admin_routes
    monkeypatch.setattr(admin_routes, "PROGRAMS_AT_ONCE", 2)      # 假裝校系很多：一次只列一個學年度
    app = make_app()
    client = admin_client(app)
    assert "正式系" in client.get("/admin/programs").get_data(as_text=True)                 # 沒篩選：照舊挑最新學年度
    page = client.get("/admin/programs?status=candidate").get_data(as_text=True)
    assert cards(page) == 2 and '<option value="115" selected>' in page                      # 有篩選：挑候選所在的 115


# ---- A-02：核准後留在原位並說明結果

def test_toggle_status_goes_back_to_same_filters_with_message():
    app = make_app()
    client = admin_client(app)
    pid = program_id(app, "候選半套系")
    page = client.get("/admin/programs?year=115&status=candidate").get_data(as_text=True)
    assert '<input type="hidden" name="year" value="115">' in page
    assert '<input type="hidden" name="status" value="candidate">' in page
    response = client.post(f"/admin/programs/{pid}/toggle-status",
                           data={"year": "115", "channel": "", "q": "測試", "page": "1", "status": "candidate"})
    assert response.status_code == 302
    where = response.headers["Location"]
    # 12-28 補：只看候選時，剛核准的那一筆已不在轉回的清單裡，網址不再帶 #program-編號（帶了也找不到卡片）
    assert "year=115" in where and "status=candidate" in where and "#" not in where
    after = client.get(where.split("#")[0]).get_data(as_text=True)
    assert "已核准 測試科技大學 候選半套系" in after
    # 改回候選也有說明；沒帶任何欄位（舊表單）照樣能用
    back = client.post(f"/admin/programs/{pid}/toggle-status")
    assert back.status_code == 302 and back.headers["Location"].startswith("/admin/programs?message=")
    assert "改回候選" in client.get(back.headers["Location"].split("#")[0]).get_data(as_text=True)


# ---- A-03：重複送出不能是 500

def test_duplicate_submit_of_new_student_shows_message_instead_of_500(monkeypatch):
    app = make_app()
    client = admin_client(app)

    def crash(actor, rows, password=None):
        raise IntegrityError("INSERT INTO users", {}, Exception("UNIQUE constraint failed: users.username"))

    monkeypatch.setattr(batch, "create_students", crash)     # 模擬兩次送出都通過檢查、第二次寫入撞到唯一鍵
    form = {"student_no": "115599002", "display_name": "測試學生乙", "class_name": "測試班", "admission_year": "115"}
    response = client.post("/admin/accounts/student", data=form)
    assert response.status_code == 302 and response.headers["Location"].endswith("#student-create")
    assert "這個學號已經有帳號了" in client.get("/admin/accounts").get_data(as_text=True)
    monkeypatch.undo()
    assert client.post("/admin/accounts/student", data=form).status_code == 302          # 正常送一次仍然建得起來
    with app.app_context():
        assert User.query.filter_by(username="115599002").count() == 1


# ---- A-04：數字合成一句、頁尾也能翻頁

def test_program_list_says_one_number_and_has_pager_at_bottom(monkeypatch):
    from app.routes import admin as admin_routes
    monkeypatch.setattr(admin_routes, "PROGRAMS_AT_ONCE", 1)
    app = make_app()
    page = admin_client(app).get("/admin/programs?year=115").get_data(as_text=True)
    assert "個校系，符合的有" not in page      # 舊的第二個數字
    assert "共 2 個校系，這頁是第 1–1 個（第 1／2 頁）" in page
    bottom = page.split("data-program-pager", 1)[1].split("</nav>", 1)[0]
    assert "第 1／2 頁" in bottom and "下一頁" in bottom and "page=2" in bottom
    second = admin_client(app).get("/admin/programs?year=115&page=2").get_data(as_text=True)
    assert "這頁是第 2–2 個（第 2／2 頁）" in second


# ---- A-05：沒有評分項目或加權不是 100% 的候選，核准前要確認

def test_approving_candidate_without_items_or_full_weight_asks_first():
    app = make_app()
    page = admin_client(app).get("/admin/programs?status=candidate").get_data(as_text=True)
    empty = page.split(f'id="program-{program_id(app, "候選空白系")}"', 1)[1].split("</form>", 1)[0]
    assert "還沒有任何評分項目" in empty and "confirm(this.dataset.ask)" in empty
    half = page.split(f'id="program-{program_id(app, "候選半套系")}"', 1)[1].split("</form>", 1)[0]
    assert "加權合計是 40%，不是 100%" in half and "confirm(this.dataset.ask)" in half


# ---- A-06：大數字要說是哪一年的、急不急

def test_dashboard_big_numbers_say_which_year_and_not_urgent():
    page = admin_client(make_app()).get("/admin/dashboard").get_data(as_text=True)
    assert "115 學年度系統自動整理回來或手動建立的校系" in page
    assert page.count("不用今天做完") >= 2


# ---- A-07：伺服器本機打錯管理員密碼也要出現在登入紀錄

def test_local_admin_wrong_password_is_listed_in_login_logs():
    app = make_app()
    with app.app_context():
        db.session.add(AuditLog(action="admin.login_failed_local", detail_json={"username": "b0-admin"}))
        db.session.commit()
        log_id = AuditLog.query.filter_by(action="admin.login_failed_local").one().id
    client = admin_client(app)
    page = client.get("/admin/login-logs?result=failed").get_data(as_text=True)
    assert "管理員登入密碼錯誤（伺服器本機）" in page
    assert client.get(f"/admin/login-logs/{log_id}").status_code == 200


# ---- A-09：不能把別人的學號信箱登記到新帳號

def test_school_email_of_another_student_number_is_rejected():
    app = make_app()
    row = {"line": 1, "學號": "115599003", "姓名": "測試學生丙", "班級": "測試班", "入學學年度": "115",
           "學校信箱": "113599001@stu.ukn.edu.tw"}
    with app.app_context():
        assert "這個信箱是別的學號的學校信箱，不能登記在這位學生身上" in batch.validate([row])[0]["errors"]
        assert batch.validate([dict(row, 學校信箱="115599003@stu.ukn.edu.tw")])[0]["errors"] == []    # 自己的學號信箱可以
        assert batch.validate([dict(row, 學校信箱="test.name@stu.ukn.edu.tw")])[0]["errors"] == []     # 不是學號的也可以
    client = admin_client(app)
    client.post("/admin/accounts/student", data={"student_no": "115599003", "display_name": "測試學生丙",
                                                 "class_name": "測試班", "admission_year": "115",
                                                 "school_email": "113599001@stu.ukn.edu.tw"})
    with app.app_context():
        assert User.query.filter_by(username="115599003").count() == 0


# ---- A-12：畫面上不出現給開發者看的字

def test_admin_pages_do_not_show_developer_wording():
    client = admin_client(make_app())
    settings = client.get("/admin/settings").get_data(as_text=True)
    assert "SMTP" not in settings and "自動化測試" not in settings
    assert "FEEDBACK_EMAIL" not in client.get("/admin/feedback").get_data(as_text=True)
    programs = client.get("/admin/programs").get_data(as_text=True)
    assert "之後由 Agent 擷取" not in programs and "種子資料" not in programs
