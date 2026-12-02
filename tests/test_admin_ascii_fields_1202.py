"""12-02 使用者：「這個怎麼可以打中文」。管理員頁只該打數字或英文的欄位，前端也要擋（伺服器原本就會擋）。僅為測試資料（合成）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import school_directory as directory


@pytest.fixture()
def admin():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        directory.import_defaults()
        user = User(username="asc-admin", display_name="合成管理員", role="admin")
        user.set_password("pw")
        db.session.add(user)
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "asc-admin", "password": "pw"})
    return client


def test_school_coordinates_only_take_numbers(admin):
    html = admin.get("/admin/schools").get_data(as_text=True)
    for name in ("latitude", "longitude"):
        tags = [part.split(">")[0] for part in html.split(f'<input name="{name}"')[1:]]
        assert tags and all(r'pattern="-?[0-9]+(\.[0-9]+)?"' in tag for tag in tags)


def test_staff_domain_and_networks_only_take_ascii(admin):
    google = admin.get("/admin/google-workspace").get_data(as_text=True)
    assert 'name="staff_domain"' in google and r'pattern="[A-Za-z0-9.\-]+"' in google
    settings = admin.get("/admin/settings").get_data(as_text=True)
    assert 'name="networks"' in settings and r'pattern="[0-9A-Fa-f.:\/,，\s]*"' in settings
