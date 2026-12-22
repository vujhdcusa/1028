"""2026-12-22 AI 寫自傳的即時進度：畫面上的每一格都要對得到伺服器的一筆紀錄。（僅為測試資料）

這裡要證明的事：進度不是用時間猜的。AI 回報才會往前，AI 卡住就停住。
"""
import json
import threading
from pathlib import Path

import pytest

from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "progress-token-for-test-0001"
PARAGRAPHS = [
    {"title": "學習動機", "text": "我想讀資管。{不是段落結尾}", "sources": ["F1"]},
    {"title": "困難與成長", "text": '老師說："先把資料整理好"\\ 再寫。', "sources": []},
    {"title": "未來規劃", "text": "畢業後想做系統分析。", "sources": []},
]
ANSWER = json.dumps({"paragraphs": PARAGRAPHS}, ensure_ascii=False)


def _lines(text, size=7):
    """把 AI 的回覆切成很多小塊，模仿 Ollama 一個字一個字送。"""
    chunks = [text[index:index + size] for index in range(0, len(text), size)]
    lines = [json.dumps({"message": {"content": chunk}, "done": False}, ensure_ascii=False).encode() + b"\n" for chunk in chunks]
    return [*lines, json.dumps({"message": {"content": ""}, "done": True}).encode() + b"\n"]


class _Stream:
    """假的 Ollama 連線：可以在指定的地方卡住，等測試放行。"""

    def __init__(self, lines, pause_after=None, gate=None, reached=None):
        self.lines, self.read, self.pause_after, self.gate, self.reached = lines, 0, pause_after, gate, reached

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        for line in self.lines:
            if self.pause_after is not None and self.read == self.pause_after:
                self.reached.set()
                assert self.gate.wait(10)
            self.read += 1
            yield line


# ── 1. 邊收邊找「哪一段寫完了」──

@pytest.mark.parametrize("size", [1, 3, 7, 50, 5000])
def test_scanner_finds_each_paragraph_whatever_the_chunk_size(size):
    from app.services.ollama_client import ParagraphScanner

    scanner, found = ParagraphScanner(), []
    for index in range(0, len(ANSWER), size):
        found += scanner.feed(ANSWER[index:index + size])
    assert found == PARAGRAPHS  # 字串裡的 { } 和跳脫的引號都沒有被當成段落結尾
    assert scanner.text == ANSWER


def test_stream_reports_a_paragraph_before_the_whole_answer_arrives(app):
    from app.services import ollama_client

    stream = _Stream(_lines(ANSWER))
    seen, sent = [], {}

    def opener(request, timeout):
        sent.update(json.loads(request.data))
        return stream

    with app.app_context():
        result = ollama_client.generate_json_stream(
            "測試", {"type": "OBJECT"}, on_paragraph=lambda title, count: seen.append((title, count, stream.read)),
            opener=opener)
    assert sent["stream"] is True
    assert result == {"paragraphs": PARAGRAPHS}
    assert [(title, count) for title, count, _ in seen] == [(p["title"], len(p["text"])) for p in PARAGRAPHS]
    # 第一段回報的時候，回覆還沒讀完一半
    assert seen[0][2] < len(stream.lines) / 2
    assert seen[0][2] < seen[1][2] < seen[2][2]


def test_stream_failure_has_safe_error(app):
    from app.services import ollama_client
    from app.services.gemini_client import AIUnavailable

    with app.app_context(), pytest.raises(AIUnavailable, match="Ollama"):
        ollama_client.generate_json_stream("測試", {}, opener=lambda request, timeout: _Stream([b'{"error": "secret detail"}\n']))
    with app.app_context(), pytest.raises(AIUnavailable, match="Ollama"):
        ollama_client.generate_json_stream("測試", {}, opener=lambda request, timeout: _Stream(_lines('{"paragraphs": [')))


# ── 2. AI 卡住，進度就停住（不是用時間在跑）──

