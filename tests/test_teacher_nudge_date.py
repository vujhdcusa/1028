"""導師首頁「已提醒」的日期要用台灣時間（UTC 晚上提醒的，台灣已經是隔天）。（僅為測試資料）"""
from datetime import datetime
from pathlib import Path

from app import create_app


def test_nudge_date_uses_taipei_time():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    convert = app.jinja_env.filters["taipei_time"]
    assert convert(datetime(2026, 11, 24, 23, 21), "%m/%d") == "11/25"
    template = (Path(app.root_path) / "templates" / "partials" / "teacher_attention.html").read_text(encoding="utf-8")
    assert 'taipei_time("%m/%d")' in template and ".strftime(" not in template
