"""幫 MySQL／MariaDB 的資料表與欄位加上中文說明（註解），phpMyAdmin 打開就看得到中文（2026-11-30 使用者要求）。

說明來源：app/content/db_comments.json（由資料字典 docs/01_正式規格/正式報告書/資料字典_附件二格式_2026-11-27.md 整理，
另補 11-29 新增的 user_nav_preferences 與 student_profiles.deferred_graduation）。
- 資料表註解：「中文名稱：資料描述」；欄位註解：欄位的中文名稱。
- 做法：讀 SHOW CREATE TABLE 裡每個欄位的完整定義，只換掉（或加上）COMMENT 再 MODIFY 回去，型態、長度、可否空白、預設值都不變。
- 只動註解，不動資料。可以重複執行。資料庫裡沒有的表或欄位會略過並列出來。

用法（在專案根目錄）：
    python scripts/apply_db_comments.py            # 用 .env 的資料庫
    python scripts/apply_db_comments.py --dry-run  # 只列出要做什麼，不寫入
    DB_NAME=其他資料庫 DB_USER=root DB_PASSWORD= python scripts/apply_db_comments.py
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COMMENTS_FILE = ROOT / "app" / "content" / "db_comments.json"
COLUMN_LINE = re.compile(r"^\s+`(?P<name>[^`]+)`\s.*$")
COMMENT_PART = re.compile(r"\s+COMMENT\s+'(?:[^'\\]|\\.|'')*'")


def quote(text, limit):
    """SQL 字串：跳脫反斜線與單引號，並守住 MySQL 註解長度上限。"""
    text = text[:limit]
    return "'" + text.replace("\\", "\\\\").replace("'", "''") + "'"


def column_definitions(create_sql):
    """回傳 {欄位名: 不含結尾逗號、不含舊註解的完整定義}。"""
    result = {}
    for line in create_sql.splitlines():
        match = COLUMN_LINE.match(line)
        if match:
            definition = line.strip().rstrip(",")
            result[match.group("name")] = COMMENT_PART.sub("", definition)
    return result


def with_comment(definition, label):
    """把 COMMENT 加進欄位定義。MariaDB 的 JSON 欄位帶 CHECK (json_valid(...))，COMMENT 要放在 CHECK 前面，不然語法錯誤。"""
    comment = f" COMMENT {quote(label, 1000)}"
    check = definition.find(" CHECK (")
    return definition[:check] + comment + definition[check:] if check >= 0 else definition + comment


def build_statements(connection, comments):
    statements, skipped = [], []
    existing = {row[0] for row in connection.exec_driver_sql("SHOW TABLES")}
    for table, info in comments.items():
        if table not in existing:
            skipped.append(table)
            continue
        create_sql = connection.exec_driver_sql(f"SHOW CREATE TABLE `{table}`").fetchone()[1]
        definitions = column_definitions(create_sql)
        parts = []
        for column, label in info["columns"].items():
            if column not in definitions:
                skipped.append(f"{table}.{column}")
                continue
            parts.append(f"MODIFY COLUMN {with_comment(definitions[column], label)}")
        parts.append(f"COMMENT={quote(info['name'] + '：' + info['description'], 2000)}")
        statements.append((table, f"ALTER TABLE `{table}` " + ", ".join(parts)))
    return statements, skipped


def main():
    parser = argparse.ArgumentParser(description="幫資料表與欄位加上中文說明")
    parser.add_argument("--dry-run", action="store_true", help="只列出要做什麼，不寫入")
    args = parser.parse_args()

    from app import create_app
    from app.extensions import db
    comments = json.loads(COMMENTS_FILE.read_text(encoding="utf-8"))
    app = create_app()
    with app.app_context():
        if db.engine.dialect.name not in ("mysql", "mariadb"):
            sys.exit("這支程式只給 MySQL／MariaDB 用（SQLite 沒有註解欄位）。")
        with db.engine.begin() as connection:
            statements, skipped = build_statements(connection, comments)
            if not args.dry_run:
                for _table, sql in statements:
                    connection.exec_driver_sql(sql)
        database = db.engine.url.database
    columns = sum(sql.count("MODIFY COLUMN") for _t, sql in statements)
    action = "會加上" if args.dry_run else "已加上"
    print(f"資料庫 {database}：{action}中文說明的資料表 {len(statements)} 張、欄位 {columns} 個。")
    if skipped:
        print("資料庫裡沒有、略過：" + "、".join(skipped))


if __name__ == "__main__":
    main()
