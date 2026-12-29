"""12-01 防呆測試：各功能的日期欄，後端都要擋格式錯、2000 年以前、十年以後（9999 年）；不可能在未來的日期另外擋。

僅為測試資料。
"""
from datetime import date, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import SystemSetting, User
from app.services import announcement_service, check_dates, input_guard, student_calendar, term_review_service
from app.services import school_directory, transfer_plan

TODAY = date(2026, 12, 1)  # conftest 把防呆用的今天固定在這天
FAR = "9999-12-31"
ANCIENT = "1800-01-01"


# ---- 共用檢查 ----
@pytest.mark.parametrize("text", ["2026-13-45", "abc", "2026/12/01", "2026-2-3", " 2026-02-30 "])
def test_parse_rejects_bad_format(text):
    with pytest.raises(ValueError, match="格式不對"):
        input_guard.parse(text, "日期")


@pytest.mark.parametrize("text, message", [(FAR, "太遠"), (ANCIENT, "太早"), ("1999-12-31", "太早")])
def test_parse_rejects_out_of_range(text, message):
    with pytest.raises(ValueError, match=message):
        input_guard.parse(text, "日期")


def test_parse_accepts_blank_past_and_near_future():
    assert input_guard.parse("", "日期") is None and input_guard.parse("  ", "日期") is None
    assert input_guard.parse("2000-01-01", "日期") == date(2000, 1, 1)
    assert input_guard.parse("2024-05-01", "日期") == date(2024, 5, 1)  # 過去的日期可以（補記）
    soon = TODAY + timedelta(days=400)
    assert input_guard.parse(soon.isoformat(), "日期") == soon


def test_future_blocked_only_when_asked():
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert input_guard.parse(tomorrow, "日期") is not None
    with pytest.raises(ValueError, match="不能是未來"):
        input_guard.parse(tomorrow, "製發日期", allow_future=False)
    assert input_guard.parse(TODAY.isoformat(), "製發日期", allow_future=False) == TODAY


def test_latest_day_handles_leap_day():
    assert input_guard.latest_day(date(2028, 2, 29)) == date(2038, 2, 28)


# ---- 學生行事曆 ----
@pytest.mark.parametrize("day", [FAR, ANCIENT, "1999-06-01"])
def test_calendar_rejects_unreasonable_years(day):
    with pytest.raises(ValueError):
        student_calendar.fields({"title": "測試行程", "day": day, "category": "personal"})


def test_calendar_rejects_past_day_but_keeps_unchanged_old_day():
    """12-01 使用者：「不可以，你選過去的時間要做啥」。編輯舊行程時原本的日期不改可以照存。"""
    with pytest.raises(ValueError, match="已經過去"):
        student_calendar.fields({"title": "補記上週考試", "day": "2026-11-20", "category": "exam"})
    assert student_calendar.fields({"title": "今天", "day": "2026-12-01", "category": "exam"})["day"] == TODAY
    kept = student_calendar.fields({"title": "改名", "day": "2026-11-20", "category": "exam"}, keep=(date(2026, 11, 20),))
    assert kept["day"] == date(2026, 11, 20)


def test_upcoming_rules_for_announcement_due_and_check_dates():
    with pytest.raises(ValueError, match="已經過去"):
        announcement_service.parse_dates("2026-11-30", "")
    with pytest.raises(term_review_service.DecisionError, match="已經過去"):
        term_review_service.parse_date("2026-11-30")
    assert announcement_service.parse_dates("2026-11-30", "", keep=(date(2026, 11, 30),))[0] == date(2026, 11, 30)


def test_transfer_plan_dates_must_be_upcoming_and_exam_after_deadline():
    with pytest.raises(transfer_plan.PlanFormError, match="已經過去"):
        transfer_plan.parse_plan_form(plan_form(apply_start="2026-11-01"))
    with pytest.raises(transfer_plan.PlanFormError, match="考試日期不能早於報名截止日"):
        transfer_plan.parse_plan_form(plan_form(apply_start="2027-03-01", apply_end="2027-03-10", exam_date="2027-03-05"))
    fields, _ = transfer_plan.parse_plan_form(plan_form(apply_end="2027-03-10", exam_date="2027-03-10"))
    assert fields["exam_date"] == date(2027, 3, 10)

    class OldPlan:  # 編輯時已經過去的報名日不改，照存
        apply_start, apply_end, exam_date = date(2026, 11, 1), None, None
    fields, _ = transfer_plan.parse_plan_form(plan_form(apply_start="2026-11-01"), OldPlan)
    assert fields["apply_start"] == date(2026, 11, 1)


# ---- 公告活動日期、轉學考規劃、改善建議期限 ----
def test_announcement_dates_reject_far_future():
    with pytest.raises(ValueError, match="太遠"):
        announcement_service.parse_dates(FAR, "")
    with pytest.raises(ValueError, match="已經過去"):
        announcement_service.parse_dates(ANCIENT, "")
    assert announcement_service.parse_dates("2026-12-10", "2026-12-12") == (date(2026, 12, 10), date(2026, 12, 12))


def plan_form(**override):
    form = {"school_name": "測試科大", "department_name": "資管系", "admission_year": "116"}
    form.update(override)
    return form


