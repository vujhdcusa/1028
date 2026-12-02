"""技優甄審 116 學年度更新（使用者 12-02 決定）：還是 115 版的 11 個校系。

- 116 版有同一個系組（含改名）：116 版資料正確、115 版保留但學生看不到（舊目標仍在「舊學年度」）。
- 116 版找不到：保留 115 版，卡片與還缺什麼頁顯示提醒。
- 學生既有目標、收藏都不被改動。
資料都是僅為測試資料（學生帳號）；校系資料來自 116 技優簡章附錄十二。
"""
import csv
from collections import defaultdict
from pathlib import Path

import pytest

from app.extensions import db
from app.models import AdmissionProgram, StudentTarget, User
from app.services.admission_service import import_seed_programs, parse_highlights, published_programs, refresh_seed_details
from tests.test_autobiography import app as base_app, login  # noqa: F401

CONTENT = Path(__file__).resolve().parents[1] / "app" / "content"
SEEDS = [CONTENT / "admission_demo_national_116.csv", CONTENT / "admission_demo_private_116.csv"]
URL_116 = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"
NOT_FOUND = "116 學年度技優甄審簡章找不到這個校系，可能停招或改名，請以學校公告為準"

# 第 1 類：115 代碼 → 116 代碼、116 系組名稱、配分（照 116 簡章附錄十二原文）、116 簡章印刷頁碼
SAME_PROGRAM = {
    "210002": ("210002", "護理系護理助產及婦女健康組", [30, 40, 30], "第57頁"),
    "210003": ("210003", "護理系護理組", [30, 40, 30], "第57頁"),
    "206003": ("206003", "智慧健康與高齡福祉事業管理系", [30, 20, 20, 30], "第80頁"),
    "299024": ("299022", "新媒體與遊戲設計應用系（淡水校區）", [30, 15, 25, 30], "第89頁"),
}
# 第 2 類（含第 3 類中華科大化妝品生技組）：116 版找不到同一系組
MISSING = ["203001", "207014", "207015", "207018", "299004", "299015", "299020"]


def seed_rows():
    rows = []
    for path in SEEDS:
        rows += list(csv.DictReader(open(path, encoding="utf-8-sig")))
    return rows


@pytest.fixture
def app(base_app):  # noqa: F811
    with base_app.app_context():
        for path in SEEDS:
            import_seed_programs(path)
    return base_app


def _program(code, year):
    return AdmissionProgram.query.filter_by(program_code=code, admission_year=year).one()


def test_seed_116_versions_match_prospectus():
    programs = defaultdict(list)
    for row in seed_rows():
        programs[row["志願代碼"], row["學年度"]].append(row)
    for old_code, (code, name, weights, page) in SAME_PROGRAM.items():
        rows = programs[code, "116"]
        assert {r["科系"] for r in rows} == {name}
        assert [int(r["加權百分比"]) for r in rows] == weights
        assert {r["來源網址"] for r in rows} == {URL_116}
        assert all(f"附錄十二{page}" in r["資料來源"] for r in rows)
        # 115 版那一筆沒有刪，並寫明 116 改列哪個代碼
        old = programs[old_code, "115"]
        assert old and old[0]["重點提醒"].startswith(f"【改為 {code}】")
    for code in MISSING:
        old = programs[code, "115"]
        assert old and old[0]["重點提醒"].startswith("【提醒】" + NOT_FOUND)
    assert "299018" in programs[("299020", "115")][0]["重點提醒"]  # 第 3 類寫出 116 的新組名與代碼


def test_parse_highlights_marks_notice_and_successor():
    items = parse_highlights("【改為 299022】116 改列新代碼｜【提醒】找不到｜一般重點（第5頁）")
    assert items[0] == {"text": "116 改列新代碼", "page": "", "kind": "notice", "replaced_by": "299022"}
    assert items[1] == {"text": "找不到", "page": "", "kind": "notice"}
    assert items[2] == {"text": "一般重點", "page": "第5頁"}


def test_students_see_116_version_and_old_115_is_hidden_but_kept(app):
    with app.app_context():
        shown = {(p.program_code, p.admission_year) for p in published_programs()}
        for old_code, (code, _name, _weights, _page) in SAME_PROGRAM.items():
            assert (code, 116) in shown
            assert (old_code, 115) not in shown
            assert _program(old_code, 115).status == "published"  # 資料完整保留，沒有改狀態或刪除
        # 116 找不到、代碼也沒有被別的系拿去用的 115 校系，照常可以選
        # （207014、207015、299004、299015、299020 的代碼在 116 已經是別的系，依原本「同代碼只列最新學年度」不列）
        for code in ("203001", "207018"):
            assert (code, 115) in shown


def test_not_found_programs_show_notice_on_card_and_gap_page(app):
    client = login(app)
    with app.app_context():
        program_id = _program("203001", 115).id
    page = client.get(f"/student/targets?track=twotech&program_id={program_id}").get_data(as_text=True)
    assert "data-program-notice" in page and NOT_FOUND in page
    client.post("/student/targets", data={"program_id": program_id})
    gap = client.get(f"/student/targets/{program_id}").get_data(as_text=True)
    assert NOT_FOUND in gap


def test_existing_targets_and_favorites_are_not_changed(app):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        old_target = _program("299024", 115)
        old_favorite = _program("299020", 115)  # 116 的 299020 是另一所學校的系
        db.session.add(StudentTarget(student_id=stu.id, rule_version_id=old_target.id, preference_rank=1))
        db.session.add(StudentTarget(student_id=stu.id, rule_version_id=old_favorite.id, is_favorite=True))
        db.session.commit()
        ids = (old_target.id, old_favorite.id)
        stu_id = stu.id
    client = login(app)
    page = client.get("/student/targets?track=twotech").get_data(as_text=True)
    assert "舊學年度的目標校系" in page
    assert "電競數位遊戲與動畫設計系" in page and "299022" in page  # 舊目標看得到，並寫出 116 新代碼
    assert "生物科技系化妝品生技組" in page and NOT_FOUND in page  # 舊收藏也看得到提醒
    assert client.get(f"/student/targets/{ids[0]}").status_code == 200
    with app.app_context():
        rows = {t.rule_version_id: t for t in StudentTarget.query.filter_by(student_id=stu_id)}
        assert set(ids) <= set(rows)
        assert rows[ids[1]].is_favorite  # 沒有被自動換到 116 的系組
        assert not StudentTarget.query.filter_by(rule_version_id=_program("299018", 116).id).count()


def test_refresh_adds_notice_to_existing_database(app):
    with app.app_context():
        program = _program("203001", 115)
        program.highlights = [{"text": "書面資料要依序排放並標示清楚。", "page": "第53頁"}]  # 模擬更新前的資料庫
        db.session.commit()
        refresh_seed_details(SEEDS[0])
        assert program.highlights[0]["kind"] == "notice" and program.highlights[0]["text"] == NOT_FOUND
        assert program.highlights[1]["text"] == "書面資料要依序排放並標示清楚。"
        refresh_seed_details(SEEDS[0])  # 再跑一次不會重複加
        assert sum(h.get("kind") == "notice" for h in program.highlights) == 1
