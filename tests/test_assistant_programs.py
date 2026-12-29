"""12-01 使用者實測「北商特色是什麼？」小助手答「資料裡沒有寫到」：系統有北商資管的評分項目與簡章重點，卻沒送。
問到校系時要找出是哪個校系；有標準答案的（配分、重點、還缺什麼）系統直接整理，比較與建議才交給 AI。
資料僅為測試資料（合成學生；校系用內建的招生簡章整理資料）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem, StudentProfile, StudentTarget, User
from app.services import assistant_service
from app.services.admission_service import import_seed_programs, published_programs
from app.services.assistant_service import mentioned_programs, program_answer


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()  # 內建只有北商資管等 4 個校系；北商會資、北護健管用合成資料補上
        for code, school, dept, weights in (
                ("907014", "國立臺北商業大學", "會計資訊系（臺北校區）", (("證照證明", 40), ("學習能力", 30), ("專業成果", 20), ("其他", 10))),
                ("907001", "國立臺北護理健康大學", "健康事業管理系", (("學習能力", 40), ("其他", 60)))):
            program = AdmissionProgram(program_code=code, admission_year=116, school_name=school, department_name=dept,
                                       status="published", source_note="合成的測試資料")
            db.session.add(program)
            db.session.flush()
            for order, (name, weight) in enumerate(weights):
                db.session.add(AdmissionRequirementItem(rule_version_id=program.id, source_item_name=name,
                                                        weight_percent=weight, sort_order=order))
        for username, role in (("adm", "admin"), ("111000001", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        student = User.query.filter_by(username="111000001").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="111000001", class_name="資管科五甲", admission_year=111))
        ntub_im = next(p for p in published_programs() if p.program_code == "208003")
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=ntub_im.id))
        db.session.commit()
    return app


def student(app):
    return User.query.filter_by(username="111000001").one()


def names(programs):
    return [f"{p.school_name} {p.department_name.split('（')[0]}" for p in programs]


def test_find_school_by_short_name_department_and_targets(app):
    with app.app_context():
        user = student(app)
        found, missing = mentioned_programs("北商特色是什麼？", user)
        assert names(found) == ["國立臺北商業大學 資訊管理系"] and not missing  # 有選北商資管當目標，只取目標
        found, _ = mentioned_programs("北商會資的加權是多少？", user)
        assert names(found) == ["國立臺北商業大學 會計資訊系"]  # 提到科系就只取那個科系
        found, _ = mentioned_programs("北商和北護哪個比較適合我？", user)
        assert {p.school_name for p in found} == {"國立臺北商業大學", "國立臺北護理健康大學"}  # 兩間都要有
        found, missing = mentioned_programs("北科資管要看什麼？", user)
        assert not found and missing == ["國立臺北科技大學"]  # 系統裡沒有的學校要講出來
        found, _ = mentioned_programs("我的目標校系還缺什麼？", user)
        assert names(found) == ["國立臺北商業大學 資訊管理系"]  # 沒提學校，問目標就用目標校系
        assert mentioned_programs("臺北的學校有哪些？", user) == ([], [])  # 「臺北」不會被當成北科、北商
        assert mentioned_programs("重修要怎麼選課？", user) == ([], [])


def test_no_target_picks_info_management_not_accounting_information(app):
    """12-02 公開站實測：沒選目標的學生問「北商特色」，多列了「會計資訊系」（名稱也有「資訊」）。只該列資管。"""
    with app.app_context():
        StudentTarget.query.delete()
        db.session.commit()
        found, _ = mentioned_programs("北商特色是什麼？", student(app))
        assert names(found) == ["國立臺北商業大學 資訊管理系"]


def test_program_questions_are_answered_from_data_without_ai(app):
    with app.app_context():
        user = student(app)

        def no_ai(*args, **kwargs):
            raise AssertionError("配分、重點、還缺什麼不應該交給 AI")

        result = assistant_service.ask(user, "北商特色是什麼？", chat=no_ai)
        assert result["steps"][0] == "查校系資料"
        assert "系統沒有學校特色" in result["answer"] and "國立臺北商業大學 資訊管理系" in result["answer"]
        assert "還沒備齊：" in result["answer"] and "已備齊：" in result["answer"]  # 自己的目標校系附準備情形
        assert any("招生簡章" in s["title"] for s in result["sources"])
        weights = assistant_service.ask(user, "北商會資的加權是多少？", chat=no_ai)["answer"]
        assert "評分項目：" in weights and "%" in weights and "還沒備齊" not in weights  # 不是目標校系，不附準備情形
        missing = assistant_service.ask(user, "北科資管要看什麼？", chat=no_ai)
        assert "系統裡沒有國立臺北科技大學的二技校系資料" in missing["answer"]
        assert "招生簡章整理的資料" not in missing["answer"]


def test_comparison_is_answered_by_system_with_own_data(app):
    """12-02 公開站實測：「北商和北護哪個比較適合我？」7b 模型拿到兩校資料仍回「資料裡沒有寫到」。
    學生問比較、適合，系統直接逐項對照自己的資料回答，不交給 AI。"""
    with app.app_context():
        user = student(app)

        def no_ai(*args, **kwargs):
            raise AssertionError("比較校系不應該交給 AI")

        result = assistant_service.ask(user, "北商和北護哪個比較適合我？", chat=no_ai)
        answer = result["answer"]
        assert result["steps"] == ["查校系資料", "缺件比對"]
        assert "國立臺北商業大學 資訊管理系" in answer and "國立臺北護理健康大學 健康事業管理系" in answer
        assert "準備度" in answer and "興趣" in answer and "導師" in answer
        assert "要自己準備" in answer  # 北護的項目系統看不到，要說清楚
        assert "比較高" in answer or "準備度一樣" in answer or "算不出來" in answer
        # 只問一間「適合我嗎」也直接回答，但不說哪間比較高
        single = assistant_service.ask(user, "北護健管適合我嗎？", chat=no_ai)["answer"]
        assert "國立臺北護理健康大學 健康事業管理系" in single and "比較高" not in single


def test_gap_question_lists_missing_items_even_without_target(app):
    """12-02 公開站實測：沒選目標的學生問「我還缺什麼才能上北商？」只拿到簡章，沒說缺什麼。"""
    with app.app_context():
        StudentTarget.query.delete()
        db.session.commit()

        def no_ai(*args, **kwargs):
            raise AssertionError("問還缺什麼不應該交給 AI")

        result = assistant_service.ask(student(app), "我還缺什麼才能上北商？", chat=no_ai)
        answer = result["answer"]
        assert result["steps"] == ["查校系資料", "缺件比對"]
        assert "國立臺北商業大學 資訊管理系" in answer and "準備度" in answer
        assert "還沒有資料（缺：證照）" in answer  # 合成學生沒有證照
        assert "簡章重點" in answer and "加到「目標校系」" in answer
        assert "你的目標校系" not in answer


def test_partial_items_say_what_is_still_short(app):
    """12-02 公開站實測：「學習能力 30%：部分備齊」沒說還差什麼。每一類差在哪要寫出來。"""
    from app.services.gap_service import _level_hint
    from app.services.assistant_service import _gap_item_line
    evidence = {"totals": {"activity": 1}, "scores": [78, 80], "course_count": 6, "expected_courses": 32,
                "credential_names": ["網頁設計乙級"]}
    assert _level_hint("activity", 0.5, "學習能力", evidence) == "活動只有 1 筆，2 筆以上才算滿"
    grade = _level_hint("grades", 0.3, "學習能力", evidence)
    assert "已確認 6 門課" in grade and "32 門" in grade and "平均 79 分，85 分以上才算滿" in grade
    assert _level_hint("autobiography", 0.5, "自傳", evidence) == "自傳只有第 1 版，改到第 2 版才算滿"
    assert _level_hint("activity", 1.0, "學習能力", evidence) == "" and _level_hint("activity", 0, "學習能力", evidence) == ""
    line = _gap_item_line({"name": "學習能力", "weight": 30, "status": "partial", "have": ["activity"], "missing": [],
                           "documents": [], "counts": {"activity": 1}, "hints": ["活動只有 1 筆，2 筆以上才算滿"]})
    assert line == "- 學習能力 30%：部分備齊（你有：活動 1 筆；還差：活動只有 1 筆，2 筆以上才算滿）"


def test_comparison_still_sends_both_schools_when_it_goes_to_ai(app):
    """導師問比較時仍交給 AI，兩間學校的校系資料都要送進去。"""
    with app.app_context():
        parts = assistant_service.gateway_parts("北商和北護哪個比較適合？", (), user=student(app),
                                                registry=assistant_service.tools_for(student(app)))
        text = assistant_service.build_gateway_prompt("北商和北護哪個比較適合？", parts)
        assert "校系資料（系統裡的招生簡章整理）" in text
        assert "國立臺北商業大學 資訊管理系" in text and "國立臺北護理健康大學" in text


def test_process_shows_program_step(app):
    client = app.test_client()
    client.post("/login", data={"username": "111000001", "password": "pw"})
    steps = client.post("/assistant/process", data={"message": "北商會資的加權是多少？"}).get_json()["steps"]
    titles = [s["title"] for s in steps]
    assert titles == ["收到問題", "判斷問題種類", "查校系資料"]
    assert "系統直接整理校系資料" in steps[1]["summary"] and "會計資訊系" in steps[2]["detail"]


def test_switch_off_program_tool_stops_program_answers(app):
    """管理員關掉「查校系加權」：不直接回答，也不送校系資料。"""
    from app.services import assistant_settings
    with app.app_context():
        from app.services.assistant_tools import STUDENT_TOOLS, TEACHER_TOOLS
        admin = User.query.filter_by(username="adm").one()
        assistant_settings.save(admin, {"student": ["list_admission_programs"], "teacher": []})
        db.session.commit()
        assert program_answer(student(app), "北商會資的加權是多少？") is None
        parts = assistant_service.gateway_parts("北商會資的加權是多少？", (), user=student(app),
                                                registry=assistant_service.tools_for(student(app)))
        assert not parts["programs"] and "關掉" in parts["program_note"]
