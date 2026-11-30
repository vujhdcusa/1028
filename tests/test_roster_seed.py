"""高峰時期名單（2026-11-28）：筆數、可重複執行、不覆蓋管理員給的身分組。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import identities, roster_seed

TODAY = date(2026, 11, 28)  # 115 學年度


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "SECRET_KEY": "test-roster"})
    with app.app_context():
        db.create_all()
        yield app


def test_seed_counts(app):
    added = roster_seed.seed(TODAY)
    assert added == {"teachers": 22, "staff": 1, "students": 360, "delayed": 6, "transfer": 10, "emails": 0}
    assert User.query.filter_by(role="teacher").count() == 22
    assert User.query.filter_by(username="staff_01").one().job_title == "科助"
    assert User.query.filter_by(role="student").count() == 376
    delayed = StudentProfile.query.filter_by(admission_year=110).all()
    assert len(delayed) == 6 and all(p.class_name is None for p in delayed)
    classes = {p.class_name for p in StudentProfile.query if p.class_name}
    assert len(classes) == 10 and "五資一忠" in classes and "五資五孝" in classes
    assert StudentProfile.query.filter_by(class_name="五資三孝").count() == 36 + 3  # 三位轉學生插班


def test_students_marked_test_data_and_teachers_real(app):
    roster_seed.seed(TODAY)
    students = User.query.filter_by(role="student").all()
    assert all("僅為測試資料" in u.display_name for u in students)
    assert User.query.filter_by(username="t_02").one().display_name == "周建羽"
    assert all("僅為測試資料" not in u.display_name for u in User.query.filter_by(role="teacher"))


def test_seed_twice_no_duplicates(app):
    roster_seed.seed(TODAY)
    assert roster_seed.seed(TODAY) == {"teachers": 0, "staff": 0, "students": 0, "delayed": 0, "transfer": 0,
                                         "emails": 0}
    assert User.query.count() == 399  # 11-30 加顏家棟老師


def test_seed_keeps_admin_granted_identities(app):
    roster_seed.seed(TODAY)
    admin = User(username="adm", display_name="adm", role="admin")
    admin.set_password("pw")
    db.session.add(admin)
    teacher = User.query.filter_by(username="t_02").one()
    identities.grant(admin, teacher, "staff", "代理主任")
    db.session.commit()
    roster_seed.seed(TODAY)
    assert ("staff", "代理主任") in identities.available(User.query.filter_by(username="t_02").one())
    assert identities.available(User.query.filter_by(username="t_01").one()) == [("teacher", "副教授")]


def test_local_emails_fill_teachers_without_overwriting(app, tmp_path):
    """學校信箱放本機檔案（2026-11-29）：同名的老師填上，已有信箱的不覆蓋，重複信箱跳過。"""
    roster_seed.seed(TODAY)
    User.query.filter_by(username="t_03").one().email = "changed@example.test"  # 朱錦文：管理員改過
    db.session.commit()
    path = tmp_path / "teacher_emails.csv"
    lines = ["姓名,信箱", "周建羽,Teacher.A@example.test", "朱錦文,teacher.b@example.test",
             "查無此人,nobody@example.test", "彭賓鈺,teacher.a@example.test", "壞資料"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert roster_seed.apply_local_emails(path) == 1
    db.session.commit()
    assert User.query.filter_by(username="t_02").one().email == "teacher.a@example.test"
    assert User.query.filter_by(username="t_03").one().email == "changed@example.test"
    assert User.query.filter_by(username="t_04").one().email is None  # 信箱已被周建羽用掉
    assert roster_seed.apply_local_emails(path) == 0  # 重跑不重複


def test_testing_mode_ignores_instance_file(app):
    assert roster_seed.apply_local_emails() == 0


def test_transfer_students_appear_on_transfer_page(app):
    """2026-11-29 檢視：10 位轉學生要有轉學抵免紀錄，轉學生頁才列得出來；重跑不重複。"""
    from app.models import TransferCreditRecord
    from app.services import transfer_student_service
    roster_seed.seed(TODAY)
    roster_seed.seed(TODAY)
    assert TransferCreditRecord.query.count() == 10
    rows = transfer_student_service.rows()
    assert len(rows) == 10 and all("轉學生" in row["record"].student.display_name for row in rows)
