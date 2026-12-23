"""F5：小助手的「AI 會用到的資料」與 /student/ai-data（合成資料，僅為測試資料）。"""
import re

from app.extensions import db
from app.models import CredentialRecord, LearningCourseRecord, Portfolio, StudentTarget, User
from tests.test_autobiography import app, choose_target, login  # noqa: F401  (app 是 fixture)
from tests.test_f4_ai_analysis import _seed


def test_assistant_panel_link_replaced(app):
    client = login(app)
    html = client.get("/student/portfolio").get_data(as_text=True)
    link = re.search(r'<a class="assistant__history-button" href="([^"]+)"[^>]*>(.*?)</a>', html, re.S)
    assert link and link.group(1) == "/student/ai-data"
    assert "AI 會用到的資料" in link.group(2) and "AI 資料" in link.group(2)  # 電腦完整、手機精簡
    assert "assistant__history-button" in html and 'assistant__history-button" href="/student/agent/issues"' not in html


def test_todo_page_still_reachable(app):
    client = login(app)
    assert client.get("/student/agent/issues").status_code == 200
    assert 'href="/student/agent/issues"' in client.get("/student/portfolio").get_data(as_text=True)  # 底部列／主選單


def test_page_groups_with_counts_and_pencil_links(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    response = client.get("/student/ai-data")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "AI 會用到的資料" in html and "遮蔽姓名" in html and "不放進備審" in html
    # 分類先出現（details），每類寫筆數
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        n_course = LearningCourseRecord.query.filter_by(student_id=stu.id, confirmation_status="confirmed",
                                                        excluded_from_package=False).count()
    assert n_course >= 1
    assert re.search(r"<details[^>]*data-ai-group=\"course\"[^>]*>\s*<summary>成績　%d 筆" % n_course, html)
    assert re.search(r"data-ai-group=\"credential\"[^>]*>\s*<summary>證照　\d+ 筆", html)
    assert re.search(r"data-ai-group=\"portfolio:internship\"[^>]*>\s*<summary>實習　\d+ 筆", html)
    with app.app_context():
        internship = Portfolio.query.filter_by(title="測試實習乙").one()
    assert f'href="/student/portfolio/{internship.id}/edit"' in html
    assert 'href="/student/learning-profile"' in html and 'href="/student/learning-profile/credentials"' in html
    assert "整段很長的說明不該出現在視窗" in html  # 點開看內容（在筆數清單的 details 裡）
    assert 'aria-label="編輯' in html


def test_only_own_confirmed_and_not_excluded(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/ai-data").get_data(as_text=True)
    assert "別人的" not in html and "測試未確認課" not in html and "測試不放備審" not in html
    html_other = login(app, "other").get("/student/ai-data").get_data(as_text=True)
    assert "測試資料庫管理" not in html_other and "別人的秘密經歷" in html_other


def test_without_target_lists_all_confirmed_with_note(app):
    _seed(app)
    client = login(app)
    with app.app_context():
        assert StudentTarget.query.count() == 0
    html = client.get("/student/ai-data").get_data(as_text=True)
    assert "還沒選校系" in html and "所有已確認" in html
    assert "測試資料庫管理" in html and "測試證照甲" in html and "測試不放備審" not in html


def test_with_target_note_names_first_choice(app):
    _seed(app)
    client = login(app)
    choose_target(app, client)
    html = client.get("/student/ai-data").get_data(as_text=True)
    assert "第一志願" in html and "還沒選校系" not in html


def test_requires_student_role(app):
    assert app.test_client().get("/student/ai-data").status_code in (302, 401, 403)


# ---- F45-3：第一志願照 preference_rank ----
def test_first_choice_uses_preference_rank(app):
    from app.models import AdmissionProgram
    from app.services.admission_service import published_programs
    from app.services.transfer_exam import is_transfer
    client = login(app)
    choose_target(app, client)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        first = StudentTarget.query.filter_by(student_id=stu.id).one()
        other = next(p for p in published_programs() if not is_transfer(p) and p.id != first.rule_version_id)
        first.preference_rank = 2
        db.session.add(StudentTarget(student_id=stu.id, rule_version_id=other.id, preference_rank=1))
        db.session.commit()
        expected = other.department_name
    html = client.get("/student/ai-data").get_data(as_text=True)
    assert f"第一志願「{other_label(app, expected)}" in html


def other_label(app, department):
    from app.models import AdmissionProgram
    with app.app_context():
        program = AdmissionProgram.query.filter_by(department_name=department).first()
        return f"{program.school_name} {program.department_name}"


# ---- F45-4：小助手按鈕樣式 ----
def test_assistant_button_css_not_pill_and_short_on_mobile():
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "app/static/css/student-v2/assistant.css").read_text(encoding="utf-8")
    block = re.search(r"\.as-v2 \.assistant__history-button \{([^}]*)\}", css).group(1)
    assert "999px" not in block and "border-radius" in block
    assert "white-space: nowrap" in css and "flex: none" in css or "flex: 0 0 auto" in css
    assert ".as-long" in css and ".as-short" in css


# ---- F45-6：主選單亮起與卡片樣式 ----
def test_my_data_menu_active_and_card_style(app):
    client = login(app)
    html = client.get("/student/ai-data").get_data(as_text=True)
    assert re.search(r'<a href="[^"]*"[^>]*aria-current="true"[^>]*>我的資料</a>', html)
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "app/static/css/ai-data.css").read_text(encoding="utf-8")
    block = re.search(r"\.aid-group \{([^}]*)\}", css).group(1)
    assert "background" in block and "border-radius" in block and "var(--card-glass" in block


# ---- F45-7：權限 ----
def test_teacher_blocked_and_anonymous_redirected(app):
    with app.app_context():
        teacher = User(username="tch", display_name="tch", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.commit()
    assert login(app, "tch").get("/student/ai-data").status_code == 403
    response = app.test_client().get("/student/ai-data")
    assert response.status_code in (302, 401, 403)
    if response.status_code == 302:
        assert "/login" in response.headers["Location"]


def test_page_says_where_ai_runs(app, monkeypatch):
    """12-24 回報：這頁要寫明 AI 在本機還是外部跑，文字要跟實際設定一致。"""
    from app.services import ai_gateway
    client = login(app, "stu")
    for order, words, absent in ((["ollama"], "資料不會送到學校以外", "送出前會先遮蔽姓名、學號、電話"),
                                 (["gemini", "ollama"], "Google Gemini", "資料不會送到學校以外"),
                                 ([], "學校目前沒有開啟 AI", "資料不會送到學校以外")):
        monkeypatch.setattr(ai_gateway, "order", lambda order=order: order)
        html = client.get("/student/ai-data").get_data(as_text=True)
        assert words in html and absent not in html
