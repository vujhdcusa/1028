"""學校網頁存成的 PDF（12-28 使用者實測：缺曠 PDF 讀不了、獎懲不能用 PDF）。fixtures 是瀏覽器印出來的假資料。"""
import io
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import SchoolAwardRecord, StudentProfile, User
from app.services import attendance_import, screenshot_reader

FIXTURES = Path(__file__).parent / "fixtures"
NUMBER = "111534999"


def content(name):
    return (FIXTURES / f"{name}.pdf").read_bytes()


@pytest.fixture
def client(monkeypatch):
    def no_ocr(*_args, **_kwargs):
        raise AssertionError("有文字的 PDF 不應該看圖辨識")
    monkeypatch.setattr(screenshot_reader, "_recognize", no_ocr)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        user = User(username=NUMBER, display_name="測試學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no=NUMBER, admission_year=111))
        db.session.commit()
        user_id = user.id
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(user_id=user_id, csrf_token="t")
    return client


def upload(client, url, name):
    return client.post(url, data={"file": (io.BytesIO(content(name)), f"{name}.pdf"), "csrf_token": "t"},
                       content_type="multipart/form-data")


@pytest.mark.parametrize("name", ["fake_award_print", "fake_award_broken"])
def test_award_pdf_rows_are_read_from_its_own_text(name):
    pages = screenshot_reader.pdf_page_words(content(name))
    rows, notes = screenshot_reader.read_awards([None] * len(pages), NUMBER, pages)
    assert len(rows) == 48 and notes == []
    assert (rows[1]["date"], rows[1]["name"], rows[1]["count"]) == ("2022/02/08", "小功", 2)
    assert rows[1]["reason"] == "參加校內程式設計競賽榮獲第二名，表現優良，並協助賽後場地復原與器材清點工作（合成資料）"
    assert [row["revoked"] for row in rows if row["revoked"]] == ["已銷過"] * 5


def test_award_pdf_of_another_student_is_refused():
    pages = screenshot_reader.pdf_page_words(content("fake_award_print"))
    with pytest.raises(ValueError, match="學號和目前帳號不一樣"):
        screenshot_reader.read_awards([None] * len(pages), "111534105", pages)


def test_award_pdf_upload_opens_the_review_page(client):
    response = upload(client, "/student/award-records/screenshot", "fake_award_print")
    assert response.status_code == 302 and response.headers["Location"].endswith("/review")
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "擔任班級幹部認真負責（合成資料）" in page


def test_attendance_pdf_covering_all_years_is_split_into_terms(client):
    text = attendance_import.pdf_text(content("fake_attendance_print"))
    rows = attendance_import.totals_by_term(attendance_import.daily_table(text))
    assert [(row["school_year"], row["semester"]) for row in rows] == [(111, 1), (111, 2), (112, 1), (113, 1)]
    assert rows[1]["公假"] == 2   # 和「朝會未到」緊靠的那兩格
    assert attendance_import.printed_total_gaps(text, rows) == []
    page = upload(client, "/student/attendance-records", "fake_attendance_print")
    assert page.status_code == 200 and "不一樣" not in page.get_data(as_text=True)


def test_attendance_pdf_sent_to_the_award_page_goes_to_attendance_review(client):
    page = upload(client, "/student/award-records/screenshot", "fake_attendance_print").get_data(as_text=True)
    assert "/student/attendance-records/confirm" in page
    with client.application.app_context():
        assert SchoolAwardRecord.query.count() == 0


def test_warns_when_daily_rows_do_not_add_up_to_the_printed_total(client, monkeypatch):
    real = attendance_import.pdf_text
    monkeypatch.setattr(attendance_import, "pdf_text", lambda data: re.sub(r"111/12/01.*\n", "", real(data)))
    page = upload(client, "/student/attendance-records", "fake_attendance_print").get_data(as_text=True)
    assert "遲到原檔 1、加總 0" in page
