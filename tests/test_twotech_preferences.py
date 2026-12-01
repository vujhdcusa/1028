from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentTarget, User
from app.services.admission_service import published_programs
from tests.test_autobiography import app, login  # noqa: F401


def test_five_preferences_reorder_and_remove(app):
    client = login(app)
    with app.app_context():
        for index in range(6):
            db.session.add(AdmissionProgram(program_code=f"DEMO-{index}", admission_year=115,
                                            school_name="測試學校", department_name="資訊管理系",
                                            admission_category="日間部申請入學", status="published"))
        db.session.commit()
        ids = [program.id for program in published_programs()][:6]
    for program_id in ids[:5]:
        assert client.post("/student/targets", data={"program_id": program_id}).status_code == 302
    assert client.post("/student/targets", data={"program_id": ids[5]}).status_code == 409
    order = ids[:5][::-1]
    assert client.post("/student/targets/preferences", data={"program_id": order}).status_code == 302
    client.post(f"/student/targets/{order[0]}/remove")
    with app.app_context():
        rows = StudentTarget.query.order_by(StudentTarget.preference_rank).all()
        assert [(row.rule_version_id, row.preference_rank) for row in rows] == list(zip(order[1:], range(1, 5)))


def test_reorder_rejects_duplicate_and_unowned_ids(app):
    client = login(app)
    with app.app_context():
        first, second = [program.id for program in published_programs()][:2]
    client.post("/student/targets", data={"program_id": first})
    for order in ([first, first], [first, second], []):
        assert client.post("/student/targets/preferences", data={"program_id": order}).status_code == 400


def test_legacy_over_limit_preserves_review_but_requires_selection(app):
    client = login(app)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        for index in range(6):
            db.session.add(AdmissionProgram(program_code=f"LEGACY-{index}", admission_year=115,
                                            school_name="測試學校", department_name="資訊管理系",
                                            admission_category="日間部申請入學", status="published"))
        db.session.flush()
        ids = [row.id for row in AdmissionProgram.query.filter(AdmissionProgram.program_code.like("LEGACY-%"))
               .order_by(AdmissionProgram.id)]
        db.session.add_all([StudentTarget(student_id=stu.id, rule_version_id=pid) for pid in ids])
        saved_review = PackageReview(student_id=stu.id, rule_version_id=ids[-1], status="confirmed")
        db.session.add(saved_review)
        db.session.commit()
        review_id = saved_review.id
    assert "待整理" in client.get("/student/targets").get_data(as_text=True)
    assert client.post("/student/autobiography/batch/start", data={"program_id": ids[0]}).status_code == 400
    assert client.post(f"/student/targets/{ids[0]}/review").status_code == 403
    assert client.post("/student/targets/preferences", data={"program_id": ids[:5]}).status_code == 302
    # 12-02 收藏與志願序：沒選進志願序的改成收藏（不刪除），送審紀錄保留、看得到，但不能再送審
    favorites = client.get("/student/favorites").get_data(as_text=True)
    assert "data-history-note" in favorites and f"/student/targets/{ids[-1]}" in favorites
    assert client.get(f"/student/package-reviews/{review_id}/result").status_code == 302
    assert client.post(f"/student/targets/{ids[-1]}/review").status_code == 403
    assert client.post("/student/autobiography/batch/start", data={"program_id": ids[-1]}).status_code == 400


def test_batch_uses_formal_order_only_for_checked_programs(app):
    client = login(app)
    with app.app_context():
        ids = [program.id for program in published_programs()][:3]
    assert len(ids) == 3
    for pid in ids:
        assert client.post("/student/targets", data={"program_id": pid}).status_code == 302
    assert client.post("/student/autobiography/batch/start").status_code == 400
    assert client.post("/student/targets/preferences", data={"program_id": ids[::-1]}).status_code == 302
    response = client.post("/student/autobiography/batch/start", data={"program_id": [ids[0], ids[2]]})
    assert response.status_code == 200
    job_id = response.get_json()["job_id"]
    job = client.get(f"/student/autobiography/batch/{job_id}/status").get_json()
    assert [item["program_id"] for item in job["items"]] == [ids[2], ids[0]]
    with app.app_context():
        assert PackageReview.query.count() == 0


def test_two_tabs_cannot_both_take_the_last_slot(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    from threading import Barrier

    from app import create_app
    from app.models import StudentProfile
    from app.services.journey_service import academic_year_of

    concurrent_app = create_app({
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'two-tabs.db').as_posix()}",
        "TESTING": True,
        "UPLOAD_FOLDER": str(tmp_path),
    })
    with concurrent_app.app_context():
        db.create_all()
        student = User(username="stu", display_name="測試學生", role="student")
        student.set_password("pw")
        db.session.add(student)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534100",
                                      admission_year=academic_year_of(date.today()) - 4))
        programs = [AdmissionProgram(program_code=f"CASE-{index}", admission_year=115,
                                     school_name="測試學校", department_name="資訊管理系",
                                     admission_category="日間部申請入學", status="published")
                    for index in range(6)]
        db.session.add_all(programs)
        db.session.flush()
        ids = [program.id for program in programs]
        db.session.add_all([StudentTarget(student_id=student.id, rule_version_id=pid,
                                          preference_rank=rank)
                            for rank, pid in enumerate(ids[:4], start=1)])
        db.session.commit()

    barrier = Barrier(2)

    def add(program_id):
        client = login(concurrent_app)
        barrier.wait(timeout=10)
        return client.post("/student/targets", data={"program_id": program_id}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(add, ids[4:])) == [302, 409]

    with concurrent_app.app_context():
        assert sorted(target.preference_rank for target in StudentTarget.query.all()) == [1, 2, 3, 4, 5]


def test_transfer_uses_separate_track_and_no_twotech_limit(app):
    client = login(app)
    with app.app_context():
        transfer = [AdmissionProgram(program_code=f"TRF-TEST-{i}", admission_year=115,
                                     school_name="測試大學", department_name="資訊管理學系",
                                     admission_category="插大（轉學考）", status="published")
                    for i in range(6)]
        db.session.add_all(transfer)
        db.session.commit()
        ids = [program.id for program in transfer]
    for pid in ids:
        assert client.post("/student/targets?track=transfer", data={"program_id": pid}).status_code == 302
    assert client.post("/student/autobiography/batch/start", data={"program_id": ids[0]}).status_code == 400
    page = client.get("/student/autobiography/batch?track=transfer")
    assert page.status_code == 200
    assert page.get_data(as_text=True).count('class="batch-paper"') == 6
    with app.app_context():
        assert all(row.preference_rank is None for row in StudentTarget.query.all())
