"""各校備審白話建議（2026-11-20 使用者：中科大有規定的格式或建議，查到就放在目標校系，用淺顯的句子寫）。

建議只收簡章寫明的內容，每條附頁碼；目標校系清單和備審資料頁都看得到。
"""
from app.content.portfolio_tips import PORTFOLIO_TIPS, tips_for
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


def test_nutc_tips_show_on_targets_and_gap_page(app):
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="208001", data_origin="manual").one()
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
    assert "同分時先比" in gap and "（第64頁）" in gap
