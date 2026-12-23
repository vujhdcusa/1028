"""各校報名限制（2026-12-20）：最多報幾個系、要不要統測成績。帳號與假簡章僅為測試資料。"""
import json
from pathlib import Path

import pytest

from app.extensions import db
from app.models import AdmissionProgram, StudentTarget, User
from app.services import application_limits as limits
from app.services import prospectus_pages
from tests.test_autobiography import app, login  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads(limits.LIMITS_FILE.read_text(encoding="utf-8"))


def program(school, department, category="日間部申請入學", year=115, url=None):
    return AdmissionProgram(program_code=f"T-{school}-{department}-{category}"[:50], admission_year=year, school_name=school,
                            department_name=department, admission_category=category, source_url=url, status="published")


def kinds(item):
    return [row["kind"] for row in limits.for_program(item)]


def test_every_rule_has_original_text_page_and_picture():
    rows = DATA["limits"] + DATA["exams"] + DATA["notes"] + [row for year in DATA["skill"].values() for row in (year, year["one_only"])]
    assert len(rows) > 50
    for row in rows:
        assert row["quote"] and row["page"] > 0
        assert (ROOT / "app" / "static" / row["image"]).read_bytes()[8:12] == b"WEBP"
    assert all(row["urls"] and row["unit"] in {"系", "志願", "學程"} and 1 <= row["max"] <= 4 for row in DATA["limits"])


def test_exam_requirement_follows_department():
    ntub = "國立臺北商業大學"
    assert kinds(program(ntub, "資訊管理系（臺北）")) == ["exam", "limit"]
    assert kinds(program(ntub, "商業設計管理系(桃園校區)")) == ["limit"]      # 簡章寫明除外
    assert kinds(program("國立高雄科技大學", "模具工程系")) == ["exam"]
    assert kinds(program("國立高雄科技大學", "輪機工程系")) == []
    assert kinds(program("輔英科技大學", "護理系護理組（A組）")) == ["exam"]      # 全形、半形括號都認得
    assert kinds(program("輔英科技大學", "護理系護理組(B組)")) == []
    assert kinds(program(ntub, "資訊管理系", year=116)) == []                    # 沒看過的學年度不能拿舊的來用


def test_note_without_maximum_is_shown_but_never_counted():
    """北商進修部：2 系以上要分開報名繳費，簡章沒寫上限（2026-12-21）。只顯示，不算超過。"""
    ntub = "國立臺北商業大學"
    night = [program(ntub, name, "進修部單獨招生") for name in ("資訊管理系", "企業管理系", "財務金融系", "會計資訊系", "國際商務系")]
    rows = limits.for_program(night[0])
    assert [row["kind"] for row in rows] == ["limit"] and rows[0]["checked"] and rows[0]["page"] == 3
    assert "沒有寫最多幾系" in rows[0]["text"] and "分別繳費" in rows[0]["quote"]
    assert limits.over_limit(night) == []
    day = [program(ntub, name) for name in ("資訊管理系", "財務金融系")]
    assert limits.over_limit(day + night) == []                       # 日間部 2 系＋進修部 5 系，簡章都允許
    assert "最多報 2 個系" in limits.over_limit(day + [program(ntub, "企業管理系")])[0]["text"]
    assert limits.for_program(program(ntub, "資訊管理系", "進修部單獨招生", year=116)) == []   # 沒看過的學年度不能拿舊的來用


def test_transfer_rule_only_applies_to_the_same_brochure():
    rule = next(row for row in DATA["limits"] if row["school"] == "國立臺中科技大學" and "transfer" in row["channels"])
    assert kinds(program("國立臺中科技大學", "資訊管理系", "插大（轉學考）", url=rule["urls"][0])) == ["limit"]
    assert kinds(program("國立臺中科技大學", "資訊管理系", "插大（轉學考）", url="https://www.example.edu.tw/summer.pdf")) == []


def test_skill_list_changes_between_years():
    """115 只有元培、長庚限報 1 個校系；116 多了龍華、中臺。"""
    assert len(limits.for_program(program("龍華科技大學", "資訊管理系", "管理類四", 115))) == 1
    assert len(limits.for_program(program("龍華科技大學", "資訊管理系", "管理類四", 116))) == 2
    chosen = [program("龍華科技大學", name, "管理類四", 116) for name in ("資訊管理系", "企業管理系")]
    assert [row["max"] for row in limits.over_limit(chosen)] == [1]


