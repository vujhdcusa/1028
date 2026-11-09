"""二技公告（UC-25）：管理員發布 → 學生、導師、科辦收到未讀 → 導師提醒四、五年級學生 → 科辦看寄送備審截止。

截止日一律由招生資料 Agent 核准的日程帶出（11-09 使用者：不要人工輸入）。全部用合成假資料。
"""
from sqlalchemy import inspect

from app import create_app
from app.extensions import db
from app.models import Announcement


# ---- Task 1：資料表 ----

def test_migration_creates_announcement_tables(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'm.db'}", "TESTING": True})
    runner = app.test_cli_runner()
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    with app.app_context():
        inspector = inspect(db.engine)
        assert {"announcements", "announcement_reads"} <= set(inspector.get_table_names())
        uniques = {item["name"] for item in inspector.get_unique_constraints("announcement_reads")}
        assert "uq_announcement_read" in uniques


def test_audience_roles_parses_csv():
    assert Announcement(audience="student,staff").audience_roles == {"student", "staff"}
