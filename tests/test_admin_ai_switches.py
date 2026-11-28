"""G9：AI 總覽每一塊的開關。關閉後入口改走替代做法、不出 500；重新開啟恢復；只有管理員能切換。僅為測試資料（合成）。"""
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, SystemSetting, User
from app.services import ai_catalog, ai_gateway, gemini_client
from app.services.gemini_client import AIUnavailable

KEYS = [item["key"] for item in ai_catalog.ITEMS if ai_catalog.switchable(item["key"])]


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "AI_ENABLED": True, "AI_PROVIDER": "ollama", "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role, title in (("adm", "admin", None), ("chief", "staff", "主任"), ("tea", "teacher", None),
                                      ("113534904", "student", None)):
            user = User(username=username, display_name=f"合成{username}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534904").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534904", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def set_switch(client, key, on):
    return client.post(f"/admin/ai-overview/switch/{key}", data={"enabled": "1" if on else "0"})


# ---------- 切換本身 ----------

def test_default_is_on_and_toggle_writes_setting_and_audit(app):
    admin = login(app, "adm")
    with app.app_context():
        assert all(ai_catalog.enabled(key) for key in KEYS)
    assert set_switch(admin, "record_summary", False).status_code == 302
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is False and ai_catalog.enabled("project_analyze") is True
        assert SystemSetting.query.filter_by(key="ai_feature_record_summary").one().value == "0"
        log = AuditLog.query.filter_by(action="ai.feature_switch").one()
        assert log.detail_json == {"feature": "record_summary", "from": True, "to": False}
    set_switch(admin, "record_summary", True)
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is True
        assert AuditLog.query.filter_by(action="ai.feature_switch").count() == 2


def test_database_error_counts_as_on(app):
    with app.app_context():
        SystemSetting.__table__.drop(db.engine)
        assert all(ai_catalog.enabled(key) for key in KEYS)  # 出錯當開啟，免得整站 AI 一起失效


def test_only_admin_can_switch(app):
    for username in ("113534904", "chief", "tea"):
        assert set_switch(login(app, username), "record_summary", False).status_code == 403
    assert app.test_client().post("/admin/ai-overview/switch/record_summary", data={"enabled": "0"}).status_code in (401, 302)
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is True
    assert set_switch(login(app, "adm"), "no_such_feature", False).status_code == 404
    assert set_switch(login(app, "adm"), "security_check", False).status_code == 404  # 不呼叫 AI 的項目沒有開關


def test_overview_shows_switch_label_confirm_and_dims_off_brick(app):
    admin = login(app, "adm")
    html = admin.get("/admin/ai-overview").get_data(as_text=True)
    assert html.count('role="switch"') == len(KEYS)
    block = html.split('data-ai-item="autobiography_draft"', 1)[1].split("</li>", 1)[0]
    assert "幫學生擬自傳草稿：開啟中" in block and "data-confirm-off" in block
    set_switch(admin, "autobiography_draft", False)
    html = admin.get("/admin/ai-overview").get_data(as_text=True)
    block = html.split('id="brick-autobiography_draft"', 1)[1].split("</li>", 1)[0]
    assert "已關閉" in block and "管理員已關閉這項 AI 功能" in block and "data-confirm-off" not in block
    assert re.search(r'brick--off"[^>]*id="brick-autobiography_draft"', html) or "brick--off" in html.split('id="brick-autobiography_draft"')[0][-200:]
    set_switch(admin, "autobiography_draft", True)
    assert "brick--off" not in admin.get("/admin/ai-overview").get_data(as_text=True)


# ---------- 每個功能：真的打到呼叫點，關閉後 AI 不會被呼叫、替代做法有出現 ----------

