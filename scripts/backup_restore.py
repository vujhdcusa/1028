"""資料庫與上傳檔的備份、還原（給學校的維護人員用）。

用法（在專案資料夾執行，會讀 .env 的資料庫設定）：
  python scripts/backup_restore.py backup                 # 備份到 backups\年月日-時分秒\
  python scripts/backup_restore.py backup --out D:\備份    # 指定備份放哪
  python scripts/backup_restore.py check  backups\20261126-040000      # 檢查備份檔有沒有壞
  python scripts/backup_restore.py restore backups\20261126-040000 --yes   # 還原（會覆蓋目前資料）
  python scripts/backup_restore.py restore <資料夾> --db-name 試還原用 --uploads-to D:\試還原 --yes
                                                          # 還原到另一個資料庫／資料夾，先驗證不碰正式資料

備份內容：
  - 資料庫：MySQL 用 mysqldump（會在 PATH、C:\\xampp、D:\\xampp 找），SQLite 直接複製檔案。
  - 上傳檔：UPLOAD_FOLDER（預設 instance\\uploads）整個打包成 uploads.zip。
  - manifest.json：時間、資料庫種類、每個檔案的大小與 SHA-256，還原前會先比對。
密碼不會出現在指令列（用 MYSQL_PWD 環境變數傳給 mysqldump）。
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _app_settings():
    from app import create_app

    app = create_app()
    url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    uploads = Path(app.config.get("UPLOAD_FOLDER", "instance/uploads"))
    if not uploads.is_absolute():
        uploads = ROOT / uploads
    return url, uploads


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _mysql_tool(name):
    found = shutil.which(name)
    if found:
        return found
    for base in (r"C:\xampp\mysql\bin", r"D:\xampp\mysql\bin"):
        candidate = Path(base) / f"{name}.exe"
        if candidate.exists():
            return str(candidate)
    sys.exit(f"找不到 {name}。請安裝 MySQL 或 XAMPP，或把 {name} 所在資料夾加進 PATH。")


def _mysql_args(url, db_name=None):
    args = ["-h", url.host or "127.0.0.1", "-P", str(url.port or 3306), "-u", url.username or "root"]
    env = dict(os.environ, MYSQL_PWD=url.password or "")
    return args, env, db_name or url.database


def backup(out_dir=None):
    url, uploads = _app_settings()
    target = Path(out_dir) if out_dir else ROOT / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
    if target.exists() and any(target.iterdir()):
        sys.exit(f"{target} 已經有檔案，請換一個資料夾，避免蓋掉舊備份。")
    target.mkdir(parents=True, exist_ok=True)
    files = {}
    if url.get_backend_name() == "sqlite":
        source = Path(url.database)
        if not source.is_absolute():
            source = ROOT / source
        if not source.exists():
            sys.exit(f"找不到 SQLite 資料庫：{source}")
        import sqlite3  # 用 SQLite 內建的線上備份，網站開著也能安全複製

        with sqlite3.connect(source) as src, sqlite3.connect(target / "db.sqlite") as dst:
            src.backup(dst)
        files["db.sqlite"] = "sqlite"
    elif url.get_backend_name() == "mysql":
        args, env, name = _mysql_args(url)
        with open(target / "db.sql", "wb") as handle:
            result = subprocess.run([_mysql_tool("mysqldump"), *args, "--single-transaction", "--routines",
                                     "--default-character-set=utf8mb4", "--databases", name],
                                    stdout=handle, stderr=subprocess.PIPE, env=env)
        if result.returncode != 0:
            sys.exit("mysqldump 失敗：" + result.stderr.decode("utf-8", "replace")[:500])
        files["db.sql"] = "mysql"
    else:
        sys.exit(f"不支援的資料庫種類：{url.get_backend_name()}")
    count = 0
    with zipfile.ZipFile(target / "uploads.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        if uploads.exists():
            for path in sorted(uploads.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(uploads).as_posix())
                    count += 1
    files["uploads.zip"] = "uploads"
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "database": url.get_backend_name(),
        "database_name": url.database,
        "upload_files": count,
        "files": {name: {"kind": kind, "bytes": (target / name).stat().st_size, "sha256": _sha256(target / name)}
                  for name, kind in files.items()},
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"備份完成：{target}（資料庫 {url.get_backend_name()}、上傳檔 {count} 個）")
    return target


def check(folder):
    folder = Path(folder)
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        sys.exit(f"{folder} 沒有 manifest.json，不是本系統的備份。")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name, info in manifest["files"].items():
        path = folder / name
        if not path.exists() or _sha256(path) != info["sha256"]:
            sys.exit(f"備份檔 {name} 不見了或內容被改過，不能用來還原。")
    print(f"備份完好：{folder}（{manifest['created_at']}，資料庫 {manifest['database']}、上傳檔 {manifest['upload_files']} 個）")
    return manifest


def restore(folder, db_name=None, uploads_to=None, yes=False):
    folder = Path(folder)
    manifest = check(folder)
    url, uploads = _app_settings()
    if manifest["database"] != url.get_backend_name():
        sys.exit(f"備份是 {manifest['database']}，目前設定是 {url.get_backend_name()}，種類不同不能直接還原。")
    uploads_target = Path(uploads_to) if uploads_to else uploads
    if not yes:
        sys.exit("還原會覆蓋目前的資料。確定要還原請加上 --yes（建議先用 --db-name、--uploads-to 還原到別處驗證）。")
    if manifest["database"] == "sqlite":
        target = Path(db_name) if db_name else Path(url.database)
        if not target.is_absolute():
            target = ROOT / target
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.copy2(target, target.with_suffix(target.suffix + ".還原前"))
        shutil.copy2(folder / "db.sqlite", target)
    else:
        args, env, name = _mysql_args(url, db_name)
        sql = (folder / "db.sql").read_bytes()
        original = manifest["database_name"]
        if name != original:  # 還原到另一個資料庫：把 dump 裡的資料庫名稱換掉
            sql = sql.replace(f"`{original}`".encode(), f"`{name}`".encode())
        result = subprocess.run([_mysql_tool("mysql"), *args, "--default-character-set=utf8mb4"],
                                input=sql, stderr=subprocess.PIPE, env=env)
        if result.returncode != 0:
            sys.exit("mysql 還原失敗：" + result.stderr.decode("utf-8", "replace")[:500])
    uploads_target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "uploads.zip") as archive:
        archive.extractall(uploads_target)
    print(f"還原完成：資料庫 → {db_name or url.database}；上傳檔 → {uploads_target}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="資料庫與上傳檔的備份、還原")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out")
    c = sub.add_parser("check")
    c.add_argument("folder")
    r = sub.add_parser("restore")
    r.add_argument("folder")
    r.add_argument("--db-name", help="還原到另一個資料庫（MySQL 名稱或 SQLite 檔案路徑）")
    r.add_argument("--uploads-to", help="上傳檔還原到另一個資料夾")
    r.add_argument("--yes", action="store_true")
    a = parser.parse_args(argv)
    if a.command == "backup":
        backup(a.out)
    elif a.command == "check":
        check(a.folder)
    else:
        restore(a.folder, a.db_name, a.uploads_to, a.yes)


if __name__ == "__main__":
    main()
