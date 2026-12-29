"""把既有展示資料庫裡名單學生的課程，換成照學校修業科目表排的版本（2026-12-28）。

用法：python scripts/refresh_roster_courses.py <資料庫檔> [--apply]
沒有 --apply 只算給你看，不寫入。只動顯示名稱有「（僅為測試資料）」、而且沒有上傳過成績單的學生；
證照、志願序、放榜都不動；送審快照原本和現況一致的，改存新課程的內容，學生頁才不會變成「送審後資料有變動」。
套用前請先備份資料庫。
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def refresh(apply=False):
    """回傳 (換掉幾位, 舊筆數, 新筆數, 略過幾位)；apply=False 時全部復原。"""
    from app.extensions import db
    from app.models import (AdmissionProgram, LearningCourseRecord, PackageReview, StudentAdmissionResult,
                            StudentProfile, User)
    from app.services import review_snapshot_service, roster_courses
    from app.services.journey_service import academic_year_of
    from app.services.roster_seed import TEST_MARK
    current = academic_year_of(date.today())
    finished = {row[0] for row in db.session.query(StudentAdmissionResult.student_id)}
    uploaded = {row[0] for row in db.session.query(LearningCourseRecord.student_id)
                .filter(LearningCourseRecord.source_document_id.isnot(None))}
    students = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                .filter(User.role == "student", User.display_name.contains(TEST_MARK)).all())
    targets = [student for student in students if student.id not in uploaded]
    in_sync = []  # 換課程之前，快照和現況一致的送審
    for student in targets:
        for review in PackageReview.query.filter_by(student_id=student.id):
            program = db.session.get(AdmissionProgram, review.rule_version_id)
            if not review_snapshot_service.changed_since_sent(student, program, review):
                in_sync.append((student, program, review))
    rows, old = [], 0
    for student in targets:
        profile = student.student_profile
        grade = min(max(current - profile.admission_year + 1, 1), 6)
        old += LearningCourseRecord.query.filter_by(student_id=student.id).delete()
        rows += roster_courses.course_rows(student.id, profile.student_no, profile.admission_year,
                                           min((grade - 1) * 2, 10), complete=student.id in finished)
    db.session.bulk_insert_mappings(LearningCourseRecord, rows)
    db.session.flush()
    db.session.expire_all()
    for student, program, review in in_sync:
        snapshot = review_snapshot_service.build_snapshot(student, program)
        snapshot["taken_at"] = (review.snapshot_json or {}).get("taken_at")
        review.snapshot_json, review.readiness_percent = snapshot, snapshot["readiness"]
    db.session.commit() if apply else db.session.rollback()
    return len(targets), old, len(rows), len(students) - len(targets)


def main():
    path = Path(sys.argv[1]).resolve()
    if not path.is_file():
        raise SystemExit("找不到資料庫檔")
    from app import create_app
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path.as_posix()}"})
    apply = "--apply" in sys.argv
    with app.app_context():
        count, old, new, skipped = refresh(apply)
    print(f"{'已套用' if apply else '試算（沒有寫入）'}：{count} 位學生，課程 {old} 筆換成 {new} 筆，略過 {skipped} 位")


if __name__ == "__main__":
    main()