@pytest.fixture()
def spies(monkeypatch):
    """所有直接呼叫 AI 的地方都換成會記錄、並丟 AIUnavailable 的假函式。"""
    from app.services import admission_agent_service, ollama_client
    calls = []

    def make(name):
        def spy(*args, **kwargs):
            calls.append(name)
            raise AIUnavailable("測試用：AI 不可用")
        return spy

    monkeypatch.setattr(ai_gateway, "CALLERS", {name: make(name) for name in ai_gateway.PROVIDERS})
    monkeypatch.setattr(gemini_client, "chat", make("gemini.chat"))
    monkeypatch.setattr(gemini_client, "generate_json", make("gemini.generate_json"))
    monkeypatch.setattr(admission_agent_service, "search_web", make("search_web"))
    monkeypatch.setattr(ollama_client, "generate_json", make("ollama"))
    return calls


def _student():
    return User.query.filter_by(username="113534904").one()


def _admin():
    return User.query.filter_by(username="adm").one()


def _entry_assistant_chat(app):
    from app.services import assistant_service
    return assistant_service.ask(_student(), "畢業門檻")["answer"]


def _entry_autobiography_assistant(app):
    from app.services import autobiography_assistant_service as service
    return service.generate_rewrite("我很喜歡寫程式")


def _entry_award(app):
    from app.services import award_record_service
    path = Path(app.config["UPLOAD_FOLDER"])
    path.mkdir(parents=True, exist_ok=True)
    (path / "x.pdf").write_bytes(b"%PDF-1.4 test")
    return str(award_record_service.extract_rows(str(path / "x.pdf"), "x.pdf", ())[1])


def _entry_teacher_summary(app):
    from app.services import teacher_ai_summary
    students = []
    for index in range(5):
        user = User(username=f"11353490{index}x", display_name=f"合成{index}", role="student")
        user.password_hash = "x"
        db.session.add(user)
        students.append(user)
    db.session.flush()
    return teacher_ai_summary.summarize(students)["mode"]


def _entry_patrol(app):
    from app.services import agent_patrol
    return agent_patrol.run_patrol(_admin(), fetch=lambda url: (b"x", "application/pdf"))["steps"]


def _entry_advisor(app):
    from app.services import agent_advisor
    return [step["tool"] for step in agent_advisor.run_advisor(_student())["steps"]]


def _entry_discover(app):
    from app.services import admission_agent_service
    return admission_agent_service.discover_sources(_admin(), queries=["q"]).status


def _entry_record_summary(app):
    from types import SimpleNamespace
    from app.services import project_link_reader, record_summary
    # 要用 MonkeyPatch 包起來：直接指定會一直留著，害後面讀連結的測試全部失效
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(project_link_reader, "fetch", lambda url: "實習內容很多字" * 30)
        evidence = SimpleNamespace(file_path=None, external_url="https://github.com/x/y")
        try:
            record_summary.draft_summary(None, _student(), evidence)
        except AIUnavailable as exc:
            return str(exc)


def _entry_resume_bio(app):
    from app.services import resume_bio_ai
    return resume_bio_ai.generate(_student(), {"texts": {"study": "我做過專題"}, "experiences": [], "credentials": []})["provider"]


def _entry_family(app):
    from app.services import internship_resume_draft
    return internship_resume_draft.family_paragraph(_student(), "家人都很支持我")


# key -> (呼叫入口, 關閉時應該看到的替代做法、開啟時 AI 會不會被打到)
ENTRIES = {
    "assistant_chat": (_entry_assistant_chat, lambda r: "管理員已關閉這項 AI 功能" in r, True),
    "autobiography_assistant": (_entry_autobiography_assistant, lambda r: bool(r), True),
    "award_classify": (_entry_award, lambda r: "管理員已關閉這項 AI 功能" in r, False),
    "teacher_summary": (_entry_teacher_summary, lambda r: r != "ai", True),
    "agent_patrol": (_entry_patrol, lambda r: r is not None, True),
    "student_agent": (_entry_advisor, lambda r: r[:2] == ["rank_programs", "list_my_targets"], True),
    "admission_agent": (_entry_discover, lambda r: r == "succeeded", True),
    "record_summary": (_entry_record_summary, lambda r: r and "管理員已關閉這項 AI 功能" in r, True),
    "internship_resume_bio": (_entry_resume_bio, lambda r: r == "rules", True),
}


