"""各校備審白話建議（2026-11-20 使用者：中科大有規定的格式或建議，查到就放在目標校系，用淺顯的句子寫）。

建議只收簡章寫明的內容，每條附頁碼；目標校系清單和備審資料頁都看得到。
"""
import csv
import json
import re
from pathlib import Path

import pytest

from app.content.portfolio_tips import PORTFOLIO_TIPS, _skill_tips, brochure_year, key_of, tips_for
from app.extensions import db
from app.models import AdmissionProgram, StudentTarget, User
from tests.test_admission_agent import app, login  # noqa: F401  (app 是 fixture)


def test_every_tip_has_source_page_and_url():
    for code, tips in PORTFOLIO_TIPS.items():
        assert tips["source_url"].startswith("https://"), code
        assert tips["summary"] and tips["tips"], code
        for tip in tips["tips"]:
            assert tip["text"].strip(), code
            assert tip["page"].startswith("第") and tip["page"].endswith("頁"), (code, tip)


def test_skill_brochure_tips_match_by_school_department_and_category():
    """聯招會技優甄審簡章整理的建議：校名、校區寫法不同也對得到；招生類別不同就不套用。"""
    ntub = AdmissionProgram(program_code="208003", school_name="國立臺北商業大學",
                            department_name="資訊管理系（臺北）", admission_category="管理類四")
    tips = tips_for(ntub)
    assert tips and tips["channel"] == "技優甄審"
    assert any("表A" in tip["text"] for tip in tips["tips"])
    chang_gung = AdmissionProgram(program_code="210009", school_name="長庚科技大學",
                                  department_name="護理系（林口）", admission_category="護理類一")
    assert tips_for(chang_gung)
    day = AdmissionProgram(program_code="DAY-X", school_name="國立臺北商業大學",
                           department_name="資訊管理系（臺北）", admission_category="日間部申請入學")
    assert tips_for(day) is None  # 日間部規定不同，不能套技優甄審的


def test_tips_for_unknown_program_is_none():
    assert tips_for(None) is None
    assert tips_for(AdmissionProgram(program_code="999999")) is None


@pytest.mark.parametrize("year, order, link", [(116, "同分時先比", "116enter_general.pdf#page=72"), (115, "同分時先比", "397031185.pdf")])
def test_nutc_tips_show_on_targets_and_gap_page(app, year, order, link):
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="208001", data_origin="manual").one()
        program.admission_year = year
        student = User.query.filter_by(username="stu").one()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
        db.session.commit()
        program_id = program.id
    client = login(app, "stu")
    targets = client.get("/student/targets").get_data(as_text=True)
    # 12-02 走查第 20 項：標題加上簡章學年度（例如「115 學年度簡章這樣說」）
    assert "data-portfolio-tips" in targets and "這所學校的備審，" in targets and "簡章這樣說" in targets
    gap = client.get(f"/student/targets/{program_id}").get_data(as_text=True)
    assert "data-portfolio-tips" in gap
    assert order in gap and "（第64頁）" in gap
    assert f"{year} 學年度簡章這樣說" in gap and "data-tips-year-note" not in gap  # 校系用自己那一年的簡章
    view = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    basis = view.split("校方依據", 1)[1][:400]
    assert link in basis and f"{year} 學年度" in basis and f"{231 - year} 學年度" not in basis


def _program(year, code="208003", dept="資訊管理系（臺北校區）", category="管理類（四）"):
    return AdmissionProgram(program_code=code, admission_year=year, school_name="國立臺北商業大學",
                            department_name=dept, admission_category=category)


def test_tips_use_the_brochure_of_the_same_year():
    """12-17 走查：116 的校系顯示 115 簡章。現在各用各的；新學年還沒整理時才用最近的舊簡章。"""
    new, old = tips_for(_program(116)), tips_for(_program(115))
    assert brochure_year(new) == 116 and (new["page"], new["pdf_page"]) == ("第69頁", 77)
    assert brochure_year(old) == 115 and (old["page"], old["pdf_page"]) == ("第70頁", 78)
    assert brochure_year(tips_for(_program(117))) == 116
    assert brochure_year(tips_for(_program(114))) == 115


def test_every_116_program_has_116_tips_with_order_and_weights():
    root = Path(__file__).resolve().parents[1] / "app/content"
    rules = json.loads((root / "admission_prospectus_116_rules.json").read_text(encoding="utf-8"))["programs"]
    seen = set()
    for path in root.glob("admission_demo_*_116.csv"):
        for row in csv.DictReader(path.open(encoding="utf-8-sig")):
            if row["學年度"] != "116" or row["志願代碼"] in seen:
                continue
            code = row["志願代碼"]
            seen.add(code)
            tips = _skill_tips()[116][key_of(row["學校"], row["科系"], row["招生類別"])]
            assert tips["page"] == f"第{rules[code]['page']}頁" and tips["pdf_page"] == rules[code]["pdf_page"], code
            texts = [tip["text"] for tip in tips["tips"]]
            assert texts[0].startswith("要交：") and texts[1].startswith("配分："), code
            assert not re.search(r"僅書面|評分如下|：：|不再歸還|附錄十二", "".join(texts)), code
    assert len(seen) == 77


def test_tips_carry_the_year_even_when_the_school_name_comes_first():
    day = tips_for(AdmissionProgram(program_code="DAY-NUTC-IM", admission_year=115, admission_category="日間部申請入學"))
    assert day["source"].startswith("國立臺中科技大學 114") and day["year"] == 114


def test_order_note_is_kept_when_the_same_sentence_says_not_returned():
    tips = _skill_tips()[116][key_of("國立虎尾科技大學", "電機工程系", "電機類")]["tips"]
    assert any("依序排放" in tip["text"] for tip in tips)
