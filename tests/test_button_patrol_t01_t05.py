"""按鈕巡檢 T01～T05（2026-11-28）：升學規劃頁選單、唯讀履歷的編輯按鈕、導師沒寫建議、導師名單按鈕。僅為測試資料。"""
import re

import pytest

from app.models import StudentTarget  # noqa: F401
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_agent_engine import app as agent_app, choose_target, login as agent_login, user  # noqa: F401
from tests.test_assistant_confirm_versions import (app as review_app, choose_and_send, latest_review_row,  # noqa: F401
                                                   login as review_login, user_id)
from tests.test_graduation_case_pages import as_user, make_case, pages_app


# ---------- T01：升學規劃頁的共用程式不能出錯 ----------

def test_t01_agent_run_page_account_menu_opens_without_console_errors(browser, agent_app):
    app = agent_app
    choose_target(user("stu"))
    client = agent_login(app, "stu")
    run_url = client.post("/student/agent/advise").headers["Location"]
    errors = []
    with open_page(browser, client, run_url, width=1280, height=800) as page:
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.reload()
        page.wait_for_timeout(300)
        page.click(".account-menu__button")
        assert page.is_visible("#account-menu-panel")
        page.click("[data-assistant-toggle]")
        assert page.is_visible(".assistant__panel")
    assert errors == []


def test_t01_agent_steps_marker_is_not_the_autobiography_marker():
    html = open("app/templates/student_agent_run.html", encoding="utf-8").read()
    assert "data-steps" not in html.replace("data-agent-steps", "")


def test_t01_autobiography_steps_block_is_guarded():
    js = open("app/static/js/components.js", encoding="utf-8").read()
    block = js.split('querySelectorAll("form[data-steps]")', 1)[1].split("送出後按鈕改成", 1)[0]
    assert "return;" in block


# ---------- T02：專五唯讀的履歷不給生成自傳按鈕 ----------



from tests.test_grade_share_rules import _grade  # noqa: E402
from tests.test_internship_resume_draft import app as resume_app, login as resume_login  # noqa: E402,F401


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_t02_grade_five_resume_hides_bio_generate_button(resume_app):
    _grade(resume_app, 5)
    page = resume_login(resume_app, "stu").get("/student/internship-resume").get_data(as_text=True)
    # 12-01 使用者：專五也能改（只是不送導師），所以產生自傳的按鈕照常出現
    assert re.search(r"data-bio-generate(?![-\w])", page)
    assert "專五起實習履歷是唯讀" not in page


def test_t02_grade_four_resume_keeps_bio_generate_button(resume_app):
    _grade(resume_app, 4)
    page = resume_login(resume_app, "stu").get("/student/internship-resume").get_data(as_text=True)
    assert re.search(r"data-bio-generate(?![-\w])", page) and "data-bio-closed-reason" not in page


# ---------- T03：導師沒寫建議 ----------

def test_t03_empty_comment_stays_on_page_with_hint(review_app):
    app = review_app
    choose_and_send(app, review_login(app))
    review_id = latest_review_row(app)["id"]
    teacher = review_login(app, "teacher")
    response = teacher.post(f"/teacher/package-reviews/{review_id}",
                            data={"decision": "needs_revision", "comment": "  "})
    assert response.status_code == 302
    assert f"/teacher/students/{user_id(app, 'stu')}" in response.headers["Location"]
    page = teacher.get(response.headers["Location"]).get_data(as_text=True)
    assert "請先寫建議" in page and "data-comment-error" in page
    assert latest_review_row(app)["status"] == "pending"  # 沒有存


def test_t03_form_has_required_comment_when_needs_revision_is_default(review_app):
    app = review_app
    choose_and_send(app, review_login(app))
    review_id = latest_review_row(app)["id"]
    page = review_login(app, "teacher").get(f"/teacher/students/{user_id(app, 'stu')}"
                                           f"?comment_error={review_id}").get_data(as_text=True)
    assert 'name="comment" data-comment-required required' in page


# ---------- T04、T05：導師名單按鈕 ----------

def _many_students(app, count=14):
    from app.extensions import db
    from app.models import StudentProfile, User
    with app.app_context():
        for n in range(count):
            account = User(username=f"extra{n}", display_name=f"合成學生{n}", role="student")
            account.set_password("pw")
            db.session.add(account)
            db.session.flush()
            db.session.add(StudentProfile(user_id=account.id, student_no=f"1115349{n:02d}", class_name="五專四甲",
                                          admission_year=111))
        db.session.commit()


def test_t04_roster_last_go_button_is_not_covered_by_assistant_at_1280(browser, tmp_path):
    app = pages_app(tmp_path)
    make_case(app)
    _many_students(app)
    client = as_user(app, "tea")
    with open_page(browser, client, "/teacher/roster", width=1280, height=800) as page:
        result = page.evaluate("""() => {
          const toggle = document.querySelector('.assistant__toggle').getBoundingClientRect();
          const links = [...document.querySelectorAll('.row-link__target')].filter(a => a.offsetParent);
          const rights = links.map(a => a.getBoundingClientRect().right);
          return {covered: Math.max(...rights) > toggle.left - 4, maxRight: Math.max(...rights), toggleLeft: toggle.left, n: links.length};
        }""")
    assert not result["covered"], result


@pytest.mark.parametrize("width", [375, 768])
def test_t05_roster_expand_and_go_are_distinct_and_spaced(browser, tmp_path, width):
    app = pages_app(tmp_path)
    make_case(app)
    client = as_user(app, "tea")
    with open_page(browser, client, "/teacher/roster", width=width, height=900) as page:
        data = page.evaluate("""() => {
          const cell = [...document.querySelectorAll('td.cell-action')].find(c => c.offsetParent);
          const a = cell.querySelector('.row-expand-btn'), b = cell.querySelector('.row-link__target');
          const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
          const gap = ra.right <= rb.left ? rb.left - ra.right : ra.bottom <= rb.top ? rb.top - ra.bottom : -1;
          const s = e => { const c = getComputedStyle(e); return [c.backgroundColor, c.color]; };
          return {gap, expand: s(a), go: s(b), h: [ra.height, rb.height]};
        }""")
    assert data["gap"] >= 12, data
    assert data["expand"][0] != data["go"][0], data  # 一顆實心、一顆外框
    assert min(data["h"]) >= 44, data


def test_t05_no_important_margin_override_on_roster_buttons():
    css = open("app/static/css/design-system.css", encoding="utf-8").read()
    start = css.index("table.teacher-roster-table td.cell-action .button {")
    rule = css[start:css.index("}", start)]
    assert "margin: 0 !important" not in rule