@pytest.mark.parametrize("key", sorted(ENTRIES))
def test_entry_calls_no_ai_when_off_and_recovers_when_on(app, spies, key):
    entry, fallback_ok, reaches_ai_when_on = ENTRIES[key]
    admin = login(app, "adm")
    with app.app_context():
        entry(app)
        if reaches_ai_when_on:
            assert spies, f"{key}：開啟時應該會打到 AI（測試本身沒有走到呼叫點）"
    spies.clear()
    set_switch(admin, key, False)
    with app.app_context():
        result = entry(app)
        assert spies == [], f"{key}：關閉後 AI 還是被呼叫了：{spies}"
        assert fallback_ok(result), f"{key}：關閉後沒有走替代做法：{result!r}"
    set_switch(admin, key, True)
    with app.app_context():
        entry(app)
        if reaches_ai_when_on:
            assert spies, f"{key}：重新開啟後沒有恢復"


def test_family_paragraph_and_graduation_policy_do_not_call_ai_when_off(app, spies):
    from app.services import graduation_policy_summary
    admin = login(app, "adm")
    set_switch(admin, "internship_resume_bio", False)
    set_switch(admin, "graduation_policy", False)
    with app.app_context():
        text, note = _entry_family(app)
        assert text and spies == []
        graduation_policy_summary.refresh_if_due()
        assert spies == []


def test_term_review_does_not_call_ai_when_off(app, spies):
    from app.services import term_review_service
    set_switch(login(app, "adm"), "term_review", False)
    with app.app_context():
        term_review_service.generate(User.query.filter_by(username="chief").one())
    assert spies == []


