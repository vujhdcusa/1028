"""11-30 使用者：公開站啟動檔用本機 Ollama；報告當天要能由系統管理員在「AI 設定」頁一切換就改用 Gemini，不用重開。"""
from app import create_app
from app.extensions import db
from app.models import User
from app.services import ai_gateway, gemini_client


def make_app():
    # 和公開站 5097 的啟動檔一樣：AI_PROVIDER=ollama，.env 另有 Gemini 金鑰（假的）
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "AI_ENABLED": True, "AI_PROVIDER": "ollama", "AI_API_KEY": "fake-key-for-test",
                      "AI_OLLAMA_MODEL": "qwen2.5-coder:7b"})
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


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_opener(seen, gemini_status=200, ollama_models=("qwen2.5-coder:7b",)):
    """假的網路：記下打了哪些網址，絕不連到 Google 或本機 Ollama。"""
    import json
    import urllib.error

    def opener(request, timeout=None):
        url = request.full_url
        seen.append((request.get_method(), url))
        if "generativelanguage.googleapis.com" in url:
            if gemini_status != 200:
                raise urllib.error.HTTPError(url, gemini_status, "err", {}, None)
            return FakeResponse(json.dumps({"name": "models/gemini-2.5-flash"}).encode())
        if "/api/tags" in url:
            return FakeResponse(json.dumps({"models": [{"name": n} for n in ollama_models]}).encode())
        raise AssertionError(f"不該打這個網址：{url}")
    return opener


def test_check_connections_never_generates_content():
    app = make_app()
    with app.app_context():
        admin = User.query.filter_by(username="admin").one()
        ai_gateway.save(admin, ["gemini", "ollama"], {})
        seen = []
        rows = {row["name"]: row for row in ai_gateway.check_connections(opener=fake_opener(seen))}
    assert rows["gemini"]["ok"] and "不花額度" in rows["gemini"]["message"]
    assert rows["ollama"]["ok"]
    # 只有查詢（GET），沒有任何 generateContent（產生內容才會花額度）
    assert all(method == "GET" for method, _url in seen)
    assert not any("generateContent" in url or "countTokens" in url for _m, url in seen)
    assert any(url.endswith("/models/gemini-2.5-flash") for _m, url in seen)


def test_check_connections_reports_bad_key_and_missing_ollama_model():
    app = make_app()
    with app.app_context():
        admin = User.query.filter_by(username="admin").one()
        ai_gateway.save(admin, ["gemini", "ollama"], {})
        rows = {row["name"]: row for row in ai_gateway.check_connections(
            opener=fake_opener([], gemini_status=400, ollama_models=("llama3:8b",)))}
    assert not rows["gemini"]["ok"] and "金鑰" in rows["gemini"]["message"]
    assert not rows["ollama"]["ok"] and "qwen2.5-coder:7b" in rows["ollama"]["message"]


def test_admin_page_check_button(monkeypatch):
    app = make_app()
    monkeypatch.setattr("urllib.request.urlopen", fake_opener([]))
    client = app.test_client()
    with app.app_context():
        admin = User.query.filter_by(username="admin").one()
        ai_gateway.save(admin, ["gemini", "ollama"], {})
    client.post("/admin/login", data={"username": "admin", "password": "pw"})
    page = client.get("/admin/ai").get_data(as_text=True)
    assert "檢查連線（不花額度）" in page
    result = client.post("/admin/ai/check").get_data(as_text=True)
    assert "目前會用：Google Gemini" in result and "連線檢查" in result and "可以用" in result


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
