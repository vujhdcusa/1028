"""管理員批次新增學生：上傳 CSV／Excel → 預覽並標出錯誤 → 確認才建立 → 留操作紀錄。僅為測試資料（合成）。"""
import io
import re

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, User

HEADER = "學號,姓名,班級,入學學年度,學校信箱\n"
GOOD = (HEADER +
        "113534901,測試生甲,資管科三甲,113,\n"
        "113534902,測試生乙,資管科三甲,113,113534902@stu.ukn.edu.tw\n")


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("tea", "teacher"), ("stu", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def upload(client, content, name="students.csv", path="/admin/accounts/batch-students/preview"):
    data = content if isinstance(content, bytes) else content.encode("utf-8-sig")
    return client.post(path, data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def token_of(html):
    return re.search(r'name="token" value="([^"]+)"', html).group(1)


def login_ok(app, username, password):
    client = app.test_client()
    response = client.post("/login", data={"username": username, "password": password})
    return response.status_code == 302


def test_only_admin_can_open_batch_pages(app):
    for who in ("tea", "stu"):
        client = login(app, who)
        assert client.get("/admin/accounts/batch-students").status_code in (302, 403)
        assert upload(client, GOOD).status_code in (302, 403)
    assert app.test_client().get("/admin/accounts/batch-students").status_code in (302, 401, 403)
    assert login(app, "adm").get("/admin/accounts/batch-students").status_code == 200


def test_accounts_page_links_to_batch_page(app):
    html = login(app, "adm").get("/admin/accounts").get_data(as_text=True)
    assert "/admin/accounts/batch-students" in html


def test_sample_files_download_and_can_be_uploaded_back(app):
    admin = login(app, "adm")
    csv_resp = admin.get("/admin/accounts/batch-students/sample.csv")
    assert csv_resp.status_code == 200 and "僅為測試資料" in csv_resp.get_data(as_text=True)
    xlsx_resp = admin.get("/admin/accounts/batch-students/sample.xlsx")
    assert xlsx_resp.status_code == 200
    book = openpyxl.load_workbook(io.BytesIO(xlsx_resp.data))
    assert [c.value for c in book.active[1]][:4] == ["學號", "姓名", "班級", "入學學年度"]
    # 範例檔原樣上傳，預覽必須全部正確
    for name, data in (("sample.csv", csv_resp.data), ("sample.xlsx", xlsx_resp.data)):
        html = upload(admin, data, name).get_data(as_text=True)
        assert "data-row-error" not in html, name
        assert "data-row-ok" in html


def test_preview_does_not_create_anything(app):
    html = upload(login(app, "adm"), GOOD).get_data(as_text=True)
    assert html.count("data-row-ok") == 2
    with app.app_context():
        assert StudentProfile.query.count() == 0
        assert AuditLog.query.filter(AuditLog.action.like("admin.student_batch%")).count() == 0


def test_preview_flags_errors_per_row(app):
    with app.app_context():
        existing = User(username="113534909", display_name="已有", role="student", password_hash="x")
        db.session.add(existing)
        db.session.flush()
        db.session.add(StudentProfile(user_id=existing.id, student_no="113534909", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    content = (HEADER +
               "113534901,測試生甲,資管科三甲,113,\n"          # 正確
               "113534901,測試生重複,資管科三甲,113,\n"         # 檔內重複學號
               "113534909,測試生已有,資管科三甲,113,\n"         # 資料庫已有
               "12345,測試生短,資管科三甲,113,\n"                # 學號格式
               "113534903,,資管科三甲,113,\n"                    # 缺姓名
               "113534904,測試生班,,113,\n"                      # 缺班級
               "113534905,測試生年,資管科三甲,abc,\n"            # 入學學年度不是數字
               "113534906,測試生信,資管科三甲,113,a@gmail.com\n")  # 信箱網域錯
    html = upload(login(app, "adm"), content).get_data(as_text=True)
    assert html.count("data-row-ok") == 1
    assert html.count("data-row-error") == 7
    for hint in ("學號重複", "已經有帳號", "9 碼", "缺少姓名", "缺少班級", "入學學年度", "stu.ukn.edu.tw"):
        assert hint in html, hint


def test_missing_required_column_is_reported_and_blocks(app):
    html = upload(login(app, "adm"), "學號,姓名\n113534901,測試生甲\n").get_data(as_text=True)
    assert "缺少欄位" in html and "班級" in html
    assert "data-row-ok" not in html


def test_rejects_wrong_file_type_and_empty_file(app):
    admin = login(app, "adm")
    assert "不支援" in upload(admin, b"abc", "x.pdf").get_data(as_text=True)
    assert "沒有資料" in upload(admin, HEADER).get_data(as_text=True)


def test_excel_upload_is_previewed(app):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["學號", "姓名", "班級", "入學學年度", "學校信箱"])
    sheet.append([113534901, "測試生甲", "資管科三甲", 113, None])   # 學號是數字格式也要接受
    buf = io.BytesIO()
    book.save(buf)
    html = upload(login(app, "adm"), buf.getvalue(), "students.xlsx").get_data(as_text=True)
    assert html.count("data-row-ok") == 1 and "data-row-error" not in html


def test_confirm_creates_accounts_and_writes_one_audit_log(app):
    admin = login(app, "adm")
    token = token_of(upload(admin, GOOD).get_data(as_text=True))
    response = admin.post("/admin/accounts/batch-students/confirm", data={"token": token, "password": ""})
    assert response.status_code == 200
    assert "建立了 2 位" in response.get_data(as_text=True)
    with app.app_context():
        profile = StudentProfile.query.filter_by(student_no="113534901").one()
        assert profile.class_name == "資管科三甲" and profile.admission_year == 113
        user = db.session.get(User, profile.user_id)
        assert user.role == "student" and user.username == "113534901"
        assert user.email == "113534901@stu.ukn.edu.tw"      # 沒填信箱就用學號組出學校信箱（只用 Google 登入）
        logs = AuditLog.query.filter_by(action="admin.student_batch.create").all()
        assert len(logs) == 1 and logs[0].detail_json["created"] == 2
        assert "測試生甲" not in str(logs[0].detail_json) and "113534901" not in str(logs[0].detail_json)


def test_confirm_with_common_password_follows_password_policy(app):
    admin = login(app, "adm")
    token = token_of(upload(admin, GOOD).get_data(as_text=True))
    weak = admin.post("/admin/accounts/batch-students/confirm", data={"token": token, "password": "123"})
    assert weak.status_code == 400
    with app.app_context():
        assert StudentProfile.query.count() == 0
    token = token_of(upload(admin, GOOD).get_data(as_text=True))
    ok = admin.post("/admin/accounts/batch-students/confirm", data={"token": token, "password": "Start2026pw"})
    assert ok.status_code == 200
    assert login_ok(app, "113534901", "Start2026pw")


def test_confirm_skips_error_rows_and_token_is_single_use(app):
    admin = login(app, "adm")
    content = GOOD + "113534901,測試生重複,資管科三甲,113,\n"
    token = token_of(upload(admin, content).get_data(as_text=True))
    assert "建立了 2 位" in admin.post("/admin/accounts/batch-students/confirm", data={"token": token}).get_data(as_text=True)
    again = admin.post("/admin/accounts/batch-students/confirm", data={"token": token})
    assert again.status_code in (400, 404)
    with app.app_context():
        assert StudentProfile.query.count() == 2


def test_confirm_rechecks_database_and_rejects_bad_tokens(app):
    admin = login(app, "adm")
    token = token_of(upload(admin, GOOD).get_data(as_text=True))
    with app.app_context():                       # 預覽後、確認前，有人先建了同學號
        first = User(username="113534901", display_name="先到先建", role="student", password_hash="x")
        db.session.add(first)
        db.session.flush()
        db.session.add(StudentProfile(user_id=first.id, student_no="113534901", class_name="X", admission_year=113))
        db.session.commit()
    html = admin.post("/admin/accounts/batch-students/confirm", data={"token": token}).get_data(as_text=True)
    assert "建立了 1 位" in html and "略過 1" in html
    assert admin.post("/admin/accounts/batch-students/confirm", data={"token": "../../etc"}).status_code in (400, 404)


def test_preview_shows_ratio_bar_and_error_kinds(app):
    content = (HEADER + "113534901,測試生甲,資管科三甲,113,\n113534901,測試生重複,資管科三甲,113,\n"
               "113534903,,資管科三甲,113,\n113534904,,資管科三甲,113,\n")
    html = upload(login(app, "adm"), content).get_data(as_text=True)
    assert "seg-done" in html and "seg-fail" in html
    tally = re.search(r"data-error-tally.*?</ul>", html, re.S).group(0)
    assert "缺少姓名 <b>2</b>" in tally and "學號重複 <b>1</b>" in tally
    assert tally.index("缺少姓名") < tally.index("學號重複")   # 多的在前


def test_confirm_pressed_twice_at_once_does_not_show_500(app, monkeypatch):
    """12-02 報告前深度測試（管理員組）：確認建立連按兩次，兩個請求同時檢查都說「可以建立」，
    第二個寫入時撞到同一個學號，原本整頁 500。改成說明已經建立過。僅為測試資料。"""
    from app.services import student_batch_import as batch
    admin = login(app, "adm")
    token = token_of(upload(admin, GOOD).get_data(as_text=True))
    assert admin.post("/admin/accounts/batch-students/confirm", data={"token": token}).status_code == 200
    # 模擬第二個請求：它在第一個寫入前就檢查完（看不到已建立的帳號），預覽代碼也還沒被刪
    token = token_of(upload(admin, GOOD.replace("113534901", "113534981").replace("113534902", "113534982"))
                     .get_data(as_text=True))
    real_validate = batch.validate
    monkeypatch.setattr(batch, "validate", lambda rows: [dict(row, errors=[]) for row in real_validate(rows)])
    monkeypatch.setattr(batch, "load_preview", lambda admin_id, tok: [
        {"line": 2, "學號": "113534901", "姓名": "測試生甲", "班級": "資管科三甲", "入學學年度": "113", "學校信箱": ""}])
    res = admin.post("/admin/accounts/batch-students/confirm", data={"token": token})
    assert res.status_code == 409 and "已經建立" in res.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="113534901").count() == 1