@pytest.mark.parametrize("key", KEYS)
def test_each_switchable_feature_is_guarded_in_its_code(key):
    """每個有開關的功能，程式碼裡都要有用這個代號檢查（新增功能忘了接線會失敗）。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    item = ai_catalog.get_item(key)
    sources = "".join((root / rel).read_text(encoding="utf-8") for rel in item["modules"])
    assert f'"{key}"' in sources, f"{key} 沒有在 {item['modules']} 裡檢查開關"


# ---------- 各入口的實際行為 ----------

def test_assistant_chat_falls_back_to_offline_answer(app):
    from app.services import assistant_service
    set_switch(login(app, "adm"), "assistant_chat", False)
    with app.app_context():
        user = User.query.filter_by(username="113534904").one()
        reply = assistant_service.ask(user, "畢業門檻")
        assert "管理員已關閉這項 AI 功能" in reply["answer"] and reply["steps"] == ["查科上規定"]


def test_autobiography_rewrite_uses_rules_when_off(app):
    from app.services import autobiography_assistant_service as service
    calls = []
    fakes = {"ollama": lambda text, schema: calls.append(1) or {"rewritten": "AI 改寫"}}
    with app.app_context():
        assert service.generate_rewrite("我很喜歡寫程式", callers=fakes) == "AI 改寫"
    set_switch(login(app, "adm"), "autobiography_assistant", False)
    calls.clear()
    with app.app_context():
        text = service.generate_rewrite("我很喜歡寫程式", callers=fakes)
        assert calls == [] and text and text != "AI 改寫"  # 沒有呼叫 AI，走規則改寫


def test_award_extract_rows_tells_manual_entry_when_off(app, tmp_path):
    from app.services import award_record_service
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4 test")
    set_switch(login(app, "adm"), "award_classify", False)
    with app.app_context():
        rows, warnings = award_record_service.extract_rows(str(path), "x.pdf", ())
    assert rows == [] and "管理員已關閉這項 AI 功能" in warnings[0] and "自己" in warnings[0]


def test_agent_decider_falls_back_to_fixed_plan_when_off(app):
    from app.services import agent_engine
    with app.app_context():
        assert agent_engine.pick_decider("x", chat=lambda *a, **k: None) is not None
    set_switch(login(app, "adm"), "agent_patrol", False)
    with app.app_context():
        assert agent_engine.pick_decider("x", chat=lambda *a, **k: None) is None


def test_teacher_summary_stays_local_when_off(app):
    from app.services import teacher_ai_summary
    set_switch(login(app, "adm"), "teacher_summary", False)
    with app.app_context():
        students = [User.query.filter_by(username="113534904").one()] * 1
        assert teacher_ai_summary.summarize(students)["mode"] != "ai"


def test_data_is_never_deleted_by_switching(app):
    admin = login(app, "adm")
    for key in KEYS:
        set_switch(admin, key, False)
    for key in KEYS:
        set_switch(admin, key, True)
    with app.app_context():
        assert User.query.count() == 4
        assert AuditLog.query.filter_by(action="ai.feature_switch").count() == len(KEYS) * 2


# ---------- G-F9：開啟時一定打得到呼叫點（避免測試其實什麼都沒測到） ----------

def test_term_review_reaches_ai_when_on_and_enough_students(app, spies):
    from app.models import StudentProfile
    from app.services import term_review_service
    with app.app_context():
        for index in range(6):
            user = User(username=f"11353481{index}", display_name=f"合成學生{index}", role="student")
            user.password_hash = "x"
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"11353481{index}", class_name="資管科三甲",
                                          admission_year=113))
        db.session.commit()
        chief = User.query.filter_by(username="chief").one()
        term_review_service.generate(chief)
        assert spies, "人數達門檻、AI 開啟時，學期檢視應該會呼叫 AI"
        spies.clear()
    set_switch(login(app, "adm"), "term_review", False)
    with app.app_context():
        term_review_service.generate(User.query.filter_by(username="chief").one())
        assert spies == []


def test_graduation_policy_reaches_ai_when_on(app, spies, monkeypatch):
    from app.services import graduation_policy_summary as policy

    class FakePage:
        def get_textpage(self):
            return self

        def get_text_bounded(self):
            return "畢業門檻 證照不符時可補救"

        def close(self):
            pass

    class FakePdf:
        def __init__(self, content):
            pass

        def __len__(self):
            return 1

        def __getitem__(self, index):
            return FakePage()

        def close(self):
            pass

    monkeypatch.setattr(policy.form_source_agent, "fetch", lambda source: b"%PDF fake")
    monkeypatch.setattr(policy.pypdfium2, "PdfDocument", FakePdf)
    with app.app_context():
        policy.refresh_if_due()
        assert spies, "開啟時應該會呼叫 AI 摘要"
        spies.clear()
        app.extensions[policy.KEY]["retry_at"] = 0
    set_switch(login(app, "adm"), "graduation_policy", False)
    with app.app_context():
        app.extensions[policy.KEY]["retry_at"] = 0
        policy.refresh_if_due()
        assert spies == []


def test_project_analyze_reaches_ai_when_on_and_not_when_off(app, spies, monkeypatch):
    from app.models import Portfolio, PortfolioEvidence
    from app.services import project_link_reader
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "這個系統用 Flask 整理學習資料。")
    with app.app_context():
        student = _student()
        record = Portfolio(student_id=student.id, title="學習系統", category="project", status="confirmed")
        db.session.add(record)
        db.session.flush()
        link = PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="說明",
                                 external_url="https://github.com/example/repo")
        db.session.add(link)
        db.session.commit()
        pid, eid = record.id, link.id
    student_client = login(app, "113534904")
    response = student_client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid})
    assert response.status_code == 200 and spies, "開啟時應該會呼叫 AI 分析"
    spies.clear()
    set_switch(login(app, "adm"), "project_analyze", False)
    response = student_client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid})
    assert response.status_code == 200 and spies == [] and "管理員已關閉這項 AI 功能" in response.get_data(as_text=True)


def test_resume_bio_reaches_ai_when_on(app, spies):
    from app.services import resume_bio_ai
    with app.app_context():
        resume_bio_ai.generate(_student(), {"texts": {"study": "我做過專題"}, "experiences": [], "credentials": []})
        assert spies
