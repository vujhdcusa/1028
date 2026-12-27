"""替已經存在資料庫裡的修業科目表版本補上「各學期學分」（2026-12-28）。

為什麼要有這支：12-28 以前存進資料庫的科目明細沒有各學期學分，學生的畢業門檻頁會說
「科目表還沒有各學期的資料，暫時無法判斷進度」。這支從「本機已經有的 PDF」重新讀一次，只補那一欄。

- 不連網路：只讀 school/public-sources/修業科目表/ 和 tests/fixtures/curriculum/ 裡的 PDF（或用 --pdf-dir 指定資料夾）。
- 預設只試跑：列出每一版會補幾門，不寫入。確定要寫才加 --write。
- 預設只認「同一個檔案」（檔案雜湊和資料庫記的一樣）。手動修改過的版本沒有對應的檔案，
  加 --by-year 才會改用「同一入學年度」的 PDF；不管哪一種，都只補類別、名稱、學分三樣全部相同的科目，其餘不動。
- 只寫 curriculum_courses.term_credits_json 一欄，已經有資料的科目不覆蓋；不動版本狀態、不動其他資料表。
- 預設只處理已確認（published）的版本；加 --all 連待確認的也補。

用法（在專案根目錄；資料庫照平常的設定，例如 .env 的 DATABASE_URL）：
    python scripts/backfill_curriculum_terms.py                 試跑
    python scripts/backfill_curriculum_terms.py --write         真的寫入
    python scripts/backfill_curriculum_terms.py --db sqlite:///D:/某處/demo-5097.db --by-year   指定資料庫試跑
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_DIRS = (ROOT / "school" / "public-sources" / "修業科目表", ROOT / "tests" / "fixtures" / "curriculum")
YEAR_FILE = re.compile(r"^(\d{2,3})(?:年度入學五專修業科目表)?\.pdf$")


def local_pdfs(folders):
    """回傳（{雜湊: 路徑}, {入學年度: 路徑}）；同一年度有兩個檔時用先找到的。"""
    by_hash, by_year = {}, {}
    for folder in folders:
        for path in sorted(Path(folder).glob("*.pdf")) if Path(folder).is_dir() else []:
            by_hash.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), path)
            named = YEAR_FILE.match(path.name)
            if named:
                by_year.setdefault(int(named[1]), path)
    return by_hash, by_year


def backfill(folders=DEFAULT_DIRS, write=False, by_year=False, include_pending=False, log=print):
    """要在 app context 裡呼叫。回傳 [{version_id, admission_year, status, file, filled, already, unmatched}]。"""
    from app.extensions import db
    from app.models import CurriculumVersion
    from app.services import curriculum_parser as parser

    by_hash, year_files = local_pdfs(folders)
    statuses = ("published", "candidate", "check_failed") if include_pending else ("published",)
    versions = (CurriculumVersion.query.filter(CurriculumVersion.status.in_(statuses))
                .order_by(CurriculumVersion.admission_year, CurriculumVersion.id).all())
    report = []
    for version in versions:
        row = {"version_id": version.id, "admission_year": version.admission_year, "status": version.status,
               "file": None, "filled": 0, "already": 0, "unmatched": 0}
        report.append(row)
        path = by_hash.get(version.file_sha256) or (year_files.get(version.admission_year) if by_year else None)
        if path is None:
            log(f"{version.admission_year} 學年度（編號 {version.id}）：本機找不到同一個 PDF，略過。"
                + ("" if by_year else "手動修改過的版本可以加 --by-year。"))
            continue
        row["file"] = path.name
        try:
            parsed = parser.parse_pdf(path.read_bytes())
        except Exception as exc:  # noqa: BLE001  單一檔案讀不出來不影響其他版本
            log(f"{version.admission_year} 學年度（編號 {version.id}）：{path.name} 讀不出來（{str(exc)[:80]}），略過。")
            continue
        terms = {(course["category"], course["name"], course["credits"]): course["term_credits"]
                 for course in parsed["courses"] if course["term_credits"]}
        for course in version.courses:
            if course.term_credits_json:
                row["already"] += 1
            elif (course.category, course.name, course.credits) in terms:
                row["filled"] += 1
                if write:
                    course.term_credits_json = terms[(course.category, course.name, course.credits)]
            else:
                row["unmatched"] += 1
        log(f"{version.admission_year} 學年度（編號 {version.id}，{version.status}）：用 {path.name}，"
            f"{'補上' if write else '可以補'} {row['filled']} 門，原本就有 {row['already']} 門，"
            f"補不到 {row['unmatched']} 門（PDF 上沒有各學期學分，或科目被改過）。")
    if write:
        db.session.commit()
    else:
        db.session.rollback()
        log("以上是試跑，沒有寫入。確定要寫請加 --write。")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="替資料庫裡的修業科目表補上各學期學分（預設試跑，不連網路）。")
    parser.add_argument("--write", action="store_true", help="真的寫入；不加只試跑")
    parser.add_argument("--by-year", action="store_true", help="找不到同一個檔案時，改用同一入學年度的 PDF")
    parser.add_argument("--all", action="store_true", help="待確認的版本也補（預設只補已確認的）")
    parser.add_argument("--pdf-dir", action="append", help="PDF 資料夾，可以給好幾次；不給就用專案裡的兩個資料夾")
    parser.add_argument("--db", help="資料庫連線字串；不給就用平常的設定")
    args = parser.parse_args(argv)
    from app import create_app

    app = create_app({"SQLALCHEMY_DATABASE_URI": args.db} if args.db else None)
    with app.app_context():
        backfill(args.pdf_dir or DEFAULT_DIRS, write=args.write, by_year=args.by_year, include_pending=args.all)
    return 0


if __name__ == "__main__":
    sys.exit(main())
