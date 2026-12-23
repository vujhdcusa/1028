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


# ---------- 2026-12-23：規則檔的版本（含 Agent 技能檔）也要備份 ----------

@pytest.fixture
def upkeep(site, monkeypatch):
    folder = site[0] / "upkeep"
    (folder / "skill-find-brochure").mkdir(parents=True)
    (folder / "skill-find-brochure" / "1.txt").write_text("第一版（僅為測試資料）", encoding="utf-8")
    (folder / "skill-find-brochure" / "index.json").write_text('{"active": 1}', encoding="utf-8")
    monkeypatch.setattr(br, "_upkeep_folder", lambda: folder)
    return folder


def test_upkeep_versions_are_backed_up_and_restored(site, upkeep):
    tmp = site[0]
    folder = br.backup(tmp / "bk")
    assert br.check(folder)["upkeep_files"] == 2
    (upkeep / "skill-find-brochure" / "1.txt").write_text("備份之後被改壞", encoding="utf-8")
    (upkeep / "skill-find-brochure" / "2.txt").write_text("備份之後才存的", encoding="utf-8")
    br.restore(folder, yes=True)
    assert (upkeep / "skill-find-brochure" / "1.txt").read_text(encoding="utf-8") == "第一版（僅為測試資料）"
    assert not (upkeep / "skill-find-brochure" / "2.txt").exists()          # 和索引對不上的不留
    kept = [path for path in tmp.iterdir() if path.name.startswith("upkeep.還原前-")]
    assert len(kept) == 1 and (kept[0] / "skill-find-brochure" / "2.txt").exists()   # 還原前的那一份留著


def test_restoring_elsewhere_leaves_live_upkeep_alone_unless_asked(site, upkeep):
    tmp = site[0]
    folder = br.backup(tmp / "bk")
    (upkeep / "skill-find-brochure" / "1.txt").write_text("正式站現在的內容", encoding="utf-8")
    br.restore(folder, db_name=str(tmp / "r.db"), uploads_to=str(tmp / "r-up"), yes=True)
    assert (upkeep / "skill-find-brochure" / "1.txt").read_text(encoding="utf-8") == "正式站現在的內容"
    br.restore(folder, db_name=str(tmp / "r2.db"), uploads_to=str(tmp / "r2-up"), yes=True, upkeep_to=str(tmp / "r2-upkeep"))
    assert (tmp / "r2-upkeep" / "skill-find-brochure" / "1.txt").read_text(encoding="utf-8") == "第一版（僅為測試資料）"
    assert (upkeep / "skill-find-brochure" / "1.txt").read_text(encoding="utf-8") == "正式站現在的內容"


def test_old_backup_without_upkeep_still_restores(site, upkeep):
    import json
    tmp = site[0]
    folder = br.backup(tmp / "bk")
    (folder / "upkeep.zip").unlink()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    del manifest["files"]["upkeep.zip"], manifest["upkeep_files"]
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    br.restore(folder, yes=True)
    assert (upkeep / "skill-find-brochure" / "1.txt").exists()
