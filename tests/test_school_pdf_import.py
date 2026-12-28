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


# ---------- 12-28 使用者：「要確定能上傳圖片或 PDF」「要做防呆」 ----------

def scan_pdf():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(out, "PDF")
    return out.getvalue()


def send(client, url, name, data):
    return client.post(url, data={"file": (io.BytesIO(data), name), "csrf_token": "t"}, content_type="multipart/form-data")


def box(text, left, top, right, height=20):
    return {"text": text, "bbox": [left, top, right, top + height]}


def test_award_screenshot_with_centred_header_keeps_short_reasons(monkeypatch):
    """實測：「獎懲事由」表頭置中、事由靠左，短的事由會整列不見（12 列只讀到 5 列）。"""
    from PIL import Image
    words = [box("獎懲事由", 694, 74, 770), box("銷過", 1074, 77, 1116)]
    for index, reason in enumerate(["擔任班級幹部認真負責", "協助科內招生活動", "上課使用手機經勸導"]):
        top = 130 + index * 52
        words += [box(NUMBER, 26, top, 115), box(f"2022/0{index + 1}/01嘉獎", 189, top, 327), box("1", 357, top, 373),
                  box(reason, 399, top, 620)]
    monkeypatch.setattr(screenshot_reader, "_recognize", lambda image: words)
    rows, notes = screenshot_reader.read_awards([Image.new("RGB", (1180, 400))], NUMBER)
    assert [row["reason"] for row in rows] == ["擔任班級幹部認真負責", "協助科內招生活動", "上課使用手機經勸導"]
    assert notes == []


def attendance_boxes(number=""):
    words = [box("缺曠記錄查詢", 20, 5, 200), box("學年期1131至1131", 20, 35, 260)]
    if number:
        words.append(box(f"學號：{number}", 300, 35, 520))
    words += [box("項目", 20, 100, 60), box("合計", 20, 140, 60)]
    for index, label in enumerate(attendance_import.ABSENCE_LABELS):
        words += [box(label, 100 + index * 60, 100, 140 + index * 60), box(str(index), 110 + index * 60, 140, 125 + index * 60)]
    return words


def test_scanned_attendance_pdf_is_read_as_a_picture(client, monkeypatch):
    monkeypatch.setattr(screenshot_reader, "_recognize", lambda image: attendance_boxes())
    page = send(client, "/student/attendance-records", "scan.pdf", scan_pdf())
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "核對缺曠合計" in text and 'value="113"' in text
    assert "data-owner-note" in text   # 學校的缺曠頁沒有印學號，要請學生自己確認


def test_attendance_of_another_student_is_refused(client, monkeypatch):
    monkeypatch.setattr(screenshot_reader, "_recognize", lambda image: attendance_boxes("111534105"))
    page = send(client, "/student/attendance-records", "scan.pdf", scan_pdf())
    assert page.status_code == 400 and "學號和目前帳號不一樣" in page.get_data(as_text=True)


def test_award_pdf_on_the_attendance_page_says_where_to_go(client):
    page = upload(client, "/student/attendance-records", "fake_award_print")
    assert page.status_code == 400 and "這份看起來是獎懲記錄" in page.get_data(as_text=True)


@pytest.mark.parametrize("url", ["/student/attendance-records", "/student/award-records/screenshot"])
@pytest.mark.parametrize("name,data,message", [
    ("a.pdf", b"", "檔案是空的"), ("a.png", b"", "檔案是空的"), ("a.pdf", b"hello", "副檔名"), ("a.png", b"hello", "副檔名"),
    ("a.docx", b"PK", "只接受 PNG、JPG 或 PDF"), ("a.pdf", b"%PDF-1.4 broken", "PDF 無法讀取")])
def test_bad_files_get_a_plain_reason_on_both_pages(client, url, name, data, message):
    page = send(client, url, name, data)
    assert page.status_code == 400 and message in page.get_data(as_text=True)


def test_two_terms_in_one_scan_are_refused_instead_of_mixed(client, monkeypatch):
    """12-28 審查：兩頁不同學期的掃描 PDF，會變成「第 1 頁的學期配第 2 頁的數字」。"""
    first = attendance_boxes()
    second = [{**word, "text": word["text"].replace("1131", "1132"),
               "bbox": [word["bbox"][0], word["bbox"][1] + 300, word["bbox"][2], word["bbox"][3] + 300]} for word in attendance_boxes()]
    monkeypatch.setattr(screenshot_reader, "_recognize", lambda image: first + second)
    page = send(client, "/student/attendance-records", "scan.pdf", scan_pdf())
    assert page.status_code == 400 and "一個學期傳一份" in page.get_data(as_text=True)


def test_student_number_under_its_header_is_checked():
    with pytest.raises(screenshot_reader.ScreenshotError):
        screenshot_reader.attendance_owner_notes("學號 姓名 班級\n111534105 王小明 資五忠", "111534999")
    assert "差一個數字" in screenshot_reader.attendance_owner_notes("學號：111534989", "111534999", from_image=True)[0]