def test_progress_stops_when_ai_stalls_and_moves_only_when_ai_reports(app):
    from app.services import generation_progress as progress
    from app.services import ollama_client

    TOKEN = "progress-token-for-test-stall"  # 每個測試用自己的代號（同一個代號不能用兩次）
    lines = _lines(ANSWER)
    second_done = ANSWER.index('"title": "未來規劃"')  # 送到這裡時前兩段剛好寫完
    gate, reached, finished = threading.Event(), threading.Event(), threading.Event()
    stream = _Stream(lines, pause_after=second_done // 7 + 1, gate=gate, reached=reached)

    def work():
        with app.test_request_context():
            assert progress.begin(TOKEN, 7)
            progress.stage("writing", streaming=True)
            ollama_client.generate_json_stream("測試", {}, on_paragraph=progress.paragraph, on_chars=progress.chars,
                                               opener=lambda request, timeout: stream)
            progress.stage("saving")
            progress.finish(True)
        finished.set()

    thread = threading.Thread(target=work)
    thread.start()
    try:
        assert reached.wait(10)
        stalled = progress.snapshot(TOKEN, 7)
        assert [p["title"] for p in stalled["paragraphs"]] == ["學習動機", "困難與成長"]
        assert stalled["done"] is False and stalled["streaming"] is True
        assert [s["state"] for s in stalled["stages"] if s["key"] == "writing"] == ["now"]
        chars_when_stalled = stalled["chars"]
        # 再問幾次：AI 沒有回報，進度一格都不會多
        for _ in range(3):
            again = progress.snapshot(TOKEN, 7)
            assert len(again["paragraphs"]) == 2 and again["chars"] == chars_when_stalled and again["done"] is False
    finally:
        gate.set()
        thread.join(10)
    assert finished.is_set()
    done = progress.snapshot(TOKEN, 7)
    assert [p["chars"] for p in done["paragraphs"]] == [len(p["text"]) for p in PARAGRAPHS]
    assert done["done"] is True and done["ok"] is True and done["chars"] == len(ANSWER)
    assert [e["kind"] for e in done["events"]] == ["stage", "paragraph", "paragraph", "paragraph", "stage", "done"]
    assert all(e["at"] and e["elapsed"] >= 0 for e in done["events"])


# ── 3. 整條路：按下產生 → 問進度 → 和存下來的草稿對得上 ──

def _generate(app, client, monkeypatch, token=TOKEN):
    from app.services import ollama_client

    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", AI_ENABLED=True)
    monkeypatch.setattr(ollama_client.urllib.request, "urlopen", lambda request, timeout: _Stream(_lines(ANSWER)))
    return client.post("/student/autobiography/generate", data={"program_id": program(app), "progress_token": token, **ANSWERS})


def test_progress_matches_the_saved_draft(app, monkeypatch):
    from app.models import LearningProfileOutput

    client = login(app)
    choose_target(app, client)
    assert _generate(app, client, monkeypatch).status_code == 302
    data = client.get(f"/student/autobiography/generate/progress?token={TOKEN}").get_json()
    with app.app_context():
        saved = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one().content_json["paragraphs"]
    assert [(p["title"], p["chars"]) for p in data["paragraphs"]] == [(p["title"], len(p["text"])) for p in saved]
    assert data["done"] is True and data["ok"] is True and data["streaming"] is True
    assert [(s["key"], s["state"]) for s in data["stages"]] == [
        ("facts", "done"), ("prompt", "done"), ("writing", "done"), ("saving", "done")]
    assert data["stages"][0]["detail"].endswith("筆") and data["stages"][3]["detail"] == "3 段"
    assert data["outline"]
    # 只回標題和字數，段落內容不會從這個網址出去
    assert "我想讀資管" not in json.dumps(data, ensure_ascii=False)


def test_without_token_nothing_is_recorded_and_old_path_is_used(app, monkeypatch):
    from app.services import generation_progress as progress
    from app.services import ollama_client

    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", AI_ENABLED=True)
    monkeypatch.setattr(ollama_client, "generate_json", lambda prompt, schema: {"paragraphs": PARAGRAPHS})
    monkeypatch.setattr(ollama_client, "generate_json_stream", lambda *args, **kwargs: pytest.fail("沒帶代號不該改用邊寫邊送"))
    before = len(progress._JOBS)
    client = login(app)
    choose_target(app, client)
    response = client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    assert response.status_code == 302 and len(progress._JOBS) == before


def test_failed_generation_is_reported_as_not_ok(app, monkeypatch):
    from app.services import ollama_client

    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", AI_ENABLED=True)
    monkeypatch.setattr(ollama_client.urllib.request, "urlopen", lambda request, timeout: _Stream(_lines('{"paragraphs": [')))
    client = login(app)
    choose_target(app, client)
    token = "progress-token-for-test-fail"
    client.post("/student/autobiography/generate", data={"program_id": program(app), "progress_token": token, **ANSWERS})
    data = client.get(f"/student/autobiography/generate/progress?token={token}").get_json()
    assert data["done"] is True and data["ok"] is False and data["paragraphs"] == []


# ── 4. 只有本人問得到 ──

def test_progress_is_only_for_the_owner(app, monkeypatch):
    from app.services import generation_progress as progress

    token = "progress-token-for-test-own1"
    client = login(app)
    choose_target(app, client)
    assert _generate(app, client, monkeypatch, token).status_code == 302
    assert client.get(f"/student/autobiography/generate/progress?token={token}").status_code == 200
    with app.app_context():
        from app.models import User
        owner = User.query.filter_by(role="student").first().id
    assert progress.snapshot(token, owner + 1) is None                 # 別的使用者
    assert client.get("/student/autobiography/generate/progress?token=never-used-token-0000").status_code == 404
    assert client.get("/student/autobiography/generate/progress?token=../../etc").status_code == 404
    assert client.get("/student/autobiography/generate/progress").status_code == 404
    assert app.test_client().get(f"/student/autobiography/generate/progress?token={token}").status_code == 401


def test_same_token_cannot_be_reused(app):
    from app.services import generation_progress as progress

    with app.test_request_context():
        assert progress.begin("progress-token-for-test-twice", 1) is True
    with app.test_request_context():
        assert progress.begin("progress-token-for-test-twice", 2) is False
        assert progress.active() is False
    assert progress.snapshot("progress-token-for-test-twice", 2) is None
    with app.test_request_context():
        assert progress.begin("short", 1) is False and progress.begin("", 1) is False


# ── 5. 畫面：照伺服器回報顯示，不再寫「已看幾筆」──

def test_dialog_polls_the_server_and_does_not_claim_fake_progress(app):
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    assert 'data-ai-wait' in html and '/student/autobiography/generate/progress' in html
    assert "伺服器回報紀錄" in html
    js = (ROOT / "app/static/js/ai-analysis.js").read_text(encoding="utf-8")
    assert "progress_token" in js and "fetch(" in js and "已看 " not in js
    # 段落格子只在伺服器回報的 paragraphs 裡有那一段時才亮
    assert "data.paragraphs.forEach" in js and "is-filled" in js
    # 不照預定章節先畫空格（AI 寫幾段就幾格），寫完不會留下沒亮的格子
    assert "data.outline" not in js and "is-writing" in js
    # AI 停住時照實說，不假裝還在跑
    assert "沒有送新的字" in js


# ── 6. 展示站實際走的路：AI 閘道叫本機 AI（12-22 用真的 Ollama 實測後補）──

def test_gateway_streams_from_local_ai_only_when_someone_is_watching(app, monkeypatch):
    from app.services import ai_gateway
    from app.services import generation_progress as progress

    sent = []

    class _Whole:   # 整份一次回的假連線
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"message": {"content": ANSWER}}, ensure_ascii=False).encode()

    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return _Stream(_lines(ANSWER)) if sent[-1]["stream"] else _Whole()

    monkeypatch.setattr(ai_gateway.urllib.request, "urlopen", opener)
    with app.test_request_context():   # 沒有人在看進度：照原本整份回
        assert ai_gateway._call_ollama("測試", {"type": "OBJECT"}) == {"paragraphs": PARAGRAPHS}
    assert sent[-1]["stream"] is False and sent[-1]["think"] is False
    with app.test_request_context():   # 有人在看：邊寫邊送，每段記一筆
        assert progress.begin("progress-token-for-test-gate", 3)
        progress.stage("writing")
        assert ai_gateway._call_ollama("測試", {"type": "OBJECT"}) == {"paragraphs": PARAGRAPHS}
    assert sent[-1]["stream"] is True and sent[-1]["think"] is False
    data = progress.snapshot("progress-token-for-test-gate", 3)
    assert data["streaming"] is True and data["chars"] == len(ANSWER)
    assert [(p["title"], p["chars"]) for p in data["paragraphs"]] == [(p["title"], len(p["text"].strip())) for p in PARAGRAPHS]


def test_gateway_forgets_half_written_paragraphs_when_local_ai_fails(app, monkeypatch):
    from app.services import ai_gateway
    from app.services import generation_progress as progress
    from app.services.gemini_client import AIUnavailable

    cut = ANSWER[:ANSWER.index('"title": "未來規劃"')]   # 寫完兩段就斷掉
    monkeypatch.setattr(ai_gateway.urllib.request, "urlopen", lambda request, timeout: _Stream(_lines(cut)))
    with app.test_request_context():
        assert progress.begin("progress-token-for-test-cut1", 3)
        progress.stage("writing")
        with pytest.raises(AIUnavailable):
            ai_gateway._call_ollama("測試", {"type": "OBJECT"})
    data = progress.snapshot("progress-token-for-test-cut1", 3)
    assert data["paragraphs"] == [] and data["chars"] == 0 and data["streaming"] is False
    assert data["events"][-1]["kind"] == "rewind"


def test_local_ai_request_turns_thinking_off(app):
    from app.services import ollama_client

    with app.app_context():
        assert json.loads(ollama_client._request("測試", {}, True).data)["think"] is False
