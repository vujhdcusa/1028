"""證照競賽加分頁與小助手加分問題（2026-12-02）。全部是假資料，僅為測試資料；不呼叫真的 AI。

數字對照：116 學年度二技技優保送及甄審入學招生簡章印的第 11～12 頁（PDF 第 19～20 頁）原文。
"""
import re
from datetime import date
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import CredentialRecord, Portfolio, StudentProfile, User
from app.services import assistant_service, technical_bonus
from app.services.knowledge_service import search

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = [User(username="bonus-s", display_name="測試學生", role="student"),
                 User(username="bonus-empty", display_name="測試學生二", role="student"),
                 User(username="bonus-t", display_name="測試導師", role="teacher"),
                 User(username="bonus-chief", display_name="測試主任", role="staff", job_title="主任")]
        for user in users:
            user.set_password("fake-test-password")
        db.session.add_all(users)
        db.session.flush()
        for student in users[:2]:
            db.session.add(StudentProfile(user_id=student.id, student_no=f"TEST-{student.id}", class_name="測試甲班",
                                          admission_year=111))
        student = users[0]
        db.session.add_all([
            CredentialRecord(student_id=student.id, credential_name="網頁設計乙級", level="乙級",
                             issuing_organization="勞動部", issue_date=date(2024, 11, 2), confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="電腦軟體應用丙級", level="丙級",
                             issuing_organization="勞動部", issue_date=date(2023, 5, 20), confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="未確認甲級", level="甲級",
                             issuing_organization="勞動部", confirmation_status="pending"),
            Portfolio(student_id=student.id, category="competition", school_year=3, semester=2,
                      title="全國技能競賽 網頁技術職類 第三名", status="confirmed"),
            Portfolio(student_id=student.id, category="competition", school_year=4, semester=1,
                      title="校園黑客松 最佳技術獎", status="confirmed"),
        ])
        db.session.commit()
    return app


def client_for(app, username):
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


# ---------- 資料檔 ----------

def test_data_file_shape_and_source():
    data = technical_bonus.load()
    src = data["source"]
    assert src["pdf_url"] == "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"
    assert src["table_printed_pages"] == [11, 12] and src["table_pdf_pages"] == [19, 20]
    assert len(data["rows"]) == 22 and len(data["notes"]) == 9
    for row in data["rows"]:
        assert set(row) >= {"id", "names", "organizers", "rank", "bonus_text", "percents", "printed_page", "pdf_page"}
        assert row["pdf_page"] == row["printed_page"] + 8
        for value in row["percents"]:  # 每個數字都要出現在原文字串裡
            assert re.search(rf"(?<!\d){value}[%％]", row["bonus_text"]), row["id"]
    assert len({row["id"] for row in data["rows"]}) == 22
    assert data["how_it_works"] and all(item["text"] and item["pdf_page"] for item in data["how_it_works"])


def test_five_numbers_match_the_pdf_text():
    rows = {row["id"]: row for row in technical_bonus.load()["rows"]}
    assert rows["cert-b"]["percents"] == [15, 8, 4]
    assert "分別增加甄審實得總分15%、8%或4%" in rows["cert-b"]["bonus_text"]
    assert rows["cert-a"]["bonus_text"] == "增加甄審實得總分25％"
    assert rows["national-youth-1"]["rank"] == "第1名(金牌)" and rows["national-youth-1"]["percents"] == [40]
    assert "全國技能競賽(青年組)" in rows["national-youth-1"]["names"]
    assert rows["national-junior-top3"]["percents"] == [15]
    assert rows["intl-top3"]["percents"] == [60]
    notes = technical_bonus.load()["notes"]
    assert notes[1] == "同時持有2種以上符合加分優待之技藝技能競賽(展)或技術士證者，限選擇一項優待加分。"
    assert "第27至37頁" in notes[7] and "116年4月12日(星期一)" in notes[8]


def test_screenshots_exist_and_are_not_too_wide():
    from PIL import Image
    for name in ("p1", "p2"):
        path = ROOT / "app" / "static" / "img" / "prospectus" / f"technical_bonus_116_{name}.webp"
        with Image.open(path) as image:
            assert image.format == "WEBP" and image.width <= 1400


# ---------- 頁面 ----------

def test_page_needs_login(app):
    response = app.test_client().get("/student/technical-bonus")
    assert response.status_code in (302, 401)


