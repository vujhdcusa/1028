"""修業科目表各學期學分＋照年級看進度（2026-12-28）。（僅為測試資料）

夾具是資管科網頁公開的官方 PDF（tests/fixtures/curriculum/）；學生、成績、證照都是編的，僅為測試資料。全程不連網路。
"""
import copy
import importlib.util
from datetime import date
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import (CredentialRecord, CurriculumCourse, CurriculumVersion, LearningCourseRecord,
                        StudentProfile, TransferCreditRecord, User)
from app.services import curriculum_agent_service as agent
from app.services import curriculum_parser as parser
from app.services import graduation_check_service as svc

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "curriculum"
REQUIRED_BY_TERM_111 = [29, 28, 28, 24, 22, 23, 13, 0, 8, 6]  # PDF 上印的「各學期必修學分數」
GRADE4_FIRST = date(2025, 10, 1)   # 111 入學：114 上＝專四上，已結束 6 個學期
GRADE4_SECOND = date(2026, 3, 1)   # 114 下＝專四下，已結束 7 個學期


def _pdf(year):
    return (FIXTURES / f"{year}.pdf").read_bytes()


# ---- 解析 ----
def test_reads_term_credits_for_each_course():
    courses = {(c["category"], c["name"]): c for c in parser.parse_pdf(_pdf(111))["courses"]}
    assert courses[("一般科目必修", "國文")]["term_credits"] == [2, 2, 2, 2, 0, 0, 0, 0, 0, 0]
    assert courses[("院定必修", "實務專題")]["term_credits"] == [0, 0, 0, 0, 0, 0, 0, 0, 1, 1]
    assert courses[("一般科目必修", "歷史")]["term_credits"] == [0, 0, 0, 2, 0, 0, 0, 0, 0, 0]
    assert courses[("校定必修", "康寧勞作教育")]["term_credits"] == [0] * 10      # 0 學分的課：有讀到，都是 0
    assert courses[("校外實習", "資訊管理企業實習")]["term_credits"] == [0, 0, 0, 0, 0, 0, 0, 9, 0, 0]  # 專四下全學期實習
    assert courses[("微學分", "微學分(一)")]["term_credits"] is None               # PDF 上沒有排學期


def test_required_terms_add_up_to_what_the_pdf_prints():
    for year, expected in ((110, REQUIRED_BY_TERM_111), (111, REQUIRED_BY_TERM_111),
                           (114, [30, 28, 27, 25, 22, 22, 13, 0, 8, 6])):
        result = parser.parse_pdf(_pdf(year))
        required = [c for c in result["courses"] if c["category"] in parser.REQUIRED_CATEGORIES]
        assert all(c["term_credits"] for c in required), year
        assert [sum(c["term_credits"][t] for c in required) for t in range(10)] == expected, year
        assert sum(expected) == result["totals"]["required"]
        check = parser.run_checks(result)[-1]
        assert check["ok"] and "都讀到各學期學分" in check["detail"]


def test_text_only_parse_has_no_term_credits_and_still_passes_checks():
    result = parser.parse_text(parser.page_texts(_pdf(111)))
    assert all(c["term_credits"] is None for c in result["courses"])
    checks = parser.run_checks(result)
    assert all(c["ok"] for c in checks) and "沒有各學期學分的資料" in checks[-1]["detail"]


def test_course_whose_terms_do_not_add_up_is_treated_as_unread():
    pages, positions = parser.page_layout(_pdf(111))
    lines = pages[0].splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("國文 Chinese 8 8 "))
    # 模擬 PDF 印錯：國文總學分印成 9，各學期還是 2+2+2+2
    pages[0] = pages[0].replace("國文 Chinese 8 8 ", "國文 Chinese 9 9 ")
    positions[0][index] = [("9", x) if n in (2, 3) else (word, x) for n, (word, x) in enumerate(positions[0][index])]
    result = parser.parse_text(pages, positions)
    courses = {(c["category"], c["name"]): c for c in result["courses"]}
    assert courses[("一般科目必修", "國文")]["credits"] == 9
    assert courses[("一般科目必修", "國文")]["term_credits"] is None
    assert courses[("一般科目必修", "英文")]["term_credits"] == [2, 2, 2, 2, 0, 0, 0, 0, 0, 0]  # 其他課照常
    note = parser.term_check(result)
    assert note["ok"] is True and "國文" in note["detail"] and "對不上" in note["detail"]


