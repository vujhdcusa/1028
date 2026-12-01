"""學期回顧草稿：匿名彙總、與上學期比較、規則備援、建議需負責人與期限並按確認才生效。
全部是假資料，僅為測試資料；AI 一律用假物件。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import (AttendanceSummary, AuditLog, ClassAdvisor, StudentProfile, TermReview, TermReviewSuggestion,
                        User)
from app.services import graduation_check_service, term_review_service as service
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())
TODAY = date(2026, 11, 25)
NEXT_TERM = date(2027, 3, 1)

# 學號 -> (姓名, 班級, 畢業判斷)
SPEC = {
    "S901": ("測試甲", "甲班", "met"),
    "S902": ("測試乙", "甲班", "gap"),
    "S903": ("測試丙", "甲班", "gap"),
    "S904": ("測試丁", "甲班", "met"),
    "S905": ("測試戊", "甲班", "waiting"),
    "S906": ("測試己", "乙班", "gap"),
}


@pytest.fixture
def app(monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, title, role in (("chief", "主任", "staff"), ("assist", "科助", "staff"), ("tch", None, "teacher"),
                                  ("tch2", None, "teacher")):
            user = User(username=name, display_name={"chief": "王主任", "assist": "李科助", "tch": "陳導師",
                                                     "tch2": "林導師"}[name], role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        tch = User.query.filter_by(username="tch").first()
        db.session.add(ClassAdvisor(teacher_id=tch.id, class_name="甲班", school_year=YEAR))
        for no, (name, cls, _) in SPEC.items():
            user = User(username=no.lower(), display_name=name, role="student", email=f"{no.lower()}@example.test")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=cls, admission_year=YEAR - 2))
            db.session.add(AttendanceSummary(student_id=user.id, school_year=YEAR, semester=1,
                                             totals={"至今缺課總時數": 41, "應上課 1/3 總時數": 40, "曠課": 12}))
        db.session.commit()

    def fake_assess(student, today=None, curriculum=None):
        overall = SPEC[student.student_profile.student_no][2]
        result = {"met": "met", "gap": "gap", "waiting": "insufficient_data"}[overall]
        return {"stage": {}, "items": {"certificates": {"result": result}}}

    monkeypatch.setattr(graduation_check_service, "assess", fake_assess)
    return app


class FakeAI:
    """假 AI：記下收到的內容，回傳固定結果。"""

    def __init__(self, result=None, error=None):
        self.prompts = []
        self.result = result or {"overview": "整體狀況穩定。", "comparison": "與上學期相比變化不大。",
                                 "suggestions": [{"text": "約談畢業門檻有缺口的學生", "reason": "缺口人數偏多"}]}
        self.error = error

    def __call__(self, prompt, schema):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.result, "fake"


def user(name):
    return User.query.filter_by(username=name).first()


def test_rule_draft_has_four_sections_and_no_ai(app):
    with app.app_context():
        review = service.generate(user("tch"), today=TODAY, ai_call=None, ai_ready=False)
        assert review.mode == "rule" and review.provider is None
        content = review.content_json
        assert set(content) >= {"overview", "comparison", "groups", "suggestions_note"}
        assert review.stats_json["students"] == 5          # 導師只看自己班（甲班 5 人）
        assert review.stats_json["grad_gap"] == 2
        labels = [g["label"] for g in content["groups"]]
        assert "畢業門檻有缺口" in labels and all(isinstance(g["count"], int) for g in content["groups"])
        assert len(review.suggestions) >= 1
        assert all(s.status == "pending" for s in review.suggestions)
        assert any("未啟用" in step["detail"] or "規則" in step["detail"] for step in review.run_log_json)


def test_chief_scope_is_whole_department(app):
    with app.app_context():
        review = service.generate(user("chief"), today=TODAY, ai_ready=False)
        assert review.scope_key == "dept" and review.stats_json["students"] == 6
        with pytest.raises(PermissionError):
            service.generate(user("assist"), today=TODAY, ai_ready=False)


def test_ai_receives_only_anonymous_numbers(app):
    """送出的內容不含任何姓名、學號、帳號、電子郵件，也不含缺曠。"""
    with app.app_context():
        fake = FakeAI()
        review = service.generate(user("chief"), today=TODAY, ai_call=fake)
        assert review.mode == "ai" and review.provider == "fake"
        assert len(fake.prompts) == 1
        sent = fake.prompts[0]
        for no, (name, cls, _) in SPEC.items():
            for secret in (name, no, no.lower(), f"{no.lower()}@example.test"):
                assert secret not in sent
        for word in ("缺曠", "缺課", "曠課", "王主任", "chief"):
            assert word not in sent
        assert "6" in sent                                  # 彙總數字有送


def test_payload_is_whitelisted_integers(app):
    with app.app_context():
        facts = service.collect(service.scope_for(user("chief")), TODAY)
        payload = service.ai_payload(facts["stats"], None)
        assert "absence_high" not in payload["current"]
        assert all(isinstance(v, int) for v in payload["current"].values())


def test_small_group_is_not_sent_to_ai(app):
    with app.app_context():
        db.session.add(ClassAdvisor(teacher_id=user("tch2").id, class_name="乙班", school_year=YEAR))
        db.session.commit()
        fake = FakeAI()
        review = service.generate(user("tch2"), today=TODAY, ai_call=fake)   # 乙班只有 1 人
        assert fake.prompts == [] and review.mode == "rule"
        assert any("少於" in step["detail"] for step in review.run_log_json)


def test_ai_failure_falls_back_to_rule_with_same_format(app):
    with app.app_context():
        from app.services.gemini_client import AIUnavailable
        review = service.generate(user("chief"), today=TODAY, ai_call=FakeAI(error=AIUnavailable("連不上")))
        assert review.mode == "rule"
        assert set(review.content_json) >= {"overview", "comparison", "groups"}
        assert review.suggestions
        assert any(step["status"] == "failed" for step in review.run_log_json)


def test_ai_output_that_leaks_a_name_is_dropped(app):
    with app.app_context():
        bad = {"overview": "測試乙表現不佳", "comparison": "x", "suggestions": [{"text": "找 S902 談", "reason": "r"}]}
        review = service.generate(user("chief"), today=TODAY, ai_call=FakeAI(result=bad))
        assert review.mode == "rule"
        assert "測試乙" not in review.content_json["overview"]


def test_comparison_with_previous_term(app):
    with app.app_context():
        first = service.generate(user("chief"), today=TODAY, ai_ready=False)
        assert any("還沒有上學期" in row["note"] for row in [first.content_json["comparison"]] if isinstance(row, dict)) \
            or "還沒有上學期" in str(first.content_json["comparison"])
        second = service.generate(user("chief"), today=NEXT_TERM, ai_ready=False)
        rows = second.content_json["comparison_rows"]
        assert rows and {"label", "previous", "current", "delta"} <= set(rows[0])
        assert second.content_json["previous_term"] == first.term_label


def test_suggestion_needs_owner_and_due_then_confirm(app):
    with app.app_context():
        teacher = user("tch")
        review = service.generate(teacher, today=TODAY, ai_ready=False)
        sid = review.suggestions[0].id
        with pytest.raises(service.DecisionError):
            service.decide(teacher, sid, "confirm", owner_id=None, due=date(2026, 12, 20), today=TODAY)
        with pytest.raises(service.DecisionError):
            service.decide(teacher, sid, "confirm", owner_id=teacher.id, due=None, today=TODAY)
        with pytest.raises(service.DecisionError):
            service.decide(teacher, sid, "confirm", owner_id=teacher.id, due=date(2026, 1, 1), today=TODAY)
        assert db.session.get(TermReviewSuggestion, sid).status == "pending"
        service.decide(teacher, sid, "confirm", owner_id=user("chief").id, due=date(2026, 12, 20), today=TODAY)
        row = db.session.get(TermReviewSuggestion, sid)
        assert (row.status, row.owner_id, row.due_date) == ("confirmed", user("chief").id, date(2026, 12, 20))
        assert AuditLog.query.filter_by(action="term_review.confirm").count() == 1
        with pytest.raises(service.DecisionError):   # 已決定不能再改
            service.decide(teacher, sid, "reject", today=TODAY)


def test_reject_keeps_record(app):
    with app.app_context():
        teacher = user("tch")
        review = service.generate(teacher, today=TODAY, ai_ready=False)
        sid = review.suggestions[0].id
        service.decide(teacher, sid, "reject", today=TODAY)
        assert db.session.get(TermReviewSuggestion, sid).status == "rejected"
        assert AuditLog.query.filter_by(action="term_review.reject").count() == 1


def test_cannot_decide_someone_elses_review(app):
    with app.app_context():
        review = service.generate(user("tch"), today=TODAY, ai_ready=False)
        with pytest.raises(PermissionError):
            service.decide(user("tch2"), review.suggestions[0].id, "reject", today=TODAY)


def test_audit_log_has_no_student_data(app):
    with app.app_context():
        service.generate(user("chief"), today=TODAY, ai_call=FakeAI())
        text = " ".join(str(row.detail_json) for row in AuditLog.query.filter_by(action="term_review.generate"))
        assert text and "測試" not in text and "S90" not in text


# ---------- 頁面 ----------

def login(client, name):
    path = "/staff/login" if name in ("chief", "assist", "tch", "tch2") else "/login"
    return client.post(path, data={"username": name, "password": "pw"})


def test_teacher_page_flow(app):
    client = app.test_client()
    login(client, "tch")
    page = client.get("/teacher/term-review")
    assert page.status_code == 200 and "學期回顧" in page.get_data(as_text=True)
    created = client.post("/teacher/term-review/generate", follow_redirects=True)
    html = created.get_data(as_text=True)
    for word in ("整體概況", "與上學期比較", "需要關心的群體", "改善建議", "規則產生", "執行紀錄"):
        assert word in html
    for name, _, _ in SPEC.values():
        assert name not in html
    with app.app_context():
        sid = TermReviewSuggestion.query.first().id
        chief_id = user("chief").id
    bad = client.post(f"/teacher/term-review/suggestions/{sid}", data={"action": "confirm"}, follow_redirects=True)
    assert "負責人" in bad.get_data(as_text=True)
    ok = client.post(f"/teacher/term-review/suggestions/{sid}",
                     data={"action": "confirm", "owner_id": chief_id, "due": date.fromordinal(date.today().toordinal() + 30).isoformat()}, follow_redirects=True)
    assert "已確認成立" in ok.get_data(as_text=True)
    # 12-01 防呆：期限不收十年以後（例如 2099 年），格式錯也不再默默變成「沒有期限」
    far = client.post(f"/teacher/term-review/suggestions/{sid}",
                      data={"action": "confirm", "owner_id": chief_id, "due": "2099-01-05"}, follow_redirects=True)
    assert "太遠" in far.get_data(as_text=True)


def test_page_access_by_role(app):
    anon = app.test_client()
    assert anon.get("/teacher/term-review").status_code in (302, 401, 403)
    assist = app.test_client()
    login(assist, "assist")
    assert assist.get("/staff/term-review").status_code == 403
    chief = app.test_client()
    login(chief, "chief")
    assert chief.get("/staff/term-review").status_code == 200
    assert chief.get("/teacher/term-review").status_code in (302, 403)