@pytest.mark.parametrize("field", ["apply_start", "apply_end", "exam_date"])
@pytest.mark.parametrize("value", [FAR, "2026-13-45", "abc"])
def test_transfer_plan_rejects_bad_dates_instead_of_dropping_them(field, value):
    with pytest.raises(transfer_plan.PlanFormError):
        transfer_plan.parse_plan_form(plan_form(**{field: value}))


def test_transfer_plan_accepts_normal_dates():
    fields, _ = transfer_plan.parse_plan_form(plan_form(apply_start="2027-03-01", apply_end="2027-03-10",
                                                        exam_date="2027-05-01"))
    assert fields["exam_date"] == date(2027, 5, 1)


def test_term_review_due_rejects_bad_dates():
    assert term_review_service.parse_date("") is None
    assert term_review_service.parse_date("2027-01-15") == date(2027, 1, 15)
    for bad in ("abc", "2026-13-45", FAR):
        with pytest.raises(term_review_service.DecisionError):
            term_review_service.parse_date(bad)


# ---- 需要資料庫的：管理員畢業檢核日期、學校確認日期、轉學生學分抵免申請日期 ----
@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="guard-admin", display_name="測試管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        yield app


def test_graduation_check_dates_reject_far_future(app):
    admin = User.query.filter_by(username="guard-admin").one()
    for name in ("first", "second", "today"):
        with pytest.raises(ValueError):
            check_dates.save(admin, {name: FAR})
        db.session.rollback()
    assert SystemSetting.query.filter(SystemSetting.key.in_(check_dates.KEYS.values())).count() == 0
    check_dates.save(admin, {"first": "2027-03-01"})
    assert check_dates.dates()["first"] == date(2027, 3, 1)
    with pytest.raises(ValueError, match="已經過去"):
        check_dates.save(admin, {"first": "2027-03-01", "second": "2026-11-01"})
    db.session.rollback()
    check_dates.save(admin, {"first": "2027-03-01", "today": "2026-03-01"})  # 模擬今天可以是過去
    assert check_dates.dates()["today"] == date(2026, 3, 1)


def test_school_checked_on_cannot_be_in_future(app):
    header = "學校,地區,縣市,緯度,經度,官網,招生網站,確認日期\n"
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    for bad in (tomorrow, FAR, ANCIENT):
        with pytest.raises(school_directory.ImportRejected, match="確認日期"):
            school_directory.import_schools(header + f"防呆測試大學,北部,臺北市,25.0,121.5,,,{bad}\n")
        db.session.rollback()
    added, _ = school_directory.import_schools(header + f"防呆測試大學,北部,臺北市,25.0,121.5,,,{TODAY.isoformat()}\n")
    assert added == 1


def test_date_inputs_carry_min_max_hints(app):
    from flask import render_template_string
    with app.test_request_context():
        html = render_template_string('<input type="date" min="{{ date_min }}" max="{{ date_max }}">')
    assert 'min="2000-01-01"' in html and f'max="{input_guard.latest_day().isoformat()}"' in html


@pytest.mark.parametrize("body", [[1, 2], "text", 5, {"data": 5}, {"data": [None, {"x": 1}]}])
def test_nav_prefs_save_survives_odd_json(app, body):
    """12-01 防呆：側欄排法存檔被直接送 JSON 陣列時，以前會 500。"""
    with app.app_context():
        user = User(username="guard-student", display_name="測試學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "guard-student", "password": "pw"})
    assert client.post("/nav-prefs", json=body).status_code < 500


def test_calendar_today_time_must_not_be_past(monkeypatch):
    """12-01 使用者：「今天這個時間之前的時間不能打，也不能亂輸入」。（現在固定為 2026-12-01 14:30）"""
    from datetime import datetime, time
    monkeypatch.setattr(input_guard, "_now", lambda: datetime(2026, 12, 1, 14, 30))
    base = {"title": "測試行程", "day": "2026-12-01", "category": "personal"}
    with pytest.raises(ValueError, match="已經過去了"):
        student_calendar.fields({**base, "time": "14:29"})
    assert student_calendar.fields({**base, "time": "14:30"})["start_time"] == time(14, 30)
    assert student_calendar.fields({**base})["start_time"] is None  # 整天照常可以
    assert student_calendar.fields({**base, "day": "2026-12-02", "time": "08:00"})["start_time"] == time(8, 0)  # 明天早上可以
    for bad in ("25:00", "abc", "9:7", "14:30:99"):
        with pytest.raises(ValueError):
            student_calendar.fields({**base, "day": "2026-12-02", "time": bad})
    # 編輯今天已經開始的行程：原本的時間不改可以照存，改成更早的不行
    kept = student_calendar.fields({**base, "time": "09:00"}, keep=(date(2026, 12, 1),), keep_time=(date(2026, 12, 1), time(9, 0)))
    assert kept["start_time"] == time(9, 0)
    with pytest.raises(ValueError, match="已經過去了"):
        student_calendar.fields({**base, "time": "08:00"}, keep=(date(2026, 12, 1),), keep_time=(date(2026, 12, 1), time(9, 0)))
