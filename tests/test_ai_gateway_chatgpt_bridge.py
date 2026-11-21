"""ChatGPT 桌面版橋接（簡單版）：寫入收件匣、讀回覆檔、忙碌與逾時都會丟 AIUnavailable 讓閘道換下一家。"""
import json
import threading
import time

import pytest

from app import create_app
from app.services import ai_gateway

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "GPT_BRIDGE_DIR": str(tmp_path / "bridge"), "GPT_BRIDGE_TIMEOUT": 5})
    return app


def _reply_later(base, payload, delay=0.8):
    def run():
        deadline = time.time() + 4
        while time.time() < deadline:
            files = list((base / "inbox").glob("req-*.md"))
            if files:
                time.sleep(delay)
                (base / "outbox" / f"{files[0].stem}.reply.txt").write_text(payload, encoding="utf-8")
                return
            time.sleep(0.1)
    thread = threading.Thread(target=run)
    thread.start()
    return thread


def test_bridge_writes_request_reads_reply_and_cleans_up(app, tmp_path):
    base = tmp_path / "bridge"
    with app.app_context():
        thread = _reply_later(base, "```json\n" + json.dumps({"answer": "好"}, ensure_ascii=False) + "\n```")
        result = ai_gateway._call_chatgpt("請回答", SCHEMA)
        thread.join()
    assert result == {"answer": "好"}
    assert not (base / "busy.lock").exists() and not list((base / "inbox").glob("*.md"))


def test_bridge_request_file_contains_prompt_and_json_instruction(app, tmp_path):
    base = tmp_path / "bridge"
    seen = {}

    def run():
        deadline = time.time() + 4
        while time.time() < deadline:
            files = list((base / "inbox").glob("req-*.md"))
            if files:
                seen["text"] = files[0].read_text(encoding="utf-8")
                (base / "outbox" / f"{files[0].stem}.reply.txt").write_text('{"answer": "x"}', encoding="utf-8")
                return
            time.sleep(0.1)
    thread = threading.Thread(target=run)
    thread.start()
    with app.app_context():
        ai_gateway._call_chatgpt("PROMPT內容", SCHEMA)
    thread.join()
    assert "PROMPT內容" in seen["text"] and "JSON" in seen["text"] and seen["text"].startswith("# 任務 req-")


def test_bridge_busy_and_timeout_raise_unavailable(app, tmp_path):
    base = tmp_path / "bridge"
    with app.app_context():
        (base / "inbox").mkdir(parents=True)
        (base / "busy.lock").write_text("other", encoding="utf-8")
        with pytest.raises(ai_gateway.AIUnavailable, match="忙碌"):
            ai_gateway._call_chatgpt("x", SCHEMA)
        (base / "busy.lock").unlink()
        app.config["GPT_BRIDGE_TIMEOUT"] = 1
        with pytest.raises(ai_gateway.AIUnavailable, match="沒有回覆"):
            ai_gateway._call_chatgpt("x", SCHEMA)
    assert not (base / "busy.lock").exists()


def test_bridge_is_registered_as_a_provider():
    assert "chatgpt" in ai_gateway.PROVIDERS and "chatgpt" in ai_gateway.CALLERS
