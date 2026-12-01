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
