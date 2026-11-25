"""個資蒐集告知頁：不用登入就能看、登入頁有連結、學校可用設定改機關名稱。"""
from app import create_app
from app.extensions import db


def _app(**extra):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, **extra})
    with app.app_context():
        db.create_all()
    return app


def test_privacy_page_is_public_and_lists_key_items():
    html = _app().test_client().get("/privacy").get_data(as_text=True)
    for text in ("個人資料蒐集告知", "蒐集機關與目的", "誰看得到", "保存期間", "你的權利", "聯絡窗口", "缺曠"):
        assert text in html
    assert "【學校名稱】" in html  # 沒設定時提醒學校要填


def test_privacy_page_uses_school_settings():
    html = _app(PRIVACY_ORG_NAME="示範學校資訊管理科").test_client().get("/privacy").get_data(as_text=True)
    assert "示範學校資訊管理科" in html and "【學校名稱】" not in html


def test_login_pages_link_to_privacy():
    client = _app().test_client()
    for path in ("/login", "/staff/login"):
        assert 'href="/privacy"' in client.get(path).get_data(as_text=True)
