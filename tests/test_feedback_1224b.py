"""2026-12-24 回報 F-280、F-291、F-292 的修正。全部假資料，僅為測試資料。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest

from app import create_app
from app.extensions import db
from app.models import Portfolio, StudentProfile, User
from app.services import application_limits, assistant_agent_service as agent, assistant_service, audit_service, tcte_2y


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 't.db').as_posix()}", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="stu", display_name="測試生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="111000001", class_name="資管五甲", admission_year=111))
        db.session.commit()
    yield app
    with app.app_context():
        db.engine.dispose()


def test_how_many_departments_is_answered_from_the_prospectus(app, monkeypatch):
    program = SimpleNamespace(school_name="國立臺中科技大學", admission_year=115)
    monkeypatch.setattr(assistant_service, "mentioned_programs", lambda *_: ([program], []))
    with app.app_context():
        user = User.query.one()
        reply = assistant_service.ask(user, "臺中科大資管系日間部最多可以報幾個系？", chat=lambda *a, **k: pytest.fail("不該問 AI"))
        assert "最多報 2 個系" in reply["answer"] and "不是報名資格" in reply["answer"]
        assert "技優" not in reply["answer"]        # 問日間部就只答日間部
        assert "最多報 5 個校系" in agent.rule_answer(user, "臺中科大技優甄審最多可以報幾個系？")[0]
    monkeypatch.setattr(application_limits, "for_school", lambda *_: [])
    with app.app_context():
        assert "不代表沒有限制" in agent.rule_answer(User.query.one(), "臺中科大最多可以報幾個系？")[0]


def test_pathway_difference_and_certificate_remedy(app):
    with app.app_context():
        user = User.query.one()
        path = agent.rule_answer(user, "四技二專和二技差在哪裡？")[0]
        assert "兩年" in path and "四年" in path
        remedy = agent.rule_answer(user, "證照沒考到 3 張怎麼辦？")[0]
        assert "加選六學分專業選修" in remedy and "競賽前三名" in remedy and "你目前的狀況" in remedy
        assert agent.rule_answer(user, "畢業門檻要幾張證照？") is None


@pytest.mark.parametrize("today, words", [
    (date(2026, 11, 20), "還沒開始"), (date(2026, 12, 1), "現在可以報名"), (date(2026, 12, 24), "現在不能報名了"),
])
def test_tcte_answers_by_today(app, today, words):
    with app.app_context():
        assert words in tcte_2y.today_line(today)


def test_two_simultaneous_submits_save_only_one_record(app):
    data = {"title": "重複送出測試", "category": "competition", "description": "僅為測試資料", "school_year": "3", "semester": "1"}

    def send(_):
        client = app.test_client()
        client.post("/login", data={"username": "stu", "password": "pw"})
        return client.post("/student/portfolio", data=data).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(send, range(4)))
    with app.app_context():
        assert codes == [302] * 4 and Portfolio.query.count() == 1


def test_audit_log_says_which_switch(app):
    with app.app_context():
        assert audit_service.label("system.maintenance_switch") == "切換維護模式"
        assert audit_service.label("system.password_change_switch").startswith("切換功能開關：修改密碼")
        assert audit_service.label("沒登記的動作") == "其他操作"
