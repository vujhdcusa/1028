"""二技簡章怎麼看（導覽頁）與簡章前後不一致提醒（2026-12-02）。全部是假資料，僅為測試資料；不呼叫真的 AI。

不一致：116 技優簡章印的第 11 頁（PDF 第 19 頁）國際展能節、國際科技展覽第1~3名寫 60％，
印的第 13 頁（PDF 第 21 頁）認可競賽表寫 55%。
"""
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import assistant_service, technical_bonus
from app.services.knowledge_service import search

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = [User(username="guide-s", display_name="測試學生", role="student"),
                 User(username="guide-t", display_name="測試導師", role="teacher"),
                 User(username="guide-chief", display_name="測試主任", role="staff", job_title="主任")]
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


def test_discrepancy_data_matches_the_pdf_pages():
    items = technical_bonus.discrepancies()
    assert len(items) >= 1
    item = next(x for x in items if x["id"] == "intl-expo-top3")
    assert item["a"] == {**item["a"], "text": "增加甄審實得總分60％", "printed_page": 11, "pdf_page": 19}
    assert item["b"] == {**item["b"], "text": "增加甄審實得總分55%", "printed_page": 13, "pdf_page": 21}
    assert "intl-top3" in item["row_ids"] and "展能節" in item["keywords"]
    contact = technical_bonus.load()["committee_contact"]
    assert contact["phone"] == "電話：02-27725333 分機231、209" and contact["fax"] == "傳真：02-27731655"
    assert contact["website"] == "https://www.jctv.ntut.edu.tw/enter/" and contact["pdf_page"] == 3


def test_page_needs_login(app):
    assert app.test_client().get("/student/twotech-guide").status_code in (302, 401)


@pytest.mark.parametrize("username", ["guide-s", "guide-t", "guide-chief"])
def test_guide_has_three_ways_three_cards_and_the_alert(app, username):
    html = client_for(app, username).get("/student/twotech-guide").get_data(as_text=True)
    first = html.split("data-guide-first", 1)[1].split("</section>", 1)[0]
    for way in ("申請入學", "技優保送及甄審", "二技統測"):
        assert way in first
    cards = html.split("data-guide-cards", 1)[1].split("</section>", 1)[0]
    assert cards.count("data-guide-card=") == 3
    assert 'href="/student/technical-bonus"' in cards and 'href="/student/tcte-2y"' in cards
    assert ('href="/student/targets?track=twotech"' in cards) == (username == "guide-s")
    alert = html.split('id="discrepancies"', 1)[1].split("</section>", 1)[0]
    assert "簡章前後不一致，請注意" in alert and "60％" in alert and "55%" in alert
    assert "116enter_general.pdf#page=19" in alert and "116enter_general.pdf#page=21" in alert
    assert "請直接向招生委員會確認" in alert and "02-27725333" in alert and "https://www.jctv.ntut.edu.tw/enter/" in alert
    assert "116Reg_2y.pdf" in html and "116enter_general.pdf" in html  # 每份簡章的官方網址
    # 主要按鈕最多 1 個；折疊不再折疊
    main = html.split("data-twotech-guide", 1)[1].split("guide__sources", 1)[0]
    assert main.count('class="button"') <= 1 and "<details" not in main


def test_bonus_page_shows_the_alert_next_to_the_row(app):
    html = client_for(app, "guide-s").get("/student/technical-bonus").get_data(as_text=True)
    row = html.split('data-bonus-row="intl-top3"', 1)[1].split("</tr>", 1)[0]
    assert 'data-bonus-conflict="intl-expo-top3"' in row and "55%" in row
    assert 'href="/student/twotech-guide#discrepancies"' in row
    card = html.split('data-bonus-card-row="intl-top3"', 1)[1].split("</div>", 1)[0]
    assert 'data-bonus-conflict="intl-expo-top3"' in card
    assert 'data-bonus-conflict' not in html.split('data-bonus-row="intl-merit"', 1)[1].split("</tr>", 1)[0]


def test_sidebar_has_one_entry_for_the_guide(app):
    html = client_for(app, "guide-s").get("/student/twotech-guide").get_data(as_text=True)
    assert 'href="/student/twotech-guide"' in html


def test_assistant_says_both_numbers_for_international_expo(app):
    def fake_chat(*args, **kwargs):
        raise AssertionError("加分問題要由系統直接回答")

    with app.app_context():
        student = User.query.filter_by(username="guide-s").one()
        result = assistant_service.ask(student, "國際科技展覽加幾分？", chat=fake_chat)
    answer = result["answer"]
    assert "60％" in answer and "55%" in answer and "第 11 頁" in answer and "第 13 頁" in answer
    assert "向招生委員會確認" in answer and "/student/twotech-guide#discrepancies" in answer
    urls = [s["url"] for s in result["sources"]]
    assert any(u.endswith("#page=19") for u in urls) and any(u.endswith("#page=21") for u in urls)
    assert result["links"][0] == {"label": "看簡章前後不一致的說明", "url": "/student/twotech-guide#discrepancies"}


def test_plain_certificate_answer_has_no_discrepancy_note():
    text = technical_bonus.answer("乙級證照可以加幾分")[0]
    assert "55%" not in text


def test_mobile_css_keeps_guide_in_one_column():
    css = (ROOT / "app" / "static" / "css" / "technical-bonus.css").read_text(encoding="utf-8")
    assert "overflow-x" not in css
    assert ".guide__ways > div { grid-template-columns: 1fr;" in css.split("@media (max-width: 720px)")[-1]


def test_knowledge_mentions_the_discrepancy():
    results = search("國際科技展覽 加分 55%")
    assert any("60％" in r["text"] and "55%" in r["text"] for r in results)