def test_over_limit_counts_one_school_and_joins_day_and_night():
    ntub = [program("國立臺北商業大學", name) for name in ("資訊管理系", "財務金融系", "企業管理系")]
    assert limits.over_limit(ntub[:2] + [program("致理科技大學", "資訊管理系")]) == []
    assert "最多報 2 個系，你的志願序放了 3 個" in limits.over_limit(ntub)[0]["text"]
    nkuht = [program("國立高雄餐旅大學", "餐飲管理系"), program("國立高雄餐旅大學", "旅運管理系", "進修部單獨招生"),
             program("國立高雄餐旅大學", "餐飲管理系", "進修部單獨招生")]
    assert limits.over_limit(nkuht)[0]["count"] == 3


def test_scan_finds_rules_and_ignores_fees_and_check_in():
    pages = ["封面", "考生如均獲錄取，僅能擇一系辦理報到。報名費減免以報考一系為限。未參加 115 學年度二技統一入學測驗者亦可報名。",
             "每位考生最多可\n報名本校３個系。考生須先參加「117學年度二技統一入學測驗」取得成績。"]
    found = {row["kind"]: row for row in limits.scan(pages)}
    assert found["limit"]["page"] == 3 and "3個系" in found["limit"]["quote"]
    assert found["exam"]["page"] == 3
    assert limits.scan(["招生簡章", "報考二系以上者，如均獲錄取，僅能擇一系辦理報到。"]) == []


def test_student_is_reminded_but_not_blocked(app):
    client = login(app)
    with app.app_context():
        rows = [program("國立臺北商業大學", name) for name in ("資訊管理系", "財務金融系", "企業管理系")]
        db.session.add_all(rows)
        db.session.commit()
        ids = [row.id for row in rows]
    for pid in ids[:2]:
        client.post("/student/targets", data={"program_id": pid})
    assert "data-school-limit" not in client.get("/student/preferences").get_data(as_text=True)
    page = client.post("/student/targets", data={"program_id": ids[2]}, follow_redirects=True).get_data(as_text=True)
    assert "已加入志願序" in page and "簡章規定最多報 2 個系" in page
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        assert StudentTarget.query.filter_by(student_id=student.id, is_favorite=False).count() == 3
    assert "data-school-limit" in client.get("/student/preferences").get_data(as_text=True)
    for url in (f"/student/targets/{ids[0]}", f"/student/targets?program_id={ids[0]}"):
        page = client.get(url).get_data(as_text=True)
        assert "data-application-limit" in page and "要有當年度的二技統測成績" in page and "看簡章原文" in page


def _brochure():
    import pymupdf
    document = pymupdf.open()
    document.new_page().insert_text((60, 80), "招生簡章封面", fontname="china-t")
    document.new_page().insert_text((60, 120), "四、每位考生最多可報名本校2個系。", fontname="china-t", fontsize=14)
    return document.tobytes()


def test_one_click_finds_the_sentence_and_marks_it_unchecked(app, tmp_path):
    url = "https://www.example.edu.tw/117.pdf"
    with app.app_context():
        app.config["UPKEEP_FOLDER"] = str(tmp_path / "upkeep")
        row = program("測試科技大學", "資訊管理系", year=117, url=url)
        db.session.add(row)
        db.session.commit()
        pid = row.id
        result = prospectus_pages.refresh(117, fetch=lambda _url: (_brochure(), "application/pdf"))
        assert result["limits"] == 1 and "1 條報名限制" in prospectus_pages.summary(result)
        rule = limits.for_program(db.session.get(AdmissionProgram, pid))[0]
        assert rule["checked"] is False and rule["page"] == 2 and "2個系" in rule["quote"]
        assert prospectus_pages.image_path(rule["image"])
        assert limits.over_limit([db.session.get(AdmissionProgram, pid)] * 3) == []      # 沒核對過的不拿來提醒
        prospectus_pages.refresh(117, fetch=lambda _url: pytest.fail("同一本不用再下載"))
