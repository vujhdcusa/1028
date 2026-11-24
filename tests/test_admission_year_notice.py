"""學生端校系清單上方的學年度提示：依資料自動組句，不寫死年份。僅為測試資料。"""
from datetime import date
from types import SimpleNamespace as P

from app.services.admission_year_notice import year_notice


def _p(year, note="", checked=None):
    return P(admission_year=year, source_note=note, checked_at=checked)


def test_single_year_shows_year_and_date():
    text = year_notice([_p(207, checked=date(2030, 1, 2)), _p(207, checked=date(2030, 1, 5))])
    assert "207 學年度" in text and "2030-01-05" in text and "更新" in text


def test_mixed_years_listed_separately_and_date_from_note():
    text = year_notice([
        _p(208, "208學年度二技技優保送及甄審入學招生簡章第6頁（2031-03-04核對）"),
        _p(207, "207學年度其他管道簡章", checked=date(2030, 12, 1)),
    ])
    assert "208 學年度（查詢日期 2031-03-04）" in text and "207 學年度（查詢日期 2030-12-01）" in text
    assert text.index("208") < text.index("207")


def test_missing_year_falls_back():
    assert "依各校最新公告簡章" in year_notice([])
    assert "依各校最新公告簡章" in year_notice([_p(None)])


from tests.test_matching_page import _login, site  # noqa: E402,F401  既有登入輔助與假資料


def test_pages_show_notice_with_data_year(site):
    client = _login(site)
    for url in ("/student/targets", "/student/matching"):
        html = client.get(url).get_data(as_text=True)
        assert "data-year-notice" in html
        assert "116 學年度" in html  # 假資料是 116，不是寫死的年份
    for url in ("/student/targets?track=transfer", "/student/matching?track=transfer"):
        html = client.get(url).get_data(as_text=True)
        assert "data-year-notice" in html and "依各校最新公告簡章" in html  # 沒有插大資料時退回
