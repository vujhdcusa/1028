"""備審與學校指定表件「存到我的雲端」（使用者 2026-12-14 決定）。

學校指定的表由學生拿官方原檔自己填，所以系統只把「備審 Word」和「學校的空白原表」放進學生自己的 Google 雲端硬碟
（用學生自己的 Google 帳號授權），不收學生填好的表，也不另外存一份在系統裡。Google 全部用測試替身，不連網。
"""
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AuditLog, User
from app.services import google_docs_service, package_zip
from tests.test_autobiography_google_docs import (FakeGoogle, authorize, csrf, fake_google, login_with_draft,  # noqa: F401
                                                  make_app, program_id)

BLANK_FORM = b"PK\x03\x04" + b"[Content_Types].xml word/document.xml " * 3      # 假的學校空白表（docx 開頭）


class FakeDrive(FakeGoogle):
    def __init__(self):
        super().__init__()
        self.uploaded = []

    def upload_file(self, access_token, name, data, mime_type, folder_id=None):
        if self.fail:
            raise self.fail
        self.uploaded.append({"token": access_token, "name": name, "size": len(data), "mime": mime_type, "folder": folder_id})
        return f"file{len(self.uploaded)}"


def setup(tmp_path, monkeypatch):
    drive = FakeDrive()
    app = make_app(tmp_path, drive)
    monkeypatch.setattr(package_zip, "fetch_url", lambda url: (BLANK_FORM, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))
    monkeypatch.setattr(package_zip.school_form_store, "load", lambda *args, **kwargs: None)
    with app.app_context():     # 假的指定表件（僅為測試資料）：一張學生自己填的表，學校網站有空白檔
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        program.required_form_rows.append(AdmissionRequiredForm(
            label="表A 自我推薦摘要表", status="confirmed", filled_by="student", is_required=True,
            download_url="https://www.ntub.edu.tw/form-a.docx"))
        db.session.commit()
    client, _ = login_with_draft(app)
    return app, client, drive


def save(client, app):
    return client.post(f"/student/targets/{program_id(app)}/google/save-package", data={"csrf_token": csrf(client)})


def test_first_click_asks_for_google_then_saves_word_and_blank_forms_to_my_drive(tmp_path, monkeypatch):
    app, client, drive = setup(tmp_path, monkeypatch)

    response = save(client, app)
    assert response.status_code == 302 and "/student/google/connect" in response.headers["Location"]
    assert drive.uploaded == []                                      # 還沒授權，什麼都不會送

    back = authorize(client)                                         # 授權完直接接著存，不用再按一次
    assert back.status_code == 302 and "google=package_saved" in back.headers["Location"]
    names = [item["name"] for item in drive.uploaded]
    assert any(name.startswith("備審資料-") and name.endswith(".docx") for name in names)
    assert any("自我推薦摘要表" in name for name in names)             # 學校的空白原表
    assert all(item["token"] == "fake-token-abc" for item in drive.uploaded)      # 用的是學生自己的授權
    folders = {folder["id"]: folder for folder in drive.folders}
    target = folders[drive.uploaded[0]["folder"]]
    assert all(item["folder"] == target["id"] for item in drive.uploaded)
    assert folders[target["parent"]]["name"].startswith("國立臺北商業大學")      # 備審資料／校名_科系／這一次
    with app.app_context():
        log = AuditLog.query.filter_by(action="student.package_to_my_drive").one()
        assert log.user_id == User.query.filter_by(username="stu").one().id

    page = client.get(back.headers["Location"]).get_data(as_text=True)
    assert "已存到你自己的 Google 雲端硬碟" in page


def test_second_click_makes_a_new_folder_so_files_do_not_pile_up(tmp_path, monkeypatch):
    app, client, drive = setup(tmp_path, monkeypatch)
    save(client, app)
    authorize(client)
    first = drive.uploaded[0]["folder"]
    assert save(client, app).status_code == 302
    assert drive.uploaded[-1]["folder"] != first


def test_google_trouble_keeps_the_page_working(tmp_path, monkeypatch):
    app, client, drive = setup(tmp_path, monkeypatch)
    save(client, app)
    authorize(client)
    drive.fail = google_docs_service.GoogleDocsUnavailable("down")
    response = save(client, app)
    assert response.status_code == 302 and "google=unavailable" in response.headers["Location"]
    assert client.get(response.headers["Location"]).status_code == 200


def test_cannot_save_a_program_that_is_not_my_target(tmp_path, monkeypatch):
    app, client, drive = setup(tmp_path, monkeypatch)
    other = app.test_client()
    other.post("/login", data={"username": "other", "password": "pw"})
    assert other.post(f"/student/targets/{program_id(app)}/google/save-package", data={"csrf_token": csrf(other)}).status_code == 404


def test_page_has_the_button_and_says_what_stays_out_of_the_system(tmp_path, monkeypatch):
    app, client, drive = setup(tmp_path, monkeypatch)
    page = client.get(f"/student/targets/{program_id(app)}").get_data(as_text=True)
    assert "存到我的雲端" in page and "/google/save-package" in page
    assert "填好的表不用傳回系統" in page
