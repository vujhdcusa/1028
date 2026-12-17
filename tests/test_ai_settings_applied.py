"""12-17 使用者回報「AI 模型設定沒有更新到」：管理員頁選的 AI、模型，要真的用在每個功能；畫面寫的也要和實際一致。"""
import json
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import ai_gateway, ai_models, gemini_client

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def app():
    # 和公開站 5097 的啟動檔一樣：AI_PROVIDER=gemini，有 Gemini 金鑰（假的）
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "AI_ENABLED": True, "AI_PROVIDER": "gemini", "AI_API_KEY": "fake-key-for-test",
                      "AI_OLLAMA_MODEL": "", "GEMINI_MODEL": "gemini-from-env", "AUTOBIOGRAPHY_AI_PROVIDER": "gemini"})
    with app.app_context():
        db.create_all()
        admin = User(username="admin", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        yield app


def test_choosing_only_local_ai_stops_direct_gemini_calls(app):
    """小助手、自傳用 ai_ready() 決定要不要直接送 Gemini；管理員切成只用本機後，不能再送出去。"""
    admin = User.query.one()
    assert gemini_client.ai_ready()                       # 管理員沒設定過：照啟動檔
    ai_gateway.save(admin, ["ollama"], {})
    assert not gemini_client.ai_ready() and not gemini_client.admin_enabled()

    def boom(*args, **kwargs):
        raise AssertionError("不可以連到 Gemini")
    with pytest.raises(gemini_client.AIUnavailable):
        gemini_client.generate_json("測試", {}, opener=boom)
    ai_gateway.save(admin, ["ollama", "gemini"], {})      # Gemini 只是備援：要照順序，不能直接先用 Gemini
    assert not gemini_client.ai_ready()
    ai_gateway.save(admin, ["gemini", "ollama"], {})
    assert gemini_client.ai_ready()


def test_direct_gemini_call_uses_model_saved_by_admin(app):
    urls = []

    def opener(request, timeout=0):
        import io
        urls.append(request.full_url)
        text = json.dumps({"ok": True})
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())
    gemini_client.generate_json("測試", {}, opener=opener)
    ai_gateway.save_models(User.query.one(), {"gemini": "gemini-new"})
    gemini_client.generate_json("測試", {}, opener=opener)
    assert "gemini-from-env" in urls[0] and "gemini-new" in urls[1]


def test_local_default_is_the_model_chosen_after_comparison(app):
    """12-14 用 26 題簡章比較後改用 qwen3.5:9b；程式預設、啟動檔、說明文字要一起換。"""
    assert ai_gateway.model("ollama") == "qwen3.5:9b"
    assert "自行測試" not in ai_models.note_for_local("qwen3.5:9b")
    for name in ("一鍵啟動_Google展示站_5021.bat", "一鍵啟動_公開展示站_含Google.bat"):
        assert "AI_OLLAMA_MODEL=qwen3.5:9b" in (ROOT / name).read_text(encoding="utf-8", errors="replace")


def page(app):
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})
    with client.session_transaction() as session:
        session["two_factor_ok"] = True
    return client.get("/admin/ai-models").get_data(as_text=True)


def test_page_says_which_ai_autobiography_really_uses(app, monkeypatch):
    app.config["ADMIN_TWO_FACTOR_REQUIRED"] = False
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: (["qwen3.5:9b"], None))
    assert "自傳和其他功能一樣" in page(app)
    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", OLLAMA_MODEL="local-only:1b")
    assert "local-only:1b" in page(app)


def test_page_warns_when_enabled_local_ai_cannot_work(app, monkeypatch):
    app.config["ADMIN_TWO_FACTOR_REQUIRED"] = False
    ai_gateway.save(User.query.one(), ["ollama"], {"ollama": "not-downloaded:1b"})
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: (["qwen3.5:9b"], None))
    assert "還沒下載" in page(app)
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: ([], "連不上"))
    assert "本機 Ollama 沒有開" in page(app)
    ai_gateway.save(User.query.one(), ["gemini"], {})
    assert "本機 Ollama 沒有開" not in page(app)          # 沒啟用就不用警告