@pytest.mark.parametrize("username", ["bonus-s", "bonus-t", "bonus-chief"])
def test_three_roles_can_open_the_page(app, username):
    html = client_for(app, username).get("/student/technical-bonus").get_data(as_text=True)
    assert "增加甄審實得總分25％" in html and "限選擇一項優待加分" in html
    assert "<details class=\"tbonus__notes\"" in html and html.count("<li>") >= 9
    assert "116enter_general.pdf#page=19" in html and "116 學年度技優保送及甄審簡章 第 11～12 頁" in html
    assert "technical_bonus_116_p1.webp" in html and "technical_bonus_116_p2.webp" in html
    # 「對照我的資料」只給學生本人
    assert ("data-bonus-mine" in html) == (username == "bonus-s")


def test_my_data_marks_possible_rows_without_computing_a_bonus(app):
    html = client_for(app, "bonus-s").get("/student/technical-bonus").get_data(as_text=True)
    mine = html.split("data-bonus-mine", 1)[1].split("</section>", 1)[0]
    assert "網頁設計乙級" in mine and "可能適用：乙級技術士證(依相關程度)" in mine
    assert "全國技能競賽 網頁技術職類 第三名" in mine and "可能適用：全國技能競賽(青年組)" in mine
    assert "加分表只列甲級、乙級技術士證，沒有丙級。" in mine
    assert "校園黑客松" in mine and "加分表裡沒有對應的列" in mine
    assert "未確認甲級" not in mine  # 還沒確認的不算
    assert "簡章第 27～37 頁對照表" in mine and "以學校審查為準" in mine
    assert 'data-bonus-row="cert-b" class="is-mine"' in html
    assert 'data-bonus-row="cert-a" class="is-mine"' not in html


def test_student_without_records_gets_a_hint(app):
    html = client_for(app, "bonus-empty").get("/student/technical-bonus").get_data(as_text=True)
    assert "你還沒有已確認的證照或競賽紀錄" in html


def test_mobile_layout_switches_table_to_cards_without_side_scroll():
    css = (ROOT / "app" / "static" / "css" / "technical-bonus.css").read_text(encoding="utf-8")
    mobile = css.split("@media (max-width: 720px)", 1)[1]
    assert ".tbonus__table { display: none; }" in mobile and ".tbonus__cards { display: grid;" in mobile
    assert "overflow-x" not in css and "min-width: 0" in mobile


def test_student_menu_has_the_entry(app):
    # 12-02 使用者：側欄只放「二技簡章怎麼看」一個入口，優待加分從導覽頁進；加分頁也連回導覽頁
    html = client_for(app, "bonus-s").get("/student/technical-bonus").get_data(as_text=True)
    assert html.count('href="/student/twotech-guide"') >= 2


# ---------- 小助手 ----------

def test_assistant_answers_bonus_question_with_source_and_link(app):
    def fake_chat(*args, **kwargs):  # 不該走到 AI
        raise AssertionError("加分問題要由系統直接回答")

    with app.app_context():
        student = User.query.filter_by(username="bonus-s").one()
        result = assistant_service.ask(student, "乙級證照可以加幾分？", chat=fake_chat)
    assert "15%、8%或4%" in result["answer"]
    assert "第 12 頁" in result["answer"] and "/student/technical-bonus" in result["answer"]
    assert "以學校審查為準" in result["answer"] and "只能選一項加分" in result["answer"]
    assert any(s["url"].endswith("116enter_general.pdf#page=20") for s in result["sources"])  # 乙級在 PDF 第 20 頁
    assert {"label": "看證照競賽加分表", "url": "/student/technical-bonus"} in result["links"]


def test_assistant_explain_shows_direct_bonus_step(app):
    with app.app_context():
        student = User.query.filter_by(username="bonus-s").one()
        result = assistant_service.explain(student, "乙級加幾分")
    assert result["path"] == "direct" and "優待加分表" in result["steps"][1]["summary"]


def test_non_bonus_questions_are_not_captured():
    assert not technical_bonus.is_bonus_question("畢業門檻要幾張證照")
    assert not technical_bonus.is_bonus_question("實習履歷怎麼填")
    assert technical_bonus.is_bonus_question("全國技能競賽第一名優待多少")


def test_knowledge_search_finds_the_bonus_document():
    results = search("乙級技術士證 優待加分")
    assert results and results[0]["title"] == "116 二技技優甄審 證照競賽優待加分標準表"
    assert results[0]["url"].endswith("116enter_general.pdf#page=19")
