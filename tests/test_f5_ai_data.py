"""F5：小助手的「AI 會用到的資料」與 /student/ai-data（合成資料，僅為測試資料）。"""
import re

from app.extensions import db
from app.models import CredentialRecord, LearningCourseRecord, Portfolio, StudentTarget, User
from tests.test_autobiography import app, choose_target, login  # noqa: F401  (app 是 fixture)
from tests.test_f4_ai_analysis import _seed


def test_assistant_panel_link_replaced(app):
    client = login(app)
    html = client.get("/student/portfolio").get_data(as_text=True)
    link = re.search(r'<a class="assistant__history-button" href="([^"]+)">([^<]+)</a>', html)
    assert link and link.group(1) == "/student/ai-data" and link.group(2) == "AI 會用到的資料"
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
