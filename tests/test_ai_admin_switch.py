"""11-30 使用者：公開站啟動檔用本機 Ollama；報告當天要能由系統管理員在「AI 設定」頁一切換就改用 Gemini，不用重開。"""
from app import create_app
from app.extensions import db
from app.models import User
from app.services import ai_gateway, gemini_client


def make_app():
    # 和公開站 5097 的啟動檔一樣：AI_PROVIDER=ollama，.env 另有 Gemini 金鑰（假的）
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "AI_ENABLED": True, "AI_PROVIDER": "ollama", "AI_API_KEY": "fake-key-for-test"})
    with app.app_context():
        db.create_all()
        admin = User(username="admin", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    return app


def fake_callers(calls):
    def caller(name):
        def call(prompt, schema):
            calls.append(name)
            return {"ok": True}
        return call
    return {name: caller(name) for name in ai_gateway.PROVIDERS}


def test_admin_switch_to_gemini_and_back_takes_effect_without_restart():
    app = make_app()
    with app.app_context():
        admin = User.query.filter_by(username="admin").one()
        calls = []
        # 啟動時：照啟動檔用 Ollama，Gemini 沒啟用
        assert ai_gateway.order() == ["ollama"] and not gemini_client.admin_enabled()
        assert ai_gateway.generate_json("測試", {}, callers=fake_callers(calls))[1] == "ollama"

        # 管理員把 Gemini 排第一、Ollama 當備援：同一個程式、沒有重開，下一次就用 Gemini
        ai_gateway.save(admin, ["gemini", "ollama"], {})
        assert gemini_client.admin_enabled() and not gemini_client.ai_ready()
        assert ai_gateway.generate_json("測試", {}, callers=fake_callers(calls))[1] == "gemini"

        # 切回只用 Ollama：馬上生效，Gemini 直接呼叫（上網搜尋）也不再可用
        ai_gateway.save(admin, ["ollama"], {})
        assert not gemini_client.admin_enabled()
        assert ai_gateway.generate_json("測試", {}, callers=fake_callers(calls))[1] == "ollama"
        assert calls == ["ollama", "gemini", "ollama"]


def test_admin_enabled_needs_the_key_in_env():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "AI_ENABLED": True, "AI_PROVIDER": "ollama", "AI_API_KEY": ""})
    with app.app_context():
        db.create_all()
        admin = User(username="admin", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        ai_gateway.save(admin, ["gemini"], {})
        assert not gemini_client.admin_enabled()  # 沒有金鑰就不算啟用，畫面上也會顯示「未設定」
