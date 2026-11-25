"""備份與還原腳本（SQLite 路徑）：備份、檢查、內容被改會擋下、還原到別處內容一致、沒加 --yes 不還原。"""
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

SPEC = importlib.util.spec_from_file_location("backup_restore", Path(__file__).parent.parent / "scripts" / "backup_restore.py")
br = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(br)


@pytest.fixture
def site(tmp_path, monkeypatch):
    db = tmp_path / "site.db"
    with sqlite3.connect(db) as conn:
        conn.execute("create table notes (id integer primary key, body text)")
        conn.execute("insert into notes (body) values ('僅為測試資料')")
    uploads = tmp_path / "uploads"
    (uploads / "student-1").mkdir(parents=True)
    (uploads / "student-1" / "成績單.png").write_bytes(b"\x89PNG fake")
    monkeypatch.setattr(br, "_app_settings", lambda: (make_url(f"sqlite:///{db.as_posix()}"), uploads))
    return tmp_path, db, uploads


def test_backup_check_and_restore_elsewhere(site):
    tmp, db, uploads = site
    folder = br.backup(tmp / "bk")
    manifest = br.check(folder)
    assert manifest["database"] == "sqlite" and manifest["upload_files"] == 1
    br.restore(folder, db_name=str(tmp / "restored.db"), uploads_to=str(tmp / "restored-uploads"), yes=True)
    with sqlite3.connect(tmp / "restored.db") as conn:
        assert conn.execute("select body from notes").fetchone()[0] == "僅為測試資料"
    assert (tmp / "restored-uploads" / "student-1" / "成績單.png").read_bytes() == b"\x89PNG fake"
    with sqlite3.connect(db) as conn:  # 原本的資料沒被動到
        assert conn.execute("select count(*) from notes").fetchone()[0] == 1


def test_tampered_backup_is_rejected(site):
    tmp, _, _ = site
    folder = br.backup(tmp / "bk")
    (folder / "uploads.zip").write_bytes(b"broken")
    with pytest.raises(SystemExit, match="內容被改過"):
        br.check(folder)


def test_restore_needs_yes_and_backup_refuses_nonempty_folder(site):
    tmp, _, _ = site
    folder = br.backup(tmp / "bk")
    with pytest.raises(SystemExit, match="--yes"):
        br.restore(folder)
    with pytest.raises(SystemExit, match="已經有檔案"):
        br.backup(folder)
