"""優待加分照簡章固定規則計算（2026-12-02）。全部是假資料，僅為測試資料；不呼叫真的 AI。

數字對照 116 學年度二技技優保送及甄審入學招生簡章：加分表印的第 11～12 頁（PDF 第 19～20 頁）、
附錄二對照表印的第 27～37 頁（PDF 第 35～45 頁）。
"""
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import inspect

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AdmissionSkillRelevance, CredentialRecord, Portfolio, StudentProfile,
                        StudentTarget, User)
from app.services import assistant_service, technical_bonus_calc

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "app" / "content" / "technical_bonus_relevance_116.json"
PDF = Path(r"D:\democase\ai\instance\prospectus_pdfs\116enter_general.pdf")

# 抽 10 格（人工看過 PDF 原文）：(類別, 資格, 代碼, 名稱, 相關程度, 印的頁碼)
TEN_CELLS = [
    ("管理類四", "certificate", "11800", "電腦軟體應用", "高度相關", 34),
    ("管理類四", "certificate", "12000", "電腦硬體裝修", "中度相關", 34),
    ("管理類四", "certificate", "19100", "印前製程", "低度相關", 34),
    ("管理類四", "exam_senior", "03", "資訊技師", "未分相關度", 34),
    ("管理類一", "certificate", "10100", "勞工安全管理(甲級)", "限甲級", 31),
    ("管理類一", "certificate", "19000", "地錨", "中度相關", 32),
    ("管理類一", "exam_general", "02", "記帳士", "高度相關", 32),
    ("管理類二", "exam_general", "01", "一般保險公證人", "中度相關", 33),
    ("電機類", "certificate", "00100", "冷凍空調裝修", "高度相關", 27),
    ("電子類", "exam_general", "01", "消防設備士", "中度相關", 28),
]


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        technical_bonus_calc.import_seed()
        student = User(username="calc-s", display_name="測試學生", role="student")
        other = User(username="calc-o", display_name="測試學生二", role="student")
        for user in (student, other):
            user.set_password("fake-test-password")
        db.session.add_all([student, other])
        db.session.flush()
        for user in (student, other):
            db.session.add(StudentProfile(user_id=user.id, student_no=f"TEST-{user.id}", class_name="測試甲班",
                                          admission_year=111))
        ntub = AdmissionProgram(program_code="208003", admission_year=116, school_name="國立臺北商業大學",
                                department_name="資訊管理系", admission_category="管理類四", status="published")
        day = AdmissionProgram(program_code="DAY-TEST", admission_year=116, school_name="測試科技大學",
                               department_name="資訊管理系", admission_category="日間部申請入學", status="published")
        db.session.add_all([ntub, day])
        db.session.flush()
        db.session.add_all([
            StudentTarget(student_id=student.id, rule_version_id=ntub.id, preference_rank=1, is_favorite=False),
            StudentTarget(student_id=student.id, rule_version_id=day.id, preference_rank=2, is_favorite=False),
            CredentialRecord(student_id=student.id, credential_name="電腦軟體應用乙級", level="乙級",
                             issue_date=date(2025, 8, 21), confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="電腦硬體裝修乙級", level="乙級",
                             confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="資料庫應用乙級", level="乙級",
                             confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="網頁設計丙級", level="丙級",
                             confirmation_status="confirmed"),
            CredentialRecord(student_id=student.id, credential_name="電腦軟體應用甲級", level="甲級",
                             confirmation_status="pending"),  # 還沒確認，不算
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


def program(code):
    return AdmissionProgram.query.filter_by(program_code=code).one()


def student():
    return User.query.filter_by(username="calc-s").one()


def add_credential(user, name, level):
    db.session.add(CredentialRecord(student_id=user.id, credential_name=name, level=level, confirmation_status="confirmed"))
    db.session.commit()


# ---------- 對照表資料 ----------

def test_ten_cells_match_the_seed_and_the_pdf_text():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    rows = data["rows"]
    for key, qualification, code, name, relevance, printed in TEN_CELLS:
        found = [r for r in rows if (r["category_key"], r["qualification"], r["item_code"], r["item_name"])
                 == (key, qualification, code, name)]
        assert found, name
        assert found[0]["relevance"] == relevance and found[0]["printed_page"] == printed
        assert found[0]["pdf_page"] == printed + 8
    if not PDF.is_file():  # PDF 不提交；有下載時再對原文
        return
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open(PDF)
    for key, qualification, code, name, relevance, printed in TEN_CELLS:
        text = re.sub(r"\s", "", unicodedata.normalize("NFC", doc[printed + 8 - 1].get_text()))
        assert f"{code}{name}" in text, name
        assert f"二技技優保送及甄審入學招生簡章{printed}" in text


def test_seed_shape_counts_and_doubts():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    assert len(data["categories"]) == 16 and len(data["rows"]) == 1082
    counts = {}
    for row in data["rows"]:
        counts[row["qualification"]] = counts.get(row["qualification"], 0) + 1
    assert counts["certificate"] == 285 and counts["exam_general"] == 26 and counts["exam_senior"] == 85
    assert {r["relevance"] for r in data["rows"] if r["qualification"] == "certificate"} == {"高度相關", "中度相關", "低度相關", "限甲級"}
    assert all(35 <= r["pdf_page"] <= 45 and r["pdf_page"] == r["printed_page"] + 8 for r in data["rows"])
    assert len(data["doubts"]) == 3  # 附錄二和(七)認可表寫法不同的 3 個名稱，照原文保留


def test_import_is_repeatable(app):
    with app.app_context():
        assert technical_bonus_calc.import_seed() == 1082
        assert technical_bonus_calc.import_seed() == 1082
        assert AdmissionSkillRelevance.query.count() == 1082


# ---------- 計算 ----------

def test_high_relevance_b_level_gives_15_and_only_the_highest_counts(app):
    with app.app_context():
        result = technical_bonus_calc.calculate(student(), program("208003"))
    assert result["applicable"] and result["percent"] == 15 and result["multiple"]
    best = result["best"]
    assert best["title"] == "電腦軟體應用乙級" and best["relevance"] == "高度相關"
    assert best["appendix"]["printed_page"] == 34 and best["appendix"]["url"].endswith("#page=42")
    assert best["bonus"]["printed_page"] == 12 and best["bonus"]["url"].endswith("#page=20")
    assert result["summary"] == "＋15%（電腦軟體應用乙級，管理類四高度相關，附錄二第 34 頁；加分表第 12 頁）"
    by_title = {item["title"]: item for item in result["items"]}
    assert by_title["電腦硬體裝修乙級"]["percent"] == 8 and by_title["電腦硬體裝修乙級"]["relevance"] == "中度相關"
    assert by_title["資料庫應用乙級"]["status"] == "unmatched" and "第 34 頁" in by_title["資料庫應用乙級"]["reason"]
    assert by_title["網頁設計丙級"]["status"] == "not_in_table"
    assert "電腦軟體應用甲級" not in by_title  # 未確認的不算


def test_low_relevance_gives_4(app):
    with app.app_context():
        user = User.query.filter_by(username="calc-o").one()
        add_credential(user, "印前製程 乙級技術士證", "乙級")
        result = technical_bonus_calc.calculate(user, program("208003"))
    assert result["percent"] == 4 and result["best"]["relevance"] == "低度相關"


def test_a_level_gives_25_without_relevance(app):
    with app.app_context():
        user = User.query.filter_by(username="calc-o").one()
        add_credential(user, "電腦硬體裝修甲級", "甲級")
        result = technical_bonus_calc.calculate(user, program("208003"))
    assert result["percent"] == 25 and "不分相關度" in result["best"]["relevance"]


def test_a_level_only_item_gives_zero_for_b_level(app):
    with app.app_context():
        user = User.query.filter_by(username="calc-o").one()
        add_credential(user, "勞工安全管理乙級", "乙級")
        mgmt1 = AdmissionProgram(program_code="206999", admission_year=116, school_name="測試科技大學",
                                 department_name="工業管理系", admission_category="管理類（一）", status="published")
        db.session.add(mgmt1)
        db.session.commit()
        result = technical_bonus_calc.calculate(user, mgmt1)
    assert result["percent"] is None
    assert result["items"][0]["status"] == "zero" and "只採甲級" in result["items"][0]["reason"]


def test_full_width_and_spaces_are_normalized():
    assert technical_bonus_calc.normalize_name("電腦軟體應用　乙級　技術士證") == "電腦軟體應用"
    assert technical_bonus_calc.normalize_name("ＣＮＣ銑床乙級") == "CNC銑床"
    assert "CNC銑床" in technical_bonus_calc.name_variants("銑床-CNC銑床")
    assert technical_bonus_calc.normalize_category("管理類（四）") == "管理類四"


def test_competition_needs_group_rank_and_listed_trade(app):
    with app.app_context():
        user = User.query.filter_by(username="calc-o").one()
        db.session.add_all([
            Portfolio(student_id=user.id, category="competition", school_year=4, semester=1,
                      title="全國技能競賽(青年組) 網頁技術職類 第三名", status="confirmed"),
            Portfolio(student_id=user.id, category="competition", school_year=4, semester=1,
                      title="全國技能競賽 網頁技術職類 第一名", status="confirmed"),  # 沒寫組別
            Portfolio(student_id=user.id, category="competition", school_year=4, semester=1,
                      title="校園黑客松 最佳技術獎", status="confirmed"),
        ])
        db.session.commit()
        result = technical_bonus_calc.calculate(user, program("208003"))
    statuses = [(item["title"], item["status"], item["percent"]) for item in result["items"]]
    assert ("全國技能競賽(青年組) 網頁技術職類 第三名", "ok", 30) in statuses
    assert ("全國技能競賽 網頁技術職類 第一名", "unmatched", None) in statuses
    assert ("校園黑客松 最佳技術獎", "not_in_table", None) in statuses
    assert result["percent"] == 30


def test_other_channels_have_no_bonus(app):
    with app.app_context():
        result = technical_bonus_calc.calculate(student(), program("DAY-TEST"))
    assert not result["applicable"] and result["message"].startswith("這個管道沒有優待加分")


def test_unknown_category_asks_to_check_the_pages(app):
    with app.app_context():
        odd = AdmissionProgram(program_code="299999", admission_year=116, school_name="測試科技大學",
                               department_name="測試系", admission_category="不存在類", status="published")
        db.session.add(odd)
        db.session.commit()
        result = technical_bonus_calc.calculate(student(), odd)
    assert not result["applicable"] and "第 27～37 頁" in result["message"]


def test_falls_back_to_seed_when_table_is_empty(app):
    with app.app_context():
        AdmissionSkillRelevance.query.delete()
        db.session.commit()
        assert technical_bonus_calc.calculate(student(), program("208003"))["percent"] == 15


# ---------- 畫面 ----------

def test_gap_page_shows_bonus_line_with_page_links(app):
    with app.app_context():
        program_id = program("208003").id
    html = client_for(app, "calc-s").get(f"/student/targets/{program_id}").get_data(as_text=True)
    block = html.split("data-bonus-estimate", 1)[1].split("</section>", 1)[0]
    assert "可能的優待加分" in block and "＋15%" in block and "管理類四高度相關" in block
    assert "116enter_general.pdf#page=42" in block and "116enter_general.pdf#page=20" in block
    assert "只算最高的一項" in block and "以學校審查為準" in block


def test_gap_page_of_other_channel_has_no_bonus_block(app):
    with app.app_context():
        program_id = program("DAY-TEST").id
    html = client_for(app, "calc-s").get(f"/student/targets/{program_id}").get_data(as_text=True)
    assert "data-bonus-estimate" not in html


def test_preferences_rows_show_badge_only_when_there_is_a_bonus(app):
    html = client_for(app, "calc-s").get("/student/preferences").get_data(as_text=True)
    assert html.count("data-bonus-badge") == 1 and "優待加分 ＋15%" in html
    assert "以學校審查為準" in html


def test_bonus_page_computes_each_preference(app):
    html = client_for(app, "calc-s").get("/student/technical-bonus").get_data(as_text=True)
    mine = html.split("data-bonus-mine", 1)[1].split("</section>", 1)[0]
    assert mine.count("data-bonus-plan=") == 2
    assert "＋15%" in mine and "這個管道沒有優待加分" in mine and "可能適用" not in mine
    assert "以學校審查為準" in mine
    assert 'data-bonus-row="cert-b" class="is-mine"' in html


# ---------- 小助手 ----------

def test_assistant_answers_my_bonus_for_a_school_without_ai(app):
    def fake_chat(*args, **kwargs):
        raise AssertionError("要由系統直接計算")

    with app.app_context():
        result = assistant_service.ask(student(), "我的乙級對北商加幾分？", chat=fake_chat)
    assert "國立臺北商業大學" in result["answer"] and "＋15%" in result["answer"]
    assert "附錄二第 34 頁" in result["answer"] and "以學校審查為準" in result["answer"]
    assert any(s["url"].endswith("#page=42") for s in result["sources"])
    assert result["steps"] == ["照簡章算優待加分"]


def test_assistant_question_about_a_level_only_counts_that_level(app):
    with app.app_context():
        user = User.query.filter_by(username="calc-o").one()
        add_credential(user, "電腦硬體裝修甲級", "甲級")
        add_credential(user, "印前製程乙級", "乙級")
        db.session.add(StudentTarget(student_id=user.id, rule_version_id=program("208003").id, preference_rank=1))
        db.session.commit()
        result = assistant_service.ask(user, "我的乙級對北商加幾分", chat=lambda *a, **k: 1 / 0)
    assert "＋4%" in result["answer"] and "＋25%" not in result["answer"]


def test_assistant_lists_all_preferences_and_explain_is_direct(app):
    with app.app_context():
        result = assistant_service.ask(student(), "我有哪些優待加分", chat=lambda *a, **k: 1 / 0)
        assert "這個管道沒有優待加分" in result["answer"] and "＋15%" in result["answer"]
        explained = assistant_service.explain(student(), "我有哪些優待加分")
    assert explained["path"] == "direct"


# ---------- 遷移 ----------

def test_migration_upgrades_and_downgrades(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'skill.db'}", "TESTING": True})
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert inspect(db.engine).has_table("admission_skill_relevance")
    assert runner.invoke(args=["db", "downgrade", "k20261202c01"]).exit_code == 0
    with app.app_context():
        assert not inspect(db.engine).has_table("admission_skill_relevance")
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