def test_number_outside_any_term_column_is_treated_as_unread():
    grid = [100 + 15 * i for i in range(20)]
    assert parser._term_credits([(2, 100), (2, 115)], grid, 2) == [2, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    assert parser._term_credits([(2, 107), (2, 122)], grid, 2) is None      # 落在兩欄中間
    assert parser._term_credits([(2, 115), (2, 130)], grid, 2) is None      # 學分落在時數那一欄
    assert parser._term_credits([(2, 100)], grid, 2) is None                 # 不成對
    assert parser._term_credits([(2, 100), (2, 115)], grid, 3) is None       # 加起來不等於總學分
    assert parser._term_credits(None, grid, 2) is None


def test_missing_term_credits_do_not_fail_the_version():
    result = parser.parse_pdf(_pdf(111))
    next(c for c in result["courses"] if c["name"] == "國文")["term_credits"] = None
    checks = parser.run_checks(result)
    assert all(check["ok"] for check in checks)
    assert "必修有 1 門讀不到各學期學分" in checks[-1]["detail"] and "國文" in checks[-1]["detail"]


# ---- 存進資料庫 ----
def fake_fetch(url):
    if url == agent.INDEX_URL:
        return (FIXTURES / "index.html").read_bytes(), "text/html"
    if url.endswith("369604849.pdf"):
        return _pdf(111), "application/pdf"
    raise AssertionError(f"不該下載 {url}")


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "CURRICULUM_FETCH": fake_fetch})
    with app.app_context():
        db.create_all()
        admin = User(username="adm", display_name="adm（僅為測試資料）", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        yield app


def publish_111():
    admin = User.query.filter_by(username="adm").one()
    assert agent.check_updates(admin, fetch=fake_fetch, years=(111,))["created"] == [111]
    version = CurriculumVersion.query.filter_by(admission_year=111).order_by(CurriculumVersion.id.desc()).first()
    agent.publish(version, admin)
    db.session.commit()
    return version


def test_agent_stores_term_credits_and_version_stays_confirmable(app):
    version = publish_111()
    assert version.status == "published" and version.checks_json[-1]["ok"] is True
    stored = {(c.category, c.name): c.term_credits_json for c in version.courses}
    assert stored[("一般科目必修", "國文")] == [2, 2, 2, 2, 0, 0, 0, 0, 0, 0]
    assert stored[("微學分", "微學分(一)")] is None
    assert svc._scheduled_required(111) == REQUIRED_BY_TERM_111


def test_uploaded_pdf_also_stores_term_credits(app):
    version = agent.import_pdf(111, "111.pdf", _pdf(111), User.query.filter_by(username="adm").one())
    assert version.status == "candidate"
    assert {c.name: c.term_credits_json for c in version.courses}["實務專題"] == [0, 0, 0, 0, 0, 0, 0, 0, 1, 1]


def test_manual_edit_keeps_term_credits_of_untouched_courses(app):
    base = publish_111()
    courses = [{"category": c.category, "name": c.name, "english": c.english_name or "", "credits": c.credits,
                "hours": c.hours, "note": c.note or ""} for c in base.courses]
    courses.append({"category": "專業選修", "name": "測試選修（僅為測試資料）", "english": "", "credits": 3,
                    "hours": 3, "note": ""})
    edited = agent.save_edited(base, 111, {"total": 220, "required": 181, "elective": 39}, courses,
                               User.query.filter_by(username="adm").one())
    stored = {(c.category, c.name): c.term_credits_json for c in edited.courses}
    assert stored[("一般科目必修", "國文")] == [2, 2, 2, 2, 0, 0, 0, 0, 0, 0]
    assert stored[("專業選修", "測試選修（僅為測試資料）")] is None


# ---- 照年級看進度 ----
def make_student(username, admission_year=111):
    student = User(username=username, display_name=f"{username}（僅為測試資料）", role="student")
    student.set_password("pw")
    db.session.add(student)
    db.session.flush()
    db.session.add(StudentProfile(user_id=student.id, student_no=username, class_name="資管科四甲",
                                  admission_year=admission_year))
    db.session.flush()
    return student


def add_course(student, name, credits, school_year, semester, score=80):
    db.session.add(LearningCourseRecord(student_id=student.id, course_name=name,
                                        normalized_course_name="".join(name.split()), credits=credits, score=score,
                                        confirmation_status="confirmed", school_year=school_year, semester=semester))
    db.session.flush()


def add_terms(student, today, required_each, elective_each=0, skip=()):
    """每個已結束的學期各放一門必修（國文）、一門選修（會計實務）；學分是編的，僅為測試資料。"""
    for year, semester in svc.student_stage(111, today)["ended_terms"]:
        if (year, semester) in skip:
            continue
        add_course(student, "國文", required_each, year, semester)
        if elective_each:
            add_course(student, "會計實務", elective_each, year, semester)


def add_certificates(student, count=3):
    for name in ("電腦軟體應用", "網頁設計", "電腦硬體裝修")[:count]:
        db.session.add(CredentialRecord(student_id=student.id, credential_name=name, level="丙級",
                                        issue_date=date(2025, 1, 1), confirmation_status="confirmed"))
    db.session.flush()


def test_on_track(app):
    publish_111()
    student = make_student("s_ontrack")
    add_terms(student, GRADE4_FIRST, required_each=26)   # 6 學期 × 26 = 156，科目表到專三下是 154
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert (result["status"], result["through"], result["expected"], result["earned"], result["behind"]) == (
        "on_track", "專三下", 154, 156, 0)
    assert result["text"] == "照 111 學年度入學的修業科目表，到專三下結束應修完必修 154 學分，你已通過 156 學分，進度跟得上。"


def test_behind(app):
    publish_111()
    student = make_student("s_behind")
    add_terms(student, GRADE4_FIRST, required_each=25)   # 150，落後 4
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert (result["status"], result["expected"], result["earned"], result["behind"]) == ("behind", 154, 150, 4)
    assert result["text"] == "照 111 學年度入學的修業科目表，到專三下結束應修完必修 154 學分，你已通過 150 學分，落後 4 學分。"


def test_failed_course_does_not_count(app):
    publish_111()
    student = make_student("s_failed")
    add_terms(student, GRADE4_FIRST, required_each=26, skip=((113, "下"),))
    add_course(student, "國文", 26, 113, "下", score=40)  # 不及格：有成績單，但學分不算
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert (result["status"], result["earned"], result["behind"]) == ("behind", 130, 24)


def test_no_term_data_cannot_tell(app):
    student = make_student("s_nodata")
    add_terms(student, GRADE4_FIRST, required_each=26)
    # 沒有管理員確認的版本（只用 CSV 底稿）
    assert svc.schedule_progress(student, today=GRADE4_FIRST)["text"] == svc.SCHEDULE_NO_DATA
    # 有確認版，但科目明細是 12-28 以前存的，沒有各學期學分
    version = publish_111()
    for course in version.courses:
        course.term_credits_json = None
    db.session.flush()
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert result["status"] == "unknown" and result["text"] == "科目表還沒有各學期的資料，暫時無法判斷進度。"
    assert result["expected"] is None and result["behind"] is None


def test_missing_transcript_cannot_tell(app):
    publish_111()
    student = make_student("s_missing")
    add_terms(student, GRADE4_FIRST, required_each=26, skip=((112, "下"),))
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert result["status"] == "unknown" and result["behind"] is None
    assert result["text"] == "這些學期還沒有已確認的成績單：112下，暫時無法判斷進度。"
    nothing = make_student("s_nothing")
    assert svc.schedule_progress(nothing, today=GRADE4_FIRST)["text"] == "還沒有已確認的成績單，暫時無法判斷進度。"


def test_unmatched_course_cannot_tell_and_first_term_has_nothing_to_compare(app):
    publish_111()
    student = make_student("s_unmatched")
    add_terms(student, GRADE4_FIRST, required_each=26)
    add_course(student, "科目表上沒有的課（僅為測試資料）", 2, 113, "下")
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert result["status"] == "unknown" and "對不到科目表" in result["text"]
    fresh = make_student("s_fresh")
    first = svc.schedule_progress(fresh, today=date(2022, 10, 1))  # 111 上＝專一上
    assert first["status"] == "on_track" and first["expected"] == 0 and "還沒有已經結束的學期" in first["text"]


def test_unfinished_transfer_credit_cannot_tell(app):
    publish_111()
    student = make_student("s_transfer")
    add_terms(student, GRADE4_FIRST, required_each=26)
    record = TransferCreditRecord(student_id=student.id, status="submitted")   # 抵免送件了但還沒完成
    db.session.add(record)
    db.session.flush()
    result = svc.schedule_progress(student, today=GRADE4_FIRST)
    assert (result["status"], result["expected"], result["earned"], result["behind"]) == ("unknown", 154, None, None)
    assert result["text"] == "抵免還沒完成，暫時無法判斷進度。"
    record.status = "completed"                                                # 抵免完成後就照常比對
    db.session.flush()
    assert svc.schedule_progress(student, today=GRADE4_FIRST)["status"] == "on_track"


# ---- 既有四種整體狀態完全不變 ----
def _four_students():
    """同一批資料上的四種整體狀態；回傳 [(學生, 檢核日, 預期狀態)]。"""
    met = make_student("s_met")
    add_terms(met, GRADE4_SECOND, required_each=26, elective_each=6)   # 必修 182、選修 42
    add_certificates(met)
    gap = make_student("s_gap")
    add_terms(gap, GRADE4_SECOND, required_each=5)                     # 專四下、差太多，補不完
    waiting = make_student("s_waiting")
    add_terms(waiting, GRADE4_FIRST, required_each=26, skip=((112, "下"),))
    progress = make_student("s_progress")
    add_terms(progress, GRADE4_FIRST, required_each=25)
    return [(met, GRADE4_SECOND, "met"), (gap, GRADE4_SECOND, "gap"),
            (waiting, GRADE4_FIRST, "waiting"), (progress, GRADE4_FIRST, "progress")]


def _snapshot(rows):
    return [(svc.student_status(student, today=today)["key"], copy.deepcopy(svc.assess(student, today=today)),
             copy.deepcopy(svc.evaluate(student)))
            for student, today, _ in rows]


def test_existing_overall_statuses_are_untouched(app):
    rows = _four_students()
    before = _snapshot(rows)                      # 只有 CSV 底稿、沒有各學期學分
    assert [key for key, _, _ in before] == [expected for _, _, expected in rows]
    version = publish_111()                       # 確認版有各學期學分
    with_terms = _snapshot(rows)
    schedules = [svc.schedule_progress(student, today=today)["status"] for student, today, _ in rows]
    assert schedules == ["on_track", "behind", "unknown", "behind"]
    after_calls = _snapshot(rows)                 # 叫過 schedule_progress 之後
    for course in version.courses:
        course.term_credits_json = None
    db.session.flush()
    without_terms = _snapshot(rows)               # 同一版但沒有各學期學分
    assert [key for key, _, _ in with_terms] == [expected for _, _, expected in rows]
    assert with_terms == after_calls == without_terms
    # assess() 的鍵沒有多、沒有少；四個項目的結果和沒有確認版時一樣（依據文字會換成確認版，這是原本就有的行為）
    for (_, old, _), (_, new, _) in zip(before, with_terms):
        assert set(new) == {"stage", "items"} and new["stage"] == old["stage"]
        assert {name: (item["result"], item["amount"]) for name, item in new["items"].items()} == {
            name: (item["result"], item["amount"]) for name, item in old["items"].items()}


# ---- 學生自己的畢業門檻頁 ----
def _page(app, student):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = student.id
    response = client.get("/student/graduation-check")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_student_page_shows_one_sentence(app, monkeypatch):
    monkeypatch.setattr(svc, "check_today", lambda: GRADE4_FIRST)
    student = make_student("s_page")
    add_terms(student, GRADE4_FIRST, required_each=25)
    db.session.commit()
    assert "科目表還沒有各學期的資料，暫時無法判斷進度。" in _page(app, student)
    publish_111()
    html = _page(app, student)
    assert "到專三下結束應修完必修 154 學分，你已通過 150 學分，落後 4 學分。" in html
    assert html.count('data-schedule="behind"') == 1


# ---- 補資料指令 ----
def _backfill_module():
    spec = importlib.util.spec_from_file_location("backfill_curriculum_terms",
                                                  ROOT / "scripts" / "backfill_curriculum_terms.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backfill_is_dry_run_unless_asked_to_write(app):
    version = publish_111()
    for course in version.courses:
        course.term_credits_json = None
    db.session.commit()
    module, said = _backfill_module(), []
    report = module.backfill(folders=[FIXTURES], write=False, log=said.append)
    assert report[0]["filled"] == len(version.courses) - 4 and report[0]["unmatched"] == 4   # 四門微學分沒有排學期
    assert CurriculumCourse.query.filter(CurriculumCourse.term_credits_json.isnot(None)).count() == 0
    assert svc._scheduled_required(111) is None and "沒有寫入" in said[-1]
    module.backfill(folders=[FIXTURES], write=True, log=said.append)
    assert svc._scheduled_required(111) == REQUIRED_BY_TERM_111
    assert module.backfill(folders=[FIXTURES], write=True, log=said.append)[0]["filled"] == 0   # 再跑一次不會重寫
