"""電子獎狀開關改成明確的「打開／關閉」按鈕（2026-11-24 使用者回報：打開後不知道怎麼關）。合成帳號，僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, SystemSetting, User
from app.services import e_certificate_switch


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="admin_syn", display_name="合成管理員", role="admin")
        user.set_password("pw")
        db.session.add(user)
        # 11-30 起程式預設開啟；這裡測「已存成關閉」再由管理員開關
        db.session.add(SystemSetting(key=e_certificate_switch.KEY, value="0"))
        db.session.commit()
    return app


def admin_client(app):
    client = app.test_client()
    client.post("/login", data={"username": "admin_syn", "password": "pw"})
    return client


def is_enabled(app):
    with app.app_context():
        return e_certificate_switch.is_enabled()


def test_closed_switch_shows_only_an_open_button(app):
    html = admin_client(app).get("/admin/e-certificate").get_data(as_text=True)
    certificate_switch = html.split('id="switch-e_certificate"', 1)[1].split("</section>", 1)[0]

    # 2026-11-26 改成開關樣式：關閉時寫「目前關閉，按一下開啟」
    assert 'aria-label="電子獎狀：目前關閉，按一下開啟"' in certificate_switch
    # 共用側欄編輯器可以有顯示／隱藏核取方塊；電子獎狀開關本身只能有明確按鈕。
    assert 'type="checkbox"' not in certificate_switch


def test_admin_opens_then_closes_with_buttons(app):
    client = admin_client(app)

    client.post("/admin/e-certificate", data={"enabled": "1"})
    assert is_enabled(app) is True
    html = client.get("/admin/e-certificate").get_data(as_text=True)
    assert 'aria-label="電子獎狀：目前開啟，按一下關閉"' in html

    client.post("/admin/e-certificate", data={"enabled": "0"})
    assert is_enabled(app) is False
    with app.app_context():
        changes = [log.detail_json for log in AuditLog.query.filter_by(action="system.e_certificate_switch")]
    assert changes == [{"from": False, "to": True}, {"from": True, "to": False}]
