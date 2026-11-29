"""學生招生時程頁的月曆：格子標行程名稱、點日期看詳情、與下方日程同一來源。（僅為測試資料）"""
from datetime import date, datetime

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import schedule_month


def ev(uid, name, start, end=None, all_day=False, note="", url=""):
    return {"uid": uid, "name": name, "start": start, "end": end, "all_day": all_day,
            "description": note, "url": url}


EVENTS = [
    ev("a", "報名開始", datetime(2026, 4, 9, 10, 0), datetime(2026, 4, 13, 17, 0), note="網路報名", url="https://example.edu.tw"),
    ev("b", "繳費截止", datetime(2026, 4, 22, 0, 0), datetime(2026, 4, 23, 0, 0)),  # 24:00 結束，不可多標 4/23
    ev("c", "單日審查", datetime(2026, 4, 20, 10, 0)),
]


def build(selected=None, month=date(2026, 4, 1)):
    return schedule_month.build_month(EVENTS, month, selected=selected, today=date(2026, 4, 10))


def cell(model, day):
    return next(c for week in model["weeks"] for c in week if c["day"] == day)


def test_grid_is_whole_weeks_starting_sunday():
    model = build()
    assert all(len(week) == 7 for week in model["weeks"])
    assert model["weeks"][0][0]["day"].weekday() == 6
    assert cell(model, date(2026, 4, 10))["is_today"] is True
    assert cell(model, date(2026, 4, 1))["in_month"] is True


def test_cell_shows_event_names_not_only_dots():
    model = build()
    assert [i["name"] for i in cell(model, date(2026, 4, 20))["items"]] == ["單日審查"]
    assert [i["name"] for i in cell(model, date(2026, 4, 11))["items"]] == ["報名開始"]  # 跨日行程每天都標


def test_chip_drops_repeated_channel_prefix_but_keeps_full_name():
    events = [ev("p", "二技技優甄審：網路報名", datetime(2026, 4, 20, 10, 0))]
    model = schedule_month.build_month(events, date(2026, 4, 1), today=date(2026, 4, 1))
    item = cell(model, date(2026, 4, 20))["items"][0]
    # 11-27 使用者：格子裡要看得出管道，改成短標籤＋項目
    assert item["short"] == "技優｜網路報名" and item["name"] == "二技技優甄審：網路報名"


def test_midnight_end_does_not_spill_to_next_day():
    model = build()
    assert cell(model, date(2026, 4, 22))["count"] == 1
    assert cell(model, date(2026, 4, 23))["count"] == 0


def test_selected_day_detail_lists_time_note_and_source():
    model = build(selected=date(2026, 4, 9))
    detail = model["detail"]
    assert [d["name"] for d in detail] == ["報名開始"]
    assert detail[0]["when"] == "2026/04/09 10:00 至 2026/04/13 17:00"
    assert detail[0]["note"] == "網路報名" and detail[0]["url"] == "https://example.edu.tw"
    assert cell(model, date(2026, 4, 9))["is_selected"] is True


def test_prev_next_month_and_parse():
    model = build(month=date(2026, 1, 1))
    assert model["prev"] == date(2025, 12, 1) and model["next"] == date(2026, 2, 1)
    assert schedule_month.parse_month("2026-04") == date(2026, 4, 1)
    assert schedule_month.parse_month("2026-13") is None and schedule_month.parse_month("abc") is None
    assert schedule_month.parse_day("2026-02-30") is None


def test_default_month_prefers_next_event_when_current_month_is_empty():
    start = schedule_month.default_month(EVENTS, today=date(2026, 8, 3))
    assert start == date(2026, 8, 1)  # 沒有後續行程時停在本月
    assert schedule_month.default_month(EVENTS, today=date(2026, 4, 10)) == date(2026, 4, 1)


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        user = User(username="mon1", display_name="合成學生", role="student")
        user.set_password("pw-123456789")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="mon1", class_name="資五甲", admission_year=111))
        db.session.commit()
        yield app


def login(client):
    client.post("/login", data={"username": "mon1", "password": "pw-123456789"})


def test_schedule_page_month_includes_every_two_tech_date_from_the_list(app):
    """下方二技日程列出的每個日期，都要出現在上方月曆格子裡（同一份資料來源）。"""
    from app.services.admission_schedule import latest_timeline
    skill = latest_timeline("skill_review")
    client = app.test_client()
    login(client)
    for event in skill["events"]:
        month = event["start"].strftime("%Y-%m")
        page = client.get(f"/student/schedule?month={month}").get_data(as_text=True)
        first = page.index('data-schedule-month')
        grid = page[first:page.index('</section>', first)]
        assert f'data-day="{event["start"]:%Y-%m-%d}"' in grid
        # 格子只放前兩筆，其餘點日期後在詳情看得到；兩種方式都算「出現在月曆」
        detail = client.get(f"/student/schedule?month={month}&day={event['start']:%Y-%m-%d}").get_data(as_text=True)
        assert event["name"] in detail[detail.index('data-month-detail'):], event["name"]
    april = client.get("/student/schedule?month=2027-04").get_data(as_text=True)  # 116 學年度
    assert 'class="smonth__chip is-' in april and skill["events"][1]["name"] in april  # 格子直接標名稱


