"""把既有展示資料庫裡張小華（111534903，假學生）的專四課程與一張證照改成有出處的內容（2026-12-28 使用者決定）。

用法：python scripts/refresh_senior_demo.py <資料庫檔> [--apply]；不加 --apply 只試算。
只動這位學生：沒有來源文件的專四課程、「資料庫應用乙級」這張證照、示範自傳裡提到它的文字。套用前請先備份資料庫。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

OLD, NEW = "資料庫應用乙級", "電腦軟體設計乙級"


def refresh(username="111534903"):
    from app.extensions import db
    from app.models import AdmissionProgram, CredentialRecord, LearningCourseRecord, LearningProfileOutput, User
    from app.services import autobiography_service
    from scripts.run_demo import SENIOR_YEAR_FOUR
    student = User.query.filter_by(username=username).one()
    wanted = {(semester, name): (credits, score) for semester, name, credits, score in SENIOR_YEAR_FOUR}
    names = {name: key for key in wanted for name in [key[1]]}
    kept, removed = set(), 0
    for row in LearningCourseRecord.query.filter_by(student_id=student.id, school_year=4, source_document_id=None):
        key = names.get(row.course_name)
        if key and key not in kept:
            row.semester, (row.credits, row.score) = key[0], wanted[key]
            kept.add(key)
        else:
            db.session.delete(row)
            removed += 1
    for (semester, name), (credits, score) in wanted.items():
        if (semester, name) not in kept:
            db.session.add(LearningCourseRecord(student_id=student.id, school_year=4, semester=semester, course_name=name,
                                                normalized_course_name="".join(name.split()), credits=credits, score=score,
                                                confirmation_status="confirmed"))
    certificates = CredentialRecord.query.filter_by(student_id=student.id, credential_name=OLD, source_document_id=None).all()
    for certificate in certificates:
        certificate.credential_name = NEW
    db.session.flush()
    db.session.expire_all()
    texts = 0
    for output in LearningProfileOutput.query.filter_by(student_id=student.id):
        text = json.dumps(output.content_json, ensure_ascii=False)
        if OLD not in text:
            continue
        content = json.loads(text.replace("準備資料庫乙級時", "準備軟體設計乙級時").replace(OLD, NEW))
        program = db.session.get(AdmissionProgram, content.get("program_id"))
        if program:
            content["facts"] = autobiography_service.build_facts(student, program)["items"]
        output.content_json = content
        texts += 1
    db.session.flush()
    return {"留用課程": len(kept), "移除課程": removed, "新增課程": len(wanted) - len(kept), "證照": len(certificates), "自傳": texts}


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
