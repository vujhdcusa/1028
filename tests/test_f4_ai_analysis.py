"""F4：生成自傳時的「AI 分析中」視窗與完成後的「這次 AI 參考了哪些資料」（合成資料，僅為測試資料）。"""
import json
import re
from pathlib import Path

from app.extensions import db
from app.models import AdmissionProgram, CredentialRecord, LearningCourseRecord, Portfolio, User
from app.services.autobiography_service import build_facts, generate_draft
from tests.test_autobiography import ANSWERS, app, choose_target, login  # noqa: F401  (app 是 fixture)

ROOT = Path(__file__).resolve().parents[1]


def _seed(app):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        other = User.query.filter_by(username="other").one()
        db.session.add_all([
            LearningCourseRecord(student_id=stu.id, course_name="測試資料庫管理", normalized_course_name="測試資料庫管理",
                                 score=91, confirmation_status="confirmed"),
            LearningCourseRecord(student_id=stu.id, course_name="測試未確認課", normalized_course_name="測試未確認課",
                                 score=50, confirmation_status="draft"),
            CredentialRecord(student_id=stu.id, credential_name="測試證照甲", confirmation_status="confirmed"),
            Portfolio(student_id=stu.id, title="測試實習乙", category="internship", school_year=3, status="confirmed",
                      description="整段很長的說明不該出現在視窗"),
            Portfolio(student_id=stu.id, title="測試不放備審", category="competition", school_year=3, status="confirmed",
                      excluded_from_package=True),
            Portfolio(student_id=other.id, title="別人的秘密經歷", category="competition", school_year=3, status="confirmed"),
            LearningCourseRecord(student_id=other.id, course_name="別人的課", normalized_course_name="別人的課",
                                 score=60, confirmation_status="confirmed"),
        ])
        db.session.commit()


def _modal_json(html):
    match = re.search(r'<script type="application/json" id="ai-analysis-data">(.*?)</script>', html, re.S)
    assert match, "頁面沒有放 AI 分析資料"
    return json.loads(match.group(1))


def test_modal_json_matches_build_facts(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    data = _modal_json(html)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        facts = build_facts(stu, AdmissionProgram.query.filter_by(program_code="208003").one())["items"]
    assert data["total"] == len(facts)
    assert sum(g["count"] for g in data["groups"]) == len(facts)
    assert all(g["count"] == len(g["names"]) for g in data["groups"])
    names = {name for g in data["groups"] for name in g["names"]}
    assert {"測試資料庫管理", "測試證照甲", "測試實習乙", "校園黑客松"} <= names
    labels = {g["label"] for g in data["groups"]}
    assert {"成績", "證照", "實習"} <= labels


def test_modal_json_has_only_own_confirmed_names(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    data = _modal_json(html)
    blob = json.dumps(data, ensure_ascii=False)
    assert "別人的" not in blob and "測試未確認課" not in blob and "測試不放備審" not in blob
    assert "整段很長的說明" not in blob and "三人一組" not in blob  # 只放名稱，不放內容


def test_page_has_dialog_hooks_and_assets(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    assert "js/ai-analysis.js" in html and "css/ai-analysis.css" in html
    assert 'data-ai-analysis-dialog' in html and "AI 分析中" in html
    form = re.search(r'<form[^>]*action="/student/autobiography/generate"[^>]*>', html).group(0)
    assert "data-ai-analysis" in form


def test_ai_analysis_dialog_is_on_the_page_once(app):
    """2026-12-29：合併後同一個視窗被載入兩次，編號重複會讓程式抓錯元件。"""
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    assert html.count('id="ai-analysis-data"') == 1
    assert html.count('id="ai-dialog-title"') == 1


def test_generated_page_lists_used_data_collapsed(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        generate_draft(stu, prog, ANSWERS, generate=lambda prompt, schema: {
            "paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": ["F1"]}]})
    html = client.get("/student/autobiography").get_data(as_text=True)
    block = re.search(r'<details class="ai-used"[^>]*>(.*?)</details>\s*(?=<)', html, re.S)
    assert block and "這次 AI 參考了哪些資料" in block.group(0)
    assert " open" not in re.search(r'<details class="ai-used"[^>]*>', html).group(0)
    assert "測試資料庫管理" in block.group(1) and "別人的" not in block.group(1)


def test_assets_respect_reduced_motion_and_untouched_shared_files():
    js = (ROOT / "app/static/js/ai-analysis.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/ai-analysis.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js and "prefers-reduced-motion" in css
    assert "textContent" in js and "innerHTML" not in js
    assert "italic" not in css and "gradient" not in css and "999px" not in css


# ---- F45-1：視窗與 AI 實際收到的一致 ----
def test_sensitive_facts_flagged_like_outbound_payload(app):
    from app.services.ai_privacy import outbound_payload
    _seed(app)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        db.session.add(Portfolio(student_id=stu.id, title="測試請假志工", category="service", school_year=3,
                                 status="confirmed"))
        db.session.commit()
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    data = _modal_json(html)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        facts = build_facts(stu, AdmissionProgram.query.filter_by(program_code="208003").one())["items"]
    omitted = [f for f in facts if outbound_payload(f["text"]) == "[已省略敏感內容]"]
    assert len(omitted) == 1
    assert data["skipped"] == 1 and data["total"] == len(facts) - 1
    assert sum(g["count"] for g in data["groups"]) == data["total"]
    assert "測試請假志工" not in json.dumps(data, ensure_ascii=False)


def test_used_list_marks_sensitive_and_adjusts_count(app):
    _seed(app)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        db.session.add(Portfolio(student_id=stu.id, title="測試遲到經驗", category="service", school_year=3,
                                 status="confirmed"))
        db.session.commit()
    client = login(app)
    choose_target(app, client)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        generate_draft(stu, prog, ANSWERS, generate=lambda prompt, schema: {
            "paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": ["F1"]}]})
        n_facts = len(build_facts(stu, prog)["items"])
    html = client.get("/student/autobiography").get_data(as_text=True)
    block = re.search(r'<details class="ai-used"[^>]*>(.*?)</details>\s*(?=<)', html, re.S).group(0)
    assert "含敏感字樣，已略過" in block and "測試遲到經驗" in block
    assert f"（{n_facts - 1} 筆）" in block


# ---- F45-2、F45-5：視窗操作 ----
def test_dialog_focus_progress_and_close_button(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/autobiography").get_data(as_text=True)
    assert re.search(r'<h2 id="ai-dialog-title" tabindex="-1">', html)
    assert re.search(r'data-ai-progress[^>]*aria-live="polite"|aria-live="polite"[^>]*data-ai-progress', html)
    assert re.search(r'<button[^>]*data-ai-close[^>]*hidden', html)
    js = (ROOT / "app/static/js/ai-analysis.js").read_text(encoding="utf-8")
    assert "60000" in js and "focus(" in js and "這次會用到的資料" in js  # 12-22：不再寫「已看幾筆」（那是計時器排的）