def test_day_click_shows_detail_and_bad_params_fall_back(app):
    from app.services.admission_schedule import latest_timeline
    first = latest_timeline("skill_review")["events"][1]
    client = app.test_client()
    login(client)
    page = client.get(f"/student/schedule?month={first['start']:%Y-%m}&day={first['start']:%Y-%m-%d}").get_data(as_text=True)
    assert 'data-month-detail' in page and f'{first["start"]:%Y/%m/%d}' in page[page.index('data-month-detail'):]
    assert client.get("/student/schedule?month=zzz&day=2026-99-99").status_code == 200


def test_month_nav_and_mobile_markup_present(app):
    client = app.test_client()
    login(client)
    page = client.get("/student/schedule?month=2026-04").get_data(as_text=True)
    assert "month=2026-03" in page and "month=2026-05" in page
    assert "css/student-schedule-month.css" in page


def test_item_state_and_countdown_follow_today():
    # today = 2026/04/10：報名（4/9～4/13）進行中、單日審查（4/20）還沒到、之前的算已過
    model = build(selected=date(2026, 4, 9))
    assert cell(model, date(2026, 4, 9))["items"][0]["state"] == "current"
    assert cell(model, date(2026, 4, 20))["items"][0]["state"] == "upcoming"
    assert model["detail"][0]["countdown"] == "進行中，4/13 結束"
    later = build(selected=date(2026, 4, 20))
    assert later["detail"][0]["countdown"] == "還有 10 天"
    past = schedule_month.build_month(EVENTS, date(2026, 4, 1), selected=date(2026, 4, 9), today=date(2026, 5, 1))
    assert cell(past, date(2026, 4, 9))["items"][0]["state"] == "past"
    assert past["detail"][0]["countdown"] == "已結束"


def test_upcoming_lists_unfinished_events_in_order_and_jumps_current_ones_to_today():
    # today = 2026/04/10：報名（4/9～4/13）進行中排第一、跳到今天那格；過去的不列；最多三筆
    rows = schedule_month.upcoming(EVENTS + [ev("z", "早就結束", datetime(2026, 3, 1, 9, 0))], date(2026, 4, 10))
    assert [r["name"] for r in rows] == ["報名開始", "單日審查", "繳費截止"]
    assert rows[0]["day"] == date(2026, 4, 10) and rows[0]["state"] == "current"
    assert rows[0]["brief"] == "10:00 到 4/13" and rows[1]["brief"] == "10:00"
    assert rows[1]["countdown"] == "還有 10 天"
    assert schedule_month.upcoming(EVENTS, date(2026, 4, 10), limit=1)[0]["name"] == "報名開始"
    assert schedule_month.upcoming(EVENTS, date(2026, 5, 1)) == []


def test_page_puts_upcoming_first_and_keeps_grid_cells_first_with_data_day(app):
    client = app.test_client()
    login(client)
    page = client.get("/student/schedule").get_data(as_text=True)
    month = page[page.index("data-schedule-month"):]
    assert month.index("smonth__next") < month.index("smonth__grid")
    assert "data-print-calendar" in month and 'href="#calendar"' in month  # 列印與同步收在同一個選單
    assert month.index('data-day="') > month.index("smonth__grid")  # 「接下來」不用 data-day，測試與 JS 只認格子


def test_soon_groups_this_week_and_next_week_then_a_few_later():
    # 2026/04/10 是週五：本週到 4/11（六），下週 4/12～4/18
    rows = [ev("now", "進行中的事", datetime(2026, 4, 9, 9, 0), datetime(2026, 4, 11, 17, 0)),
            ev("gone", "本週已過", datetime(2026, 4, 6, 9, 0)),
            ev("n", "下週的事", datetime(2026, 4, 15, 9, 0)),
            ev("l1", "之後一", datetime(2026, 4, 20, 9, 0)), ev("l2", "之後二", datetime(2026, 5, 1, 9, 0)),
            ev("l3", "之後三", datetime(2026, 6, 1, 9, 0)), ev("l4", "之後四", datetime(2026, 7, 1, 9, 0))]
    groups = {g["key"]: g for g in schedule_month.soon(rows, date(2026, 4, 10))}
    assert [r["name"] for r in groups["this"]["rows"]] == ["進行中的事"]
    assert groups["this"]["rows"][0]["day"] == date(2026, 4, 10)  # 進行中的算在今天
    assert [r["name"] for r in groups["next"]["rows"]] == ["下週的事"]
    assert groups["next"]["rows"][0]["countdown"] == "還有 5 天"
    assert [r["name"] for r in groups["later"]["rows"]] == ["之後一", "之後二", "之後三"]
    assert groups["this"]["range"] == "4/5～4/11" and groups["next"]["range"] == "4/12～4/18"


def test_page_has_two_week_list_before_collapsible_month(app):
    client = app.test_client()
    login(client)
    page = client.get("/student/schedule").get_data(as_text=True)
    month = page[page.index("data-schedule-month"):]
    assert month.index("smonth__soon") < month.index("data-month-toggle") < month.index("smonth__grid")
    assert "本週" in month and "下週" in month and "看整月" in month
    assert "is-month-open" not in page
    # 帶了月份、日期或篩選＝使用者正在看月曆，整月先展開
    assert "is-month-open" in client.get("/student/schedule?month=2026-04").get_data(as_text=True)
