"""資料表與欄位中文說明（2026-11-30）：說明檔涵蓋全部資料表欄位、只換註解不改欄位定義。"""
import importlib.util
import json
from pathlib import Path

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("apply_db_comments", ROOT / "scripts" / "apply_db_comments.py")
apply_db_comments = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_db_comments)


def test_comments_cover_every_model_table_and_column():
    comments = json.loads((ROOT / "app" / "content" / "db_comments.json").read_text(encoding="utf-8"))
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        missing = [f"{name}.{column.name}" for name, table in db.metadata.tables.items()
                   for column in table.columns if column.name not in comments.get(name, {}).get("columns", {})]
        assert set(comments) == set(db.metadata.tables) and missing == []
    assert all(info["name"] and info["description"] for info in comments.values())


def test_column_definitions_drop_old_comment_and_trailing_comma():
    create_sql = ("CREATE TABLE `t` (\n"
                  "  `id` int(11) NOT NULL AUTO_INCREMENT,\n"
                  "  `note` varchar(20) DEFAULT NULL COMMENT 'old ''x''',\n"
                  "  PRIMARY KEY (`id`)\n) ENGINE=InnoDB")
    assert apply_db_comments.column_definitions(create_sql) == {
        "id": "`id` int(11) NOT NULL AUTO_INCREMENT", "note": "`note` varchar(20) DEFAULT NULL"}


def test_comment_goes_before_json_check_and_quotes_are_escaped():
    json_column = "`v` longtext DEFAULT NULL CHECK (json_valid(`v`))"
    assert apply_db_comments.with_comment(json_column, "條件值") == \
        "`v` longtext DEFAULT NULL COMMENT '條件值' CHECK (json_valid(`v`))"
    assert apply_db_comments.with_comment("`n` int(11) NOT NULL", "學生's 編號") == "`n` int(11) NOT NULL COMMENT '學生''s 編號'"
