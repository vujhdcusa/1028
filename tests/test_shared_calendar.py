"""行事曆開放給每個角色（老師、科辦、管理員也能新增自己的行程、分類篩選）。（僅為測試資料）"""
import pytest

from app import create_app
from app.extensions import db
from app.models import StudentCalendarEvent, StudentProfile, SystemSetting, User
from app.services import check_dates


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name, role in (("tch1", "teacher"), ("tch2", "teacher"), ("stf1", "staff"), ("adm1", "admin"),
                           ("stu1", "student")):
            user = User(username=name, display_name="合成使用者", role=role)
            user.set_password("pw-123456789")
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, student_no=name, class_name="資五甲", admission_year=111))
        db.session.add(SystemSetting(key=check_dates.FIRST_KEY, value="2026-12-18"))
        db.session.commit()
        yield app


def client_for(app, name):
    client = app.test_client()
    client.post("/login", data={"username": name, "password": "pw-123456789"})
    return client


def form(**override):
    base = {"title": "導師會議", "day": "2026-12-03", "category": "school"}
    base.update(override)
    return base


@pytest.mark.parametrize("name", ["tch1", "stf1", "adm1"])
def test_every_staff_role_can_open_calendar_and_add_event(app, name):
    client = client_for(app, name)
    html = client.get("/calendar?month=2026-12").get_data(as_text=True)
    assert "data-schedule-month" in html
    # 11-27 使用者：二技招生日程要全體看得到；目標校系是學生個人的，仍只有學生有
    for key in ("admission", "check", "school", "exam", "personal"):
        assert f'name="show" value="{key}"' in html
    assert 'name="show" value="target"' not in html
    response = client.post("/calendar/events", data=form(title="導師會議", time="14:00", color="brick"))
    assert response.status_code == 302 and "/calendar" in response.headers["Location"]
    html = client.get("/calendar?month=2026-12").get_data(as_text=True)
    cell = html[html.index('data-day="2026-12-03"'):]
    cell = cell[:cell.index("</div>")]
    assert "導師會議" in cell and 'data-color="brick"' in cell and "14:00" in cell


def test_graduation_check_date_is_shown_to_everyone(app):
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    cell = html[html.index('data-day="2026-12-18"'):]
    assert 'data-category="check"' in cell[:cell.index("</div>")]


def test_events_are_private_per_user_and_deletable_only_by_owner(app):
    owner = client_for(app, "tch1")
    owner.post("/calendar/events", data=form())
    row = StudentCalendarEvent.query.one()
    other = client_for(app, "tch2")
    assert "導師會議" not in other.get("/calendar?month=2026-12").get_data(as_text=True)
    assert other.post(f"/calendar/events/{row.id}/delete").status_code == 404
    assert other.post(f"/calendar/events/{row.id}", data=form(title="被改")).status_code == 404
    assert owner.post(f"/calendar/events/{row.id}", data=form(title="改名")).status_code == 302
    assert owner.post(f"/calendar/events/{row.id}/delete").status_code == 302
    assert StudentCalendarEvent.query.count() == 0


def test_bad_input_rejected_and_anonymous_blocked(app):
    owner = client_for(app, "stf1")
    assert owner.post("/calendar/events", data=form(title="")).status_code == 400
    assert owner.post("/calendar/events", data=form(end_day="2026-12-01")).status_code == 400
    assert owner.post("/calendar/events", data=form(category="target")).status_code == 400
    anonymous = app.test_client()
    assert anonymous.get("/calendar").status_code in (401, 302)
    assert anonymous.post("/calendar/events", data=form()).status_code in (401, 302)
    assert StudentCalendarEvent.query.count() == 0


def test_student_is_sent_to_the_student_schedule_page(app):
    response = client_for(app, "stu1").get("/calendar?month=2026-12")
    assert response.status_code == 302 and "/student/schedule" in response.headers["Location"]


@pytest.mark.parametrize("name", ["tch1", "stf1", "adm1"])
def test_staff_calendar_shows_shared_admission_and_tcte_dates(app, name):
    """11-27 使用者：全體使用者的行事曆都沒有二技日程。教職員也要看到二技技優甄審與統測日期。"""
    # 12-02：統測改用二技統測日期（報名 11/30～12/7、考試 4/25），見 pathways.TWO_YEAR_116_*
    html = client_for(app, name).get("/calendar?month=2027-04").get_data(as_text=True)
    assert "二技技優甄審：網路報名" in html
    cell = html[html.index('data-day="2027-04-25"'):]
    cell = cell[:cell.index("</div>")]
    assert "116 學年度二技統測：考試" in cell
    december = client_for(app, name).get("/calendar?month=2026-12").get_data(as_text=True)
    cell = december[december.index('data-day="2026-12-01"'):]
    assert "116 學年度二技統測：報名" in cell[:cell.index("</div>")]


