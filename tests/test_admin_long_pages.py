"""管理員兩個長頁的漸進揭露（2026-11-30）：升學 Agent 各段收合、先列 10 筆；AI 執行紀錄第一屏有今天摘要。僅為合成資料。"""
import hashlib
import re

from app.extensions import db
from app.models import PublicSource, PublicSourceChange, PublicSourceSnapshot
from tests.test_admin_dashboard_todos import admin_page, todo_app


def add_sources(app, count):
    with app.app_context():
        for i in range(count):
            source = PublicSource(name=f"合成來源{i:02d}", url=f"https://example.edu.tw/{i}.pdf", source_type="url")
            db.session.add(source)
            db.session.flush()
            snap = PublicSourceSnapshot(source_id=source.id, content_hash=hashlib.sha256(str(i).encode()).hexdigest())
            db.session.add(snap)
            db.session.flush()
            db.session.add(PublicSourceChange(snapshot_id=snap.id, change_type="first", diff_json={"size": 1024}))
        db.session.commit()


def rows(html, section_id):
    block = re.search(rf'id="{section_id}".*?<ul class="ap-list">(.*?)</ul>', html, re.S).group(1)
    return block.count('<li class="ap-row')


def test_agent_lists_show_ten_until_asked_for_all():
    app = todo_app()
    add_sources(app, 15)
    client, _ = admin_page(app)
    html = client.get("/admin/agent").get_data(as_text=True)
    assert rows(html, "public-sources") == 10 and rows(html, "source-changes") == 10
    assert "all=sources" in html and "all=changes" in html
    assert html.count("上次檢查失敗，網址可能失效") == 1            # 失敗的來源排前面，不會被截掉
    everything = client.get("/admin/agent?all=sources").get_data(as_text=True)
    with app.app_context():
        total = PublicSource.query.count()
    assert total > 10 and rows(everything, "public-sources") == total and rows(everything, "source-changes") == 10


def test_agent_opens_only_the_section_waiting_for_approval():
    app = todo_app()
    client, _ = admin_page(app)
    html = client.get("/admin/agent").get_data(as_text=True)
    opened = re.findall(r'<section class="work-panel" id="([\w-]+)"[^>]*>\s*<details class="ap-fold" name="agent-section" open>', html)
    assert opened == ["candidate-schedules"]
    assert "data-agent-summary" in html and "件待核准" in html
    assert html.index("data-agent-summary") < html.index("data-auto-patrol") < html.index('id="candidate-schedules"')


def test_ai_runs_first_screen_has_today_summary():
    client, _ = admin_page(todo_app())
    html = client.get("/admin/ai-runs").get_data(as_text=True)
    assert "今天 AI 執行" in html
    assert html.index("data-today-summary") < html.index("data-run-list") < html.index("data-cost")
