"""12-01 使用者：管理員要能調整小助手讀哪些資料，也要看得到系統送給 AI 什麼。資料僅為測試資料（合成）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, CredentialRecord, StudentProfile, User
from app.services import assistant_service, assistant_settings
from app.services.assistant_tools import tools_for


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("tea", "teacher"), ("113534903", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534903").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534903", class_name="資管科三甲", admission_year=113))
        db.session.add(CredentialRecord(student_id=stu.id, credential_name="電腦軟體應用丙級", level="丙級",
                                        issuing_organization="勞動部", confirmation_status="confirmed"))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def all_on_except(*off_names):
    """表單送出的「打勾＝開著」清單：除了 off_names 都打勾。"""
    from app.services.assistant_tools import STUDENT_TOOLS, TEACHER_TOOLS
    return {"on_student": [n for n in STUDENT_TOOLS if n not in off_names],
            "on_teacher": [n for n in TEACHER_TOOLS if n not in off_names]}


def test_default_is_everything_on(app):
    with app.app_context():
        assert assistant_settings.disabled() == {"student": set(), "teacher": set()}
        student = User.query.filter_by(username="113534903").one()
        assert "check_my_autobiography" in tools_for(student)


def test_admin_turns_off_a_tool_for_students_only(app):
    client = login(app, "adm")
    html = client.post("/admin/ai-assistant", data=all_on_except("check_my_autobiography")).get_data(as_text=True)
    assert "已儲存" in html
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        teacher = User.query.filter_by(username="tea").one()
        assert "check_my_autobiography" not in tools_for(student)
        assert "get_my_overview" in tools_for(student)
        assert "check_student_autobiography" in tools_for(teacher)  # 導師端分開設定，不受影響
        # 小助手的開場說明要告訴 AI 哪些不能查
        assert "自傳一致性檢查" in assistant_service.system_instruction(student)
        log = AuditLog.query.filter_by(action=assistant_settings.SAVE_ACTION).one()
        assert log.detail_json["to"]["student"] == ["check_my_autobiography"]
    # 再存一次一樣的，不會多寫紀錄
    assert "沒有任何變動" in client.post("/admin/ai-assistant", data=all_on_except("check_my_autobiography")).get_data(as_text=True)
    with app.app_context():
        assert AuditLog.query.filter_by(action=assistant_settings.SAVE_ACTION).count() == 1
    # 頁面上那一格不打勾
    page = client.get("/admin/ai-assistant").get_data(as_text=True)
    box = page.split('data-switch="student-check_my_autobiography"', 1)[1].split(">", 1)[0]
    assert "checked" not in box


def test_department_rules_cannot_be_turned_off(app):
    client = login(app, "adm")
    client.post("/admin/ai-assistant", data={"on_student": [], "on_teacher": []})  # 全部取消
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        assert list(tools_for(student)) == ["search_department_rules"]
    assert "不能關" in client.get("/admin/ai-assistant").get_data(as_text=True)


def test_turning_off_overview_also_stops_direct_graduation_answer(app):
    login(app, "adm").post("/admin/ai-assistant", data=all_on_except("get_my_overview"))
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        seen = {}

        def chat(contents, tools, instruction):
            seen["tools"] = [t["name"] for t in tools]
            return {"role": "model", "parts": [{"text": "小助手目前不能查你的資料，請到「畢業門檻」頁看。"}]}

        result = assistant_service.ask(student, "我畢業還差什麼？", chat=chat)
        assert result["steps"] != ["查你的畢業門檻"]
        assert "get_my_overview" not in seen["tools"]


def test_preview_shows_what_is_sent_and_logs_it(app):
    client = login(app, "adm")
    client.post("/admin/ai-assistant", data=all_on_except("check_my_autobiography"))
    html = client.get("/admin/ai-assistant?preview=113534903").get_data(as_text=True)
    assert "每次對話先送的說明" in html and "你是「資管科小助手」" in html
    overview = html.split('data-preview-tool="get_my_overview"', 1)[1].split("</details>", 1)[0]
    assert "graduation_status" in overview and "電腦軟體應用丙級" in overview
    assert "合成113534903" not in overview and "113534903" not in overview  # 姓名、學號已換成代號
    autobiography = html.split('data-preview-tool="check_my_autobiography"', 1)[1].split("</details>", 1)[0]
    assert "已關閉，不會送" in autobiography
    with app.app_context():
        log = AuditLog.query.filter_by(action=assistant_settings.PREVIEW_ACTION).one()
        assert log.target_id == User.query.filter_by(username="113534903").one().id


def test_preview_unknown_student_and_only_admin(app):
    assert "找不到學號" in login(app, "adm").get("/admin/ai-assistant?preview=999").get_data(as_text=True)
    for username in ("113534903", "tea"):
        client = login(app, username)
        assert client.get("/admin/ai-assistant?preview=113534903").status_code == 403
        assert client.post("/admin/ai-assistant", data={"on_student": []}).status_code == 403


def test_preview_quick_picks_only_demo_login_students_on_demo_site(app):
    """展示站只列 Demo 快速登入的學生，不會把真實帳號或其他測試名單列出來。"""
    with app.app_context():
        other = User(username="111000999", display_name="不該出現", role="student")
        other.set_password("pw")
        db.session.add(other)
        db.session.flush()
        db.session.add(StudentProfile(user_id=other.id, student_no="111000999", class_name="資管科五甲", admission_year=111))
        db.session.commit()
    app.config["DEMO_ACCOUNTS"] = [{"role": "student", "username": "113534903"}, {"role": "teacher", "username": "tea"}]
    html = login(app, "adm").get("/admin/ai-assistant").get_data(as_text=True)
    assert "合成113534903（113534903）" in html and "不該出現" not in html
