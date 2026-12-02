"""二技統測重點頁與小助手統測問答（2026-12-02）。全部是假資料，僅為測試資料；不呼叫真的 AI。

日期與類別對照：116 學年度科技校院二年制統一入學測驗簡章（技專校院入學測驗中心）原文。
"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import assistant_service, tcte_2y
from app.services.knowledge_service import search


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = [User(username="tcte-s", display_name="測試學生", role="student"),
                 User(username="tcte-t", display_name="測試導師", role="teacher"),
                 User(username="tcte-chief", display_name="測試主任", role="staff", job_title="主任")]
        for user in users:
            user.set_password("fake-test-password")
        db.session.add_all(users)
        db.session.commit()
    return app


def client_for(app, username):
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def test_dates_and_categories_match_the_pdf_text():
    data = tcte_2y.load()
    assert data["source"]["pdf_page_count"] == 35
    dates = {d["item"]: d["date_text"] for d in data["dates"]}
    assert dates["報名"] == "115.11.30(星期一)上午9 時起～115.12.07(星期一)下午5 時止"
    assert dates["報名結果網路查詢及確認"].startswith("116.01.08(星期五)")
    assert dates["統一入學測驗考試"] == "116.04.25(星期日)"
    assert dates["成績查詢"] == "116.05.13(星期四)下午2 時起"
    assert dates["申請成績複查"] == "116.05.13(星期四)下午2 時起～116.05.17(星期一)下午5 時止"
    cats = {c["code"]: c for c in data["categories"]}
    assert cats["01"]["name"] == "護理類" and cats["01"]["subjects"] == ["國文", "英文", "解剖生理學", "基本護理學"]
    assert cats["02"]["name"] == "共同類" and cats["02"]["subjects"] == ["國文", "英文"]
    assert tcte_2y.quote("one_category")["text"].endswith("考生限擇一類別報考。")
    assert tcte_2y.quote("multiple_choice")["text"] == "各科目均為選擇題型，其為單一選擇題；答錯不倒扣。每科均以100 分為滿分。"
    assert tcte_2y.quote("online_only")["text"] == "具備報考資格者，一律採用網路報名。"
    reminder = tcte_2y.quote("school_decides")
    assert reminder["printed_page"] == "III" and reminder["pdf_page"] == 5
    assert "是否採計統一入學測驗成績及採計類別(科目)" in reminder["text"]
    assert data["technical_not_used"]["text"] == "本學年度技優入學招生皆不採計二技統一入學測驗之成績。"


def test_page_needs_login(app):
    assert app.test_client().get("/student/tcte-2y").status_code in (302, 401)


@pytest.mark.parametrize("username", ["tcte-s", "tcte-t", "tcte-chief"])
def test_three_roles_can_open_the_page(app, username):
    html = client_for(app, username).get("/student/tcte-2y").get_data(as_text=True)
    assert "116.04.25(星期日)" in html and "解剖生理學" in html and "02 共同類（2 科）" in html
    assert "由各二技招生學校自行決定" in html and "技優保送及甄審不採計統測" in html
    assert "116Reg_2y.pdf#page=3" in html and "116Reg_2y.pdf#page=5" in html
    assert 'href="/student/technical-bonus"' in html  # 兩頁互相連結


def test_bonus_page_links_back(app):
    html = client_for(app, "tcte-s").get("/student/technical-bonus").get_data(as_text=True)
    assert 'href="/student/tcte-2y"' in html


def test_assistant_answers_when_is_the_exam_with_source(app):
    def fake_chat(*args, **kwargs):
        raise AssertionError("統測問題要由系統直接回答")

    with app.app_context():
        student = User.query.filter_by(username="tcte-s").one()
        result = assistant_service.ask(student, "統測什麼時候考？", chat=fake_chat)
    answer = result["answer"]
    assert "116.04.25(星期日)" in answer and "115.11.30" in answer and "116.05.13" in answer
    assert "第 I 頁" in answer and "第 III 頁" in answer and "各二技招生學校自行決定" in answer
    assert "不採計" in answer and "/student/tcte-2y" in answer
    assert any("116Reg_2y.pdf#page=" in s["url"] for s in result["sources"])
    assert {"label": "看二技統測重點", "url": "/student/tcte-2y"} in result["links"]


def test_school_specific_question_is_left_to_program_data():
    assert tcte_2y.is_tcte_question("臺北商大資管系要不要考統測")
    assert tcte_2y.mentions_school("臺北商大資管系要不要考統測")
    assert not tcte_2y.mentions_school("統測什麼時候考")


def test_knowledge_search_finds_the_tcte_document():
    results = search("統測 考試日期 科目")
    assert any(r["title"] == "116 二技統一入學測驗（統測）重點" for r in results)
