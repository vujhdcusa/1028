"""12-02 走查清單第 16 項：行事曆存不了時分開說明原因、回原頁、保留剛填的內容（僅為測試資料）。"""
import pytest

from app.models import StudentCalendarEvent
from app.services import student_calendar
from tests.test_student_calendar_events import app, create, form, login  # noqa: F401


@pytest.mark.parametrize("bad, message", [
    ({"title": " "}, "請填寫行程名稱。"),
    ({"title": "x" * 121}, "行程名稱最多 120 字。"),
    ({"day": "2026-02-30"}, "請選擇有效的開始日期。"),
    ({"category": "zzz"}, "請從選單選擇分類。"),
    ({"end_day": "2026-12-02"}, "不能早於開始日期"),
    ({"end_day": "2027-12-05"}, "最長一年"),
])
def test_each_problem_has_its_own_message(bad, message):
    with pytest.raises(ValueError, match=message):
        student_calendar.fields(form(**bad))


def test_failed_save_returns_to_form_with_values_kept(app):  # noqa: F811
    client = login(app.test_client())
    response = create(client, title="測試行程（僅為測試資料）", day="2026-12-20", end_day="2026-12-10",
                      note="帶筆電")
    assert response.status_code == 302
    assert "/student/schedule" in response.location and "day=2026-12-20" in response.location
    html = client.get(response.location).get_data(as_text=True)
    assert "行程沒有存：" in html and "不能早於開始日期" in html
    assert 'value="測試行程（僅為測試資料）"' in html and 'value="2026-12-10"' in html and "帶筆電" in html
    assert '<details class="smonth__add" id="new-calendar-event" open>' in html
    assert StudentCalendarEvent.query.count() == 0
    # 草稿只帶回一次
    assert "行程沒有存：" not in client.get(response.location).get_data(as_text=True)
