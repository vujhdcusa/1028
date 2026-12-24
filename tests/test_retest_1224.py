"""2026-12-24 複測回報（F-460～F-462）的修正。全部假資料，僅為測試資料。"""
from datetime import datetime

import pytest

from app.extensions import db
from app.models import AgentTask, User
from app.services import admission_channel_agents as channels
from app.services import autobiography_service as bio
from app.services.file_name import short_name
from tests.test_admission_agent import admin, app  # noqa: F401  (app 是 fixture)

SSL_TEXT = "<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed (_ssl.c:1010)>"


def add(user, status, school=None, programs=0, error=None):
    task = AgentTask(task_type=channels.TASK_TYPE, requester_id=user.id, target_type="day", target_id=115, status=status,
                     error_message=error, created_at=datetime(2026, 12, 24),
                     result_json={"school": school, "programs": programs, "scored": programs, "total": 1, "schools": []})
    db.session.add(task)
    db.session.commit()
    return task


def test_a_school_found_after_a_failed_run_is_shown_instead_of_the_old_error(app, monkeypatch):
    user = admin(app)
    monkeypatch.setattr("app.routes.admin.ai_gateway_ready", lambda *a: True)
    with app.app_context():
        AgentTask.query.delete()
        add(user, "failed", error=SSL_TEXT)
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})
    page = client.get("/admin/agent?channel_year=115&channel=day").get_data(as_text=True)
    assert "查詢失敗：連不到官方網站" in page and "CERTIFICATE_VERIFY_FAILED" not in page

    with app.app_context():
        add(user, "succeeded", "測試科技大學", programs=16)
    page = client.get("/admin/agent?channel_year=115&channel=day").get_data(as_text=True)
    assert "單查「測試科技大學」：16 個科系" in page and "查詢失敗" not in page


def test_an_earlier_whole_result_wins_and_a_new_failure_is_still_told(app):
    user = admin(app)
    with app.app_context():
        AgentTask.query.delete()
        whole = add(user, "succeeded", programs=60)
        add(user, "failed", error=SSL_TEXT)
        assert channels.latest("day", 115).status == "failed"       # 最近一次整批失敗、之後沒有成功：照實顯示失敗
        add(user, "succeeded", "測試科技大學", programs=16)
        assert channels.latest("day", 115).id == whole.id           # 單查的結果會併進先前成功的整批結果
        add(user, "failed", "另一所大學", error=SSL_TEXT)
        card = next(card for card in channels.overview(115) if card["key"] == "day")
        assert card["task"].id == whole.id
        assert card["single"].status == "failed" and "SSL" not in card["single_error"]


def test_editor_notes_never_reach_the_student():
    text = "管理學取得 90 分。經濟學必修分數為 66 分，未列入成績亮點。我考取了丙級證照。"
    assert bio._without_editor_notes(text, "成績") == "管理學取得 90 分。我考取了丙級證照。"
    left = "經濟學必修分數為 66 分，未列入成績亮點。【請補：寫一次卡關】"
    assert bio._without_editor_notes(left, "困難與成長") == "【請補：寫一次卡關】"
    assert "【請補" in bio._without_editor_notes("經濟學 66 分，未列入成績亮點。", "困難與成長")
    kept = "我把沒有做完的功能列成清單，一項一項補上。"
    assert bio._without_editor_notes(kept, "困難與成長") == kept


@pytest.mark.parametrize("text, shown", [
    ("成績：經濟學（一 年級，66 分）", False), ("成績：會計學（一 年級，78 分）", True), ("成績：統計學（一 年級，74.5 分）", False),
    ("成績：服務學習（一 年級，通過）", True), ("證照：電腦軟體應用（丙級）", True)])
def test_low_scores_are_not_given_to_the_one_click_draft(text, shown):
    assert bio._worth_mentioning({"text": text}) is shown


def test_long_names_are_shortened_only_on_screen():
    name = "證" * 210 + "尾巴二三四五.png"
    assert len(short_name(name)) == 40 and short_name(name).endswith("尾巴二三四五.png") and "…" in short_name(name)
    assert short_name("成績單.pdf") == "成績單.pdf" and short_name(None) == ""
    assert len(short_name("a" * 300)) == 40
