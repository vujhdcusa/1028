"""升學統計頁的畫面（一句話、階梯、國立私立的圓、管道排序、空資料）。使用者 2026-12-28。僅為測試資料。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentAdmissionResult, StudentOutcome, StudentProfile, User
from app.services import admission_results, teacher_scope

NATIONAL, PRIVATE = "國立測試科技大學", "測試私立科技大學"
# 八位合成學生：帳號 → 這個人回報了什麼（學校、結果、有沒有報到、管道），以及畢業去向
PEOPLE = {
    "a1": ([(NATIONAL, "admitted", True, "甄選入學")], None),
    "a2": ([(NATIONAL, "admitted", True, "甄選入學")], None),
    "a3": ([(PRIVATE, "admitted", True, "聯合登記分發")], None),
    "a4": ([(PRIVATE, "admitted", False, "聯合登記分發")], None),        # 錄取了還沒決定報到
    "a5": ([(PRIVATE, "rejected", False, "聯合登記分發")], None),        # 都沒錄取
    "a6": ([(NATIONAL, "waitlist", False, "甄選入學")], None),           # 備取，還在等
    "a7": ([], None),                                                    # 沒回報
    "a8": ([], "work"),                                                  # 不升學，只填去向
}


def seed(app):
    """把上面八位寫進資料庫，回傳帳號對編號。全部是合成資料。"""
    with app.app_context():
        db.create_all()
        for name, role, title in [("chief", "staff", "主任"), ("t1", "teacher", None)] + [(key, "student", None) for key in PEOPLE]:
            user = User(username=name, display_name=f"測試{name}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        ids = {u.username: u.id for u in User.query.all()}
        for index, (name, (results, outcome)) in enumerate(PEOPLE.items(), start=1):
            db.session.add(StudentProfile(user_id=ids[name], student_no=f"11153490{index}", class_name="測試甲班", admission_year=111))
            for school, result, enrolled, channel in results:
                db.session.add(StudentAdmissionResult(student_id=ids[name], school_name=school, department_name="資訊管理系", channel=channel,
                                                      result=result, enrolled=enrolled, waitlist_rank=4 if result == "waitlist" else None))
            if outcome:
                db.session.add(StudentOutcome(student_id=ids[name], kind=outcome))
        db.session.commit()
    return ids


@pytest.fixture
def setup(monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    ids = seed(app)
    monkeypatch.setattr(admission_results, "_graduating", lambda profile, today=None: True)   # 當成畢業班：每一位都要回報
    mine = ["a1", "a5", "a7"]                                                                 # 導師只帶這三位
    monkeypatch.setattr(teacher_scope, "students_for_teacher", lambda teacher: [db.session.get(User, ids[name]) for name in mine])
    return app, ids


def login(app, username):
    client = app.test_client()
    client.post("/staff/login", data={"username": username, "password": "pw"})
    return client


def text_of(page):
    """去掉樣式與標籤，只留畫面上讀得到的字。"""
    page = re.sub(r"<style.*?</style>", "", page, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def steps(page):
    """階梯四階：名稱 → 人數。"""
    return {name: int(count) for name, count in re.findall(
        r'ars-step__name">([^<]+)</span><span class="ars-step__count">(\d+) ', page)}


def test_staff_page_numbers_match_the_source(setup):
    app, ids = setup
    with app.app_context():
        s = admission_results.stats(admission_results.cohort_students(111))
        assert (s["total"], s["reported"], s["got_in"], s["enrolled"], s["national"], s["private"]) == (8, 6, 4, 3, 2, 1)
        assert (len(s["missing"]), len(s["no_offer"])) == (1, 1)
    page = login(app, "chief").get("/staff/admission-results?cohort=111").get_data(as_text=True)
    words = text_of(page)
    assert "應回報 8 人，已報到 3 人，其中國立 2 人。" in words
    assert steps(page) == {"應回報": 8, "已回報": 6, "至少錄取一所": 4, "已報到": 3}
    assert list(steps(page)) == ["應回報", "已回報", "至少錄取一所", "已報到"]             # 由左到右的順序
    assert "8 人中 6 人" in words and "8 人中 4 人" in words and "8 人中 3 人" in words
    # 兩階之間：要處理的連到下面名單，其餘的人數加起來要對得上
    assert 'href="#ars-missing" data-ars-missing>還有 1 人沒回報</a>' in page and 'id="ars-missing"' in page
    assert 'href="#ars-no-offer" data-ars-no-offer>1 人都沒錄取</a>' in page and 'id="ars-no-offer"' in page
    assert "另有 1 人不填學校，只填了畢業去向" in words                                    # 8 - 6 = 1 沒回報 + 1 只填去向
    assert "1 人還在等結果" in words                                                       # 6 - 4 = 1 都沒錄取 + 1 還在等
    assert "1 人錄取了，還沒決定報到" in words                                             # 4 - 3
    # 國立私立的圓：兩塊都寫人數
    assert "data-ars-pie-empty" not in page and "<svg" in page
    assert "國立 2 人" in words and "私立 1 人" in words and "已報到 3 人中，國立 2 人、私立 1 人" in words
    assert 'stroke-dasharray="33.33 50"' in page                                           # 3 人中 2 人國立：三分之二圈
    # 管道由多到少
    assert words.index("甄選入學 3 人中 2 人") < words.index("聯合登記分發 3 人中 1 人")
    assert "去向：就業 1 人" in words
    assert "下載升學名冊" in page and "下載名單（CSV）" not in page
    from pathlib import Path
    source = (Path(app.root_path) / "templates" / "admission_results_stats.html").read_text(encoding="utf-8")
    assert "<details" not in source and "gradient" not in source                           # 這個畫面檔自己不用摺疊區塊、不用漸層


def test_channels_are_sorted_in_the_page_even_if_the_source_is_not(setup):
    from flask import render_template
    app, ids = setup
    with app.test_request_context("/staff/admission-results"):
        chief = User.query.filter_by(username="chief").one()
        s = admission_results.stats(admission_results.cohort_students(111))
        s["channels"] = [("聯合登記分發", 1), ("甄選入學", 2)]                             # 故意倒過來
        words = text_of(render_template("admission_results_stats.html", user=chief, s=s, title="全科升學統計",
                                        link="admission_result.staff_results", export="#", years=[111], year=111))
    assert words.index("甄選入學 3 人中 2 人") < words.index("聯合登記分發 3 人中 1 人")


def test_teacher_sees_only_own_class_numbers(setup):
    app, ids = setup
    page = login(app, "t1").get("/teacher/admission-results").get_data(as_text=True)
    words = text_of(page)
    assert "班級升學統計" in words and "應回報 3 人，已報到 1 人，其中國立 1 人。" in words
    assert steps(page) == {"應回報": 3, "已回報": 2, "至少錄取一所": 1, "已報到": 1}
    assert "還有 1 人沒回報" in words and "1 人都沒錄取" in words and "錄取的人都決定報到了" in words
    assert "國立 1 人" in words and "私立 0 人" in words
    assert "測試a7" in words and "測試a2" not in words                                    # 別班的人不出現
    assert 'href="/teacher/students/%d/admission-results"' % ids["a7"] in page            # 名單點得進去
    assert "下載升學名冊" in page


def test_nobody_enrolled_shows_a_sentence_instead_of_the_circle(setup):
    app, ids = setup
    with app.app_context():
        StudentAdmissionResult.query.update({"enrolled": False})
        db.session.commit()
    for who, url in (("chief", "/staff/admission-results?cohort=111"), ("t1", "/teacher/admission-results")):
        page = login(app, who).get(url).get_data(as_text=True)
        assert "已報到 0 人，其中國立 0 人。" in text_of(page)
        assert "data-ars-pie-empty" in page and "還沒有人決定報到" in page and "ars-pie__national" not in page.split("</style>")[1]


def test_empty_cohort_and_empty_class_explain_themselves(setup, monkeypatch):
    app, ids = setup
    with app.app_context():
        StudentAdmissionResult.query.delete()
        StudentOutcome.query.delete()
        db.session.commit()
    monkeypatch.setattr(admission_results, "_graduating", lambda profile, today=None: False)
    for who, url, scope in (("chief", "/staff/admission-results?cohort=111", "這一屆"), ("t1", "/teacher/admission-results", "這一班")):
        response = login(app, who).get(url)
        page = response.get_data(as_text=True)
        assert response.status_code == 200 and "data-ars-empty" in page
        assert scope + "還沒有學生排志願序或回報放榜結果" in page
        assert "data-ars-ladder" not in page and "下載升學名冊" not in page                # 沒資料時按鈕照舊不出現


def test_everyone_reported_has_no_red_reminder(setup):
    app, ids = setup
    with app.app_context():
        for name in ("a5", "a7", "a8"):
            StudentAdmissionResult.query.filter_by(student_id=ids[name]).delete()
            db.session.add(StudentAdmissionResult(student_id=ids[name], school_name=NATIONAL, department_name="資訊管理系",
                                                  channel="甄選入學", result="admitted", enrolled=True))
        db.session.commit()
    page = login(app, "chief").get("/staff/admission-results?cohort=111").get_data(as_text=True)
    assert steps(page) == {"應回報": 8, "已回報": 8, "至少錄取一所": 7, "已報到": 6}
    assert "全部都回報了" in page and "data-ars-missing" not in page and "data-ars-no-offer" not in page
    assert 'class="ars-todo"' not in page
