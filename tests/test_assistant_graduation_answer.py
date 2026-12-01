"""12-01 系統評價：學生問「我畢業還差什麼」，本機 AI 答成「還差三張證照」，但這位學生缺的是學分。
這類問題改用畢業門檻頁同一套計算直接回答，不經過 AI。"""
from app import create_app
from app.extensions import db
from app.models import CredentialRecord, StudentProfile, User
from app.services import assistant_service
from app.services.assistant_agent_service import graduation_gap_answer


def make_student(app):
    with app.app_context():
        db.create_all()
        user = User(username="s1", display_name="合成學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="111000001", class_name="合成班", admission_year=111))
        for name in ("電腦軟體應用丙級", "電腦硬體裝修丙級", "網頁設計丙級"):
            db.session.add(CredentialRecord(student_id=user.id, credential_name=name, level="丙級", issuing_organization="勞動部",
                                            confirmation_status="confirmed"))
        db.session.commit()
        return user.id


def test_student_graduation_gap_is_answered_from_own_data_without_ai():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    user_id = make_student(app)
    with app.app_context():
        user = db.session.get(User, user_id)

        def no_ai(*args, **kwargs):
            raise AssertionError("這類問題不應該呼叫 AI")

        result = assistant_service.ask(user, "我畢業還差什麼？", chat=no_ai)
        answer = result["answer"]
        assert "111 學年度入學" in answer
        assert "必修：0／181 學分，還差 181 學分" in answer
        assert "還差三張" not in answer and "還差 3 張" not in answer
        assert "以教務處為準" in answer
        # 不是問自己缺口的問題，照舊交給原本的流程
        assert graduation_gap_answer(user, "畢業門檻的規定在哪裡看？") is None
        assert graduation_gap_answer(user, "自傳要怎麼寫？") is None


def test_other_ways_students_ask_are_answered_from_own_data():
    """12-01 公開站實測：「畢業門檻我達到了嗎」AI 答成已達到、「我還缺幾張證照」答成還缺 2 張、「我的學分夠不夠」答沒有資料。"""
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    user_id = make_student(app)
    with app.app_context():
        user = db.session.get(User, user_id)

        def no_ai(*args, **kwargs):
            raise AssertionError("這類問題不應該呼叫 AI")

        for question in ("畢業門檻我達到了嗎", "我還缺幾張證照", "我的學分夠不夠", "我可以畢業嗎", "我還差幾學分才能畢業",
                         "畢業門檻我有過了嗎？", "證照夠了嗎"):
            result = assistant_service.ask(user, question, chat=no_ai)
            assert result["steps"] == ["查你的畢業門檻"], question
            assert "證照：已採計 3 張，達到 3 張的門檻" in result["answer"], question
            assert "還差 181 學分" in result["answer"], question
        # 問規定、問辦法：照舊交給原本的流程
        for question in ("畢業門檻的規定在哪裡看？", "證照要怎麼報名？", "學分抵免要填什麼表？", "重補修學分怎麼算？",
                         "畢業門檻怎麼算？", "自傳要怎麼寫？", "畢業門檻要幾張證照？", "畢業門檻？", "畢業需要幾學分？",
                         "我下一張證照先準備哪一張比較好？"):
            assert graduation_gap_answer(user, question) is None, question


def test_answer_still_works_when_admin_turns_off_assistant_ai():
    """直接回答不用 AI；管理員關掉小助手的 AI 時，原本會掉到查規定文件。"""
    from app.services import ai_catalog
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    user_id = make_student(app)
    with app.app_context():
        user = db.session.get(User, user_id)
        original = ai_catalog.enabled
        ai_catalog.enabled = lambda key: False if key == "assistant_chat" else original(key)
        try:
            result = assistant_service.ask(user, "我畢業還差什麼？")
        finally:
            ai_catalog.enabled = original
        assert result["steps"] == ["查你的畢業門檻"] and "還差 181 學分" in result["answer"]


def test_overview_tool_gives_ai_the_real_graduation_status():
    """沒被直接回答攔到的問法交給 AI 時，「查你的資料」要有畢業門檻現況，AI 才不會拿規定條文當現況。"""
    from app.services.assistant_tools import get_my_overview
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    user_id = make_student(app)
    with app.app_context():
        user = db.session.get(User, user_id)
        status = get_my_overview(user)["graduation_status"]
        assert "證照：已採計 3 張，達到 3 張的門檻。" in status
        assert any(line.startswith("必修：0／181 學分，還差 181 學分") for line in status)
