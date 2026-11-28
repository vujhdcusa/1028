"""G-F9：實習履歷「一鍵生成自傳」關閉時入口隱藏、直接送出不出 500；開啟時會打到 AI。僅為測試資料（合成）。"""
import pytest

from app.extensions import db
from app.models import User
from app.services import ai_catalog, ai_gateway, gemini_client
from app.services.gemini_client import AIUnavailable
from tests.test_home_desk_resume import _login, _make_app, _user  # noqa: F401

OFF = "管理員已關閉這項 AI 功能"


@pytest.fixture()
def spies(monkeypatch):
    calls = []

    def make(name):
        def spy(*args, **kwargs):
            calls.append(name)
            raise AIUnavailable("測試用：AI 不可用")
        return spy

    monkeypatch.setattr(ai_gateway, "CALLERS", {name: make(name) for name in ai_gateway.PROVIDERS})
    monkeypatch.setattr(gemini_client, "chat", make("chat"))
    return calls


def flip(app, on):
    with app.app_context():
        admin = User.query.filter_by(username="g9admin").first()
        if admin is None:
            admin = User(username="g9admin", display_name="合成管理員", role="admin")
            admin.set_password("pw")
            db.session.add(admin)
            db.session.commit()
        ai_catalog.save_enabled("internship_resume_bio", on, admin)
        db.session.commit()


def test_resume_bio_entry_hidden_and_direct_post_is_safe_when_off(spies):
    app = _make_app(4)
    app.config.update(AI_ENABLED=True, AI_PROVIDER="gemini", AI_API_KEY="k")
    client = _login(app)
    button = 'class="rz-bio-assist__button" data-bio-generate'
    assert button in client.get("/student/internship-resume").get_data(as_text=True)
    flip(app, False)
    html = client.get("/student/internship-resume").get_data(as_text=True)
    assert button not in html and OFF in html
    response = client.post("/student/internship-resume/bio/generate", data={"text_family": "我從小幫忙顧店。"})
    assert response.status_code == 403 and OFF in response.get_json()["error"] and spies == []
    flip(app, True)
    assert button in client.get("/student/internship-resume").get_data(as_text=True)
    ok = client.post("/student/internship-resume/bio/generate", data={"text_family": "我從小幫忙顧店。"})
    assert ok.status_code == 200 and spies  # 開啟時真的打到 AI（假的 AI 失敗後退回規則整理）