def test_upcoming_items_show_which_channel():
    """11-27 使用者：接下來的行程要看得出是什麼類別：標題前加管道小標籤。"""
    from app.services.schedule_month import _short, _tag
    assert (_tag("116 學年度統測：報名"), _short("116 學年度統測：報名")) == ("統測", "報名")
    assert (_tag("二技技優甄審：網路報名"), _short("二技技優甄審：網路報名")) == ("二技技優", "網路報名")
    assert (_tag("導師會議"), _short("導師會議")) == ("", "導師會議")


def test_upcoming_list_renders_channel_tag(app):
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    upcoming = html[html.index("smonth__next-list"):]
    upcoming = upcoming[:upcoming.index("</ol>")]
    assert 'class="smonth__next-tag"' in upcoming  # 接下來是哪幾筆會隨今天日期變，只檢查有標籤


def test_month_cells_show_short_channel_label(app):
    from app.services.schedule_month import _cell_label
    assert _cell_label("116 學年度統測：報名") == "統測｜報名"
    assert _cell_label("二技技優甄審：網路報名") == "技優｜網路報名"
    assert _cell_label("導師會議") == "導師會議"
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    cell = html[html.index('data-day="2026-12-01"'):]
    assert "統測｜報名" in cell[:cell.index("</div>")]


def test_tcte_and_skill_review_use_different_colors(app):
    """11-27 使用者：二技和統測要用顏色分開。統測歸「考試與證照」（磚紅），二技技優歸「招生日程」（青綠）。"""
    html = client_for(app, "tch1").get("/calendar?month=2027-04").get_data(as_text=True)
    exam = html[html.index('data-day="2027-04-25"'):]
    exam = exam[:exam.index("</div>")]
    assert 'data-category="exam"' in exam and 'data-color="brick"' in exam
    skill = html[html.index('data-day="2027-04-20"'):]
    skill = skill[:skill.index("</div>")]
    assert 'data-category="admission"' in skill and 'data-color="teal"' in skill


def test_month_view_also_lists_later_events(app):
    """11-27 使用者：除了本月行程，也要看到之後的行程（點了跳到那個月那一天）。"""
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    assert "之後的行程" in html
    later = html[html.index("之後的行程"):]
    later = later[:later.index("</ol>")]
    assert "二技技優甄審：報名資格審查" in later and "month=2027-04" in later and "day=2027-04-08" in later
    assert "116 學年度二技統測：報名" not in later  # 12 月的已經在本月行程，不重複
    assert "2027 年</small>4/8" in later  # 11-27 使用者：日期要打上年度


def test_upcoming_date_block_shows_year(app):
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    upcoming = html[html.index("smonth__next-list"):]
    assert '<small class="smonth__year">2027</small><small>4 月</small>8' in upcoming[:upcoming.index("</ol>")]


def _add_suggestions(app):
    """建一份檢討（tch1 建立）：一條已確認、負責人 tch2、期限 2026-12-15；一條還沒確認。"""
    from datetime import date

    from app.models import TermReview, TermReviewSuggestion
    users = {u.username: u for u in User.query.all()}
    chief = User(username="chf1", display_name="合成主任", role="staff", job_title="主任")
    chief.set_password("pw-123456789")
    db.session.add(chief)
    review = TermReview(scope_key="dept", scope_label="資管科", term_label="114-1", created_by_id=users["tch1"].id,
                        mode="rule", stats_json={}, content_json={}, run_log_json={})
    db.session.add(review)
    db.session.flush()
    db.session.add_all([
        TermReviewSuggestion(review_id=review.id, position=0, text="加開證照輔導", status="confirmed",
                             owner_id=users["tch2"].id, due_date=date(2026, 12, 15)),
        TermReviewSuggestion(review_id=review.id, position=1, text="還沒確認的建議", status="pending",
                             owner_id=users["tch2"].id, due_date=date(2026, 12, 16)),
    ])
    db.session.commit()


@pytest.mark.parametrize("name", ["tch2", "tch1", "chf1"])
def test_confirmed_suggestion_due_date_on_owner_creator_and_chief_calendar(app, name):
    """11-27 使用者：改善建議期限放進負責老師與主任的行事曆；沒確認的不放。"""
    _add_suggestions(app)
    html = client_for(app, name).get("/calendar?month=2026-12").get_data(as_text=True)
    assert "改善建議：加開證照輔導" in html and "改善建議期限" in html
    assert "還沒確認的建議" not in html


@pytest.mark.parametrize("name", ["stf1", "adm1"])
def test_suggestion_due_date_hidden_from_unrelated_users(app, name):
    _add_suggestions(app)
    html = client_for(app, name).get("/calendar?month=2026-12").get_data(as_text=True)
    assert "加開證照輔導" not in html
