"""把既有展示資料庫裡王小明、林小美（假學生）的課程改成 113 學年度修業科目表的課名、學期、學分（2026-12-28 使用者決定）。

用法：python scripts/refresh_junior_demo.py <資料庫檔> [--apply]；不加 --apply 只試算。
只動這兩位沒有來源文件的課程，分數不變；送審快照原本和現況一致的，改存新內容。套用前請先備份資料庫。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def refresh():
    from app.extensions import db
    from app.models import AdmissionProgram, LearningCourseRecord, PackageReview, User
    from app.services import review_snapshot_service
    from scripts.run_demo import JUNIOR_COURSES
    result = {}
    for username, wanted in JUNIOR_COURSES.items():
        student = User.query.filter_by(username=username).one()
        rows = LearningCourseRecord.query.filter_by(student_id=student.id, source_document_id=None).order_by(LearningCourseRecord.id).all()
        if [row.score for row in rows] != [score for *_, score in wanted]:
            raise SystemExit(f"{username} 的課程和示範資料不一樣（可能有人改過），沒有更動")
        in_sync = []
        for review in PackageReview.query.filter_by(student_id=student.id):
            program = db.session.get(AdmissionProgram, review.rule_version_id)
            if not review_snapshot_service.changed_since_sent(student, program, review):
                in_sync.append((program, review))
        for row, (year, semester, name, credits, _score) in zip(rows, wanted):
            row.school_year, row.semester, row.course_name, row.normalized_course_name, row.credits = year, semester, name, name, credits
        db.session.flush()
        db.session.expire_all()
        for program, review in in_sync:
            snapshot = review_snapshot_service.build_snapshot(student, program)
            snapshot["taken_at"] = (review.snapshot_json or {}).get("taken_at")
            review.snapshot_json, review.readiness_percent = snapshot, snapshot["readiness"]
        result[username] = {"課程": len(rows), "送審快照": len(in_sync)}
    db.session.flush()
    return result


def main():
    from app import create_app
    from app.extensions import db
    path = Path(sys.argv[1]).resolve()
    if not path.is_file():
        raise SystemExit("找不到資料庫檔")
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path.as_posix()}"})
    with app.app_context():
        result = refresh()
        if "--apply" in sys.argv:
            db.session.commit()
        else:
            db.session.rollback()
        print("已套用" if "--apply" in sys.argv else "試算", result)


if __name__ == "__main__":
    main()
