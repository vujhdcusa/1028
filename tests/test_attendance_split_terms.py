"""缺曠：貼多個學期（多年）的逐日明細，依日期分學期、算出每學期合計，核對後一次存（11-29 使用者「照提案做」）。

上學期 8/1～1/31、下學期 2/1～7/31；只存學期合計，不存逐日明細。明細日期都是測試用假資料。
"""
from app.models import AttendanceSummary
from app.services import attendance_import
from tests.test_student_records import login, records_app

URL = "/student/attendance-records"
MULTI = ("日期\t朝會\t一\t二\t三\n"
         "113/09/04\t\t\t病假\t\n"
         "114/01/10\t朝會未到\t曠課\t曠課\t\n"
         "115/03/03\t\t遲到\t\t事假\n")


def test_term_of_dates():
    from datetime import date
    assert attendance_import.term_of(date(2024, 9, 4)) == (113, 1)
    assert attendance_import.term_of(date(2025, 1, 10)) == (113, 1)
    assert attendance_import.term_of(date(2025, 2, 1)) == (113, 2)
    assert attendance_import.term_of(date(2025, 7, 31)) == (113, 2)
    assert attendance_import.term_of(date(2025, 8, 1)) == (114, 1)


def test_totals_by_term_counts_each_period():
    daily = attendance_import.daily_table(MULTI)
    rows = attendance_import.totals_by_term(daily)
    assert rows == [
        {"school_year": 113, "semester": 1, "病假": 1, "曠課": 2},
        {"school_year": 114, "semester": 2, "遲到": 1, "事假": 1},
    ]


def test_multi_year_detail_becomes_one_form_row_per_term(tmp_path):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    html = client.post(URL, data={"pasted_table": MULTI}).get_data(as_text=True)
    assert "/student/attendance-records/confirm" in html
    assert "由逐日明細依日期分學期算出" in html
    assert html.count('name="school_year"') == 2
    assert 'name="school_year" value="113"' in html and 'name="school_year" value="114"' in html
    assert "明細日期相隔至少一年" not in html


def test_confirm_saves_every_term_totals_only(tmp_path):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    form = {"school_year": ["113", "114"], "semester": ["1", "2"],
            "病假": ["1", ""], "曠課": ["2", ""], "遲到": ["", "1"], "事假": ["", "1"]}
    assert client.post(URL + "/confirm", data=form).status_code == 302
    with app.app_context():
        saved = {(s.school_year, s.semester): s.totals for s in AttendanceSummary.query.all()}
    assert saved == {(113, 1): {"病假": 1, "曠課": 2}, (114, 2): {"遲到": 1, "事假": 1}}
    assert "113/09/04" not in client.get(URL).get_data(as_text=True)


def test_invalid_date_still_only_preview(tmp_path):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    html = client.post(URL, data={"pasted_table": MULTI + "114/02/30\t\t病假\t\t\n"}).get_data(as_text=True)
    assert "/student/attendance-records/confirm" not in html
    assert "日期無效" in html
