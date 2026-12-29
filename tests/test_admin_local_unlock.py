"""12-01 使用者：「最高管理員也鎖住了，也在這個時候被駭客入侵了，不就完了」→ 選「本機登入不受鎖」。

直接在伺服器電腦上開（127.0.0.1、主機名稱 localhost、沒有對外通道加的 X-Forwarded-For）的管理員登入，
不受「錯 5 次鎖 15 分鐘」與「同一個 IP 猜太多次」限制；密碼還是要對。經公開網址（ngrok）進來的照樣鎖。
"""
import pytest

from app.extensions import db
from app.models import AuditLog
from tests.test_login_portals import logged_in_role, make_app, post_login

pytestmark = pytest.mark.real_login_routes

OUTSIDE = {"REMOTE_ADDR": "203.0.113.7"}


def outside_client(app):
    client = app.test_client()
    client.environ_base.update(OUTSIDE)
    return client


def lock_admin(app, path):
    client = outside_client(app)
    for _ in range(5):
        post_login(client, path, "admin", "wrong")
    assert post_login(outside_client(app), path, "admin").status_code in (401, 429)  # 外面密碼對也進不去
    return client


@pytest.mark.parametrize("path", ["/admin/login", "/login"])
def test_local_admin_can_sign_in_while_locked(path):
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=False)
    lock_admin(app, path)
    local = app.test_client()  # 預設 127.0.0.1、localhost，沒有 X-Forwarded-For
    response = post_login(local, path, "admin")
    assert response.status_code in (200, 302)
    with app.app_context():
        assert logged_in_role(local) == "admin"


def test_local_wrong_password_still_fails_and_is_logged_without_extending_lock():
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=False)
    local = app.test_client()
    for _ in range(7):
        response = post_login(local, "/admin/login", "admin", "wrong")
        assert response.status_code == 401
        assert "還可以再試" not in response.get_data(as_text=True)
    with app.app_context():
        assert logged_in_role(local) is None
        assert AuditLog.query.filter_by(action="admin.login_failed_local").count() == 7
        assert AuditLog.query.filter_by(action="account.locked").count() == 0
    # 外面的人不會因為本機打錯而被鎖
    response = post_login(outside_client(app), "/admin/login", "admin", "wrong")
    assert "還可以再試 4 次" in response.get_data(as_text=True)


@pytest.mark.parametrize("headers,base_url", [
    ({"X-Forwarded-For": "198.51.100.9"}, "http://localhost"),     # 經過 ngrok：位址是 127.0.0.1，但有轉送標頭
    ({}, "https://anthem-wand-romp.ngrok-free.dev"),               # 主機名稱不是 localhost
])
def test_tunnel_requests_from_loopback_are_still_locked(headers, base_url):
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=False)
    lock_admin(app, "/admin/login")
    client = app.test_client()
    response = client.post("/admin/login", data={"username": "admin", "password": "pw"},
                           headers=headers, base_url=base_url)
    assert response.status_code == 429
    with app.app_context():
        assert logged_in_role(client) is None


def test_locked_page_tells_admin_about_server_login():
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=False)
    client = lock_admin(app, "/admin/login")
    text = post_login(client, "/admin/login", "admin").get_data(as_text=True)
    assert "伺服器" in text and "localhost" in text
