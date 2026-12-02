"""12-02 使用者：「開始日期是明天、結束日期是昨天，怎麼能選？請設防呆」。資料僅為合成資料。"""
import pathlib
import re

ROOT = pathlib.Path("app/templates")


def test_every_end_date_field_is_tied_to_its_start():
    # 有起訖的表單：結束欄位都要標 data-range-start，畫面當下就擋（js/date-range-guard.js）
    pairs = {"admin_ai_runs.html": ("end", "start"), "admin_announcement_form.html": ("event_end", "event_start"),
             "partials/transfer_plan_form.html": ("apply_end", "apply_start"),
             "student_internship_resume.html": ("period_end", "period_start")}
    for name, (end, start) in pairs.items():
        html = (ROOT / name).read_text(encoding="utf-8")
        assert re.search(r'name="%s"[^>]*data-range-start="%s"' % (end, start), html), name
    assert 'name="exam_date" type="date" data-range-start="apply_end"' in (ROOT / "partials/transfer_plan_form.html").read_text(encoding="utf-8")
    assert "js/date-range-guard.js" in (ROOT / "base.html").read_text(encoding="utf-8")


def test_calendar_form_clears_or_flags_reversed_range_right_away():
    js = pathlib.Path("app/static/js/schedule-month.js").read_text(encoding="utf-8")
    assert "已清掉" in js and "data-range-note" in js and 'event.type === "change"' in js
    guard = pathlib.Path("app/static/js/date-range-guard.js").read_text(encoding="utf-8")
    assert "setCustomValidity" in guard and "end.required ? start.value" in guard
