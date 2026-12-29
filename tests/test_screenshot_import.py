"""缺曠、獎懲截圖上傳（2026-12-17）：本機讀字、長圖切段、重複不加倍、銷過會更新。全部假資料，僅為測試資料。"""
import io

import pytest
from PIL import Image

from app.extensions import db
from app.models import AttendanceSummary, DocumentExtraction, Portfolio, SchoolAwardRecord, User
from app.services import attendance_import, award_record_service, ocr_engines, screenshot_reader
from tests.test_student_records import login, records_app

URL = "/student/attendance-records"


def word(text, left, top, width=None, height=24):
    return {"text": text, "bbox": [left, top, left + (width or 20 * len(text)), top + height], "confidence": 0.95}


def png(size=(1200, 600)):
    stream = io.BytesIO()
    Image.new("RGB", size, "white").save(stream, "PNG")
    return stream.getvalue()


def post_image(client, url, name="shot.png", content=None):
    return client.post(url, data={"file": (io.BytesIO(content or png()), name)}, content_type="multipart/form-data")


@pytest.fixture
def ocr(monkeypatch):
    """把本機辨識換成固定的字塊；state["words"] 放這次要讀到的字。"""
    state = {"words": []}
    monkeypatch.setattr(ocr_engines, "recognize", 
                        lambda image, engine="rapidocr": list(state["words"]) if image.height >= 400 else [])
    monkeypatch.setattr(ocr_engines, "recognize_rapidocr_line", lambda image: None)
    return state


# ---- 長圖切段 ----

def test_long_image_is_read_in_slices_without_losing_or_repeating_lines(monkeypatch):
    lines = [40 + index * 34 for index in range(170)]   # 假的長截圖：每 34 像素一列
    sizes, offset = [], {"top": 0}
    real_crop = Image.Image.crop

    def crop(self, box):
        offset["top"] = box[1]
        return real_crop(self, box)

    def recognize(image, engine="rapidocr"):
        sizes.append(image.height)
        return [word(f"第{i}列", 10, y - offset["top"]) for i, y in enumerate(lines)
                if y >= offset["top"] and y + 24 <= offset["top"] + image.height]

    monkeypatch.setattr(Image.Image, "crop", crop)
    monkeypatch.setattr(ocr_engines, "recognize", recognize)
    words = screenshot_reader.read_words(Image.new("RGB", (1200, 5900), "white"))
    assert max(sizes) <= 2000 and len(sizes) > 1
    assert [w["text"] for w in words] == [f"第{i}列" for i in range(170)]
    assert [w["bbox"][1] for w in words] == lines


@pytest.mark.parametrize("name, content, message", [
    ("a.gif", b"GIF89a", "只接受"), ("a.png", b"MZ\x90", "不符"), ("a.png", b"", "空的"),
])
def test_bad_files_are_rejected_in_chinese(name, content, message):
    with pytest.raises(screenshot_reader.ScreenshotError, match=message):
        screenshot_reader.load_images(name, content)


def test_id_card_is_rejected(ocr):
    ocr["words"] = [word("全民健康保險", 10, 10)]
    with pytest.raises(screenshot_reader.ScreenshotError, match="證件"):
        screenshot_reader.read_awards([Image.new("RGB", (900, 600))], "113534901")


# ---- 缺曠 ----

def attendance_words(truancy="2", term="1141", skip=()):
    words = [word("學年期", 10, 10), word(term, 120, 10), word("至", 220, 10), word(term, 260, 10),
             word("該生本學期應上課1/3總時數為90節，至今缺課總時數為7節", 10, 50)]
    for top, values in ((100, {"曠課": truancy, "事假": "1"}), (260, {"病假": "4"})):
        if top == 260:
            words.append(word("該生實習、調補課及其他請假：", 10, 210))
        words += [word("項目", 10, top), word("合計", 10, top + 40)]
        for index, label in enumerate(attendance_import.ABSENCE_LABELS):
            words.append(word(label, 100 + index * 95, top, 50))
            if (top, label) not in skip:
                words.append(word(values.get(label, "0"), 118 + index * 95, top + 40, 12))
    return words


def test_attendance_screenshot_prefills_both_tables_and_saves_only_after_confirm(tmp_path, ocr):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    ocr["words"] = attendance_words()
    html = post_image(client, URL).get_data(as_text=True)
    for field, value in (("school_year", "114"), ("曠課", "2"), ("事假", "1"), ("病假", "0"),
                         ("exception_病假", "4"), ("應上課 1/3 總時數", "90"), ("至今缺課總時數", "7")):
        assert f'name="{field}" value="{value}"' in html
    assert "data-unread" not in html
    with app.app_context():
        assert AttendanceSummary.query.count() == 0


def test_attendance_unread_cell_is_left_blank_and_named(tmp_path, ocr):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    ocr["words"] = attendance_words(skip={(100, "遲到")})
    html = post_image(client, URL).get_data(as_text=True)
    assert 'name="遲到" value=""' in html and "data-unread" in html and "自己填：遲到。" in html


def test_misread_header_is_placed_by_its_neighbours(ocr):
    """12-17 實測：表頭「曠課」的曠字讀錯，數字有讀到卻放不進去；這格最重要，不能漏。"""
    ocr["words"] = [{**w, "text": w["text"].replace("曠課", "礦課")} for w in attendance_words(truancy="7")]
    row, unread = screenshot_reader.read_attendance(Image.new("RGB", (1200, 600)))
    assert row["曠課"] == "7" and row["事假"] == "1" and unread == []


def test_totals_are_read_when_the_row_title_is_missed(ocr):
    """12-17 真實截圖：「合計」兩個字沒偵測到，數字都有讀到，不能整張擋掉。"""
    ocr["words"] = [w for w in attendance_words(truancy="7") if w["text"] != "合計"]
    row, unread = screenshot_reader.read_attendance(Image.new("RGB", (1200, 600)))
    assert row["曠課"] == "7" and row["事假"] == "1" and unread == []


def test_missing_second_table_is_reported(ocr):
    ocr["words"] = [w for w in attendance_words() if w["bbox"][1] < 260]
    row, unread = screenshot_reader.read_attendance(Image.new("RGB", (1200, 600)))
    assert row["曠課"] == "2" and any("實習、調補課那張表" in item for item in unread)


def test_half_cut_totals_row_is_refused(monkeypatch):
    """12-17 實測：最後一列被切掉一半，28 會讀成 80。"""
    words = attendance_words()
    monkeypatch.setattr(ocr_engines, "recognize", lambda image, engine="rapidocr": list(words))
    bottom = max(w["bbox"][3] for w in words if w["text"] == "合計")
    with pytest.raises(screenshot_reader.ScreenshotError, match="截到一半"):
        screenshot_reader.read_attendance(Image.new("RGB", (1200, int(bottom) + 1)))


def test_screenshot_without_term_asks_student_to_confirm_single_term(tmp_path, ocr):
    client = records_app(tmp_path).test_client()
    login(client)
    ocr["words"] = attendance_words()
    assert "data-single-term" not in post_image(client, URL).get_data(as_text=True)
    ocr["words"] = [w for w in attendance_words() if "學年期" not in w["text"] and w["text"] not in ("1141", "至")]
    assert 'name="single_term" value="1" required' in post_image(client, URL).get_data(as_text=True)


def test_same_term_updates_instead_of_adding_and_needs_confirmation(tmp_path, ocr):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    form = {"school_year": "114", "semester": "1", "曠課": "6"}
    assert client.post(URL + "/confirm", data=form).status_code == 302
    ocr["words"] = attendance_words(truancy="2")
    html = post_image(client, URL).get_data(as_text=True)
    assert 'data-term-change="1141"' in html and "曠課：6 → 2" in html and "舊的截圖" in html

    blocked = client.post(URL + "/confirm", data={**form, "曠課": "2"})
    assert blocked.status_code == 409 and "曠課：6 → 2" in blocked.get_data(as_text=True)
    with app.app_context():
        assert AttendanceSummary.query.one().totals["曠課"] == 6
    assert client.post(URL + "/confirm", data={**form, "曠課": "2", "seen_change": "1141"}).status_code == 302
    with app.app_context():
        assert AttendanceSummary.query.one().totals["曠課"] == 2


def test_wrong_picture_is_explained(tmp_path, ocr):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    ocr["words"] = [word("今天的午餐", 10, 10)]
    response = post_image(client, URL)
    assert response.status_code == 400 and "看起來不是缺曠記錄" in response.get_data(as_text=True)
    response = post_image(client, "/student/award-records/screenshot")
    assert response.status_code == 400 and "看起來不是獎懲記錄" in response.get_data(as_text=True)


# ---- 獎懲 ----

ROWS = [("2025/12/22", "嘉獎", "1", "1141學期參加機器人大賽向前衝獲得佳作", ""),
        ("2025/06/10", "嘉獎", "1", "1132學期JAVA程式語言小老師表現優異", ""),
        ("2025/03/01", "警告", "1", "1132學期上課多次遲到未改善", "")]


def award_words(rows=ROWS, number="113534901", header=True):
    words = [word(t, x, 20) for t, x in (("學號", 10), ("姓名", 130), ("獎懲日期", 200), ("獎懲名稱", 330),
                                         ("獎懲事由", 480), ("銷過", 1000))] if header else []
    for index, (date, name, count, reason, revoked) in enumerate(rows):
        y = 100 + index * 70
        words += [word(number, 10, y, 100), word(date, 200, y, 110), word(name, 330, y), word(count, 430, y, 10),
                  word(reason[:14], 480, y - 15), word(reason[14:], 480, y + 15)]
        if revoked:
            words.append(word(revoked, 1000, y))
    return [w for w in words if w["text"]]


def read(ocr, rows=ROWS, number="113534901", header=True, own="113534901"):
    ocr["words"] = award_words(rows, number, header)
    return screenshot_reader.read_awards([Image.new("RGB", (1200, 800))], own)


@pytest.mark.parametrize("header", [True, False])
def test_award_rows_join_wrapped_reason(ocr, header):
    rows, notes = read(ocr, header=header)
    assert [(r["date"], r["name"], str(r["count"]), r["reason"], r["revoked"]) for r in rows] == ROWS and notes == []


def test_unreadable_row_is_reported_and_does_not_leak_into_neighbours(ocr):
    rows, notes = read(ocr, [ROWS[0], ("看不清", *ROWS[1][1:]), ROWS[2]])
    assert [r["reason"] for r in rows] == [ROWS[0][3], ROWS[2][3]] and "1 列讀不清楚" in notes[0]


def test_other_students_screenshot_is_rejected_but_one_misread_digit_is_only_a_note(ocr):
    with pytest.raises(screenshot_reader.ScreenshotError, match="學號"):
        read(ocr, number="113534999")
    assert "差一個數字" in read(ocr, number="113534907")[1][0]


def setup_awards(tmp_path):
    app = records_app(tmp_path)
    with app.app_context():
        profile = User.query.filter_by(role="student").first().student_profile
        profile.student_no = "113534901"
        db.session.commit()
    client = app.test_client()
    login(client)
    return app, client


def import_shot(client, ocr, rows):
    ocr["words"] = award_words(rows)
    response = post_image(client, "/student/award-records/screenshot")
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    return response.headers["Location"]


def confirm(app, client, location, include=None):
    document_id = int(location.rstrip("/").split("/")[-2])
    with app.app_context():
        draft = DocumentExtraction.query.filter_by(source_document_id=document_id).one().result_json["rows"]
    data = {name: [str(row.get(name) or "") for row in draft]
            for name in ("reason", "category", "school_year", "semester", "detail", "key")}
    data["include"] = [str(i) for i in (range(len(draft)) if include is None else include)]
    return client.post(location.replace("/review", "/confirm"), data=data)


def test_screenshot_never_calls_external_ai(tmp_path, ocr, monkeypatch):
    from app.services import ai_gateway
    monkeypatch.setattr(ai_gateway, "generate_json", lambda *a, **k: pytest.fail("不可以送外部 AI"))
    app, client = setup_awards(tmp_path)
    page = client.get(import_shot(client, ocr, ROWS)).get_data(as_text=True)
    assert ROWS[0][3] in page and "電腦讀的字可能有錯" in page


def test_reupload_with_misread_character_is_unchecked_as_similar(tmp_path, ocr):
    app, client = setup_awards(tmp_path)
    confirm(app, client, import_shot(client, ocr, ROWS))
    misread = [(ROWS[0][0], "嘉獎", "1", ROWS[0][3].replace("衝", "街"), ""), ROWS[1],
               ("2025/12/22", "嘉獎", "1", "1141學期協助圖書館志工服務", "")]
    location = import_shot(client, ocr, misread)
    page = client.get(location).get_data(as_text=True)
    assert page.count('data-known="similar"') == 1 and page.count('data-known="same"') == 1
    assert page.count('name="include"') == 3 and page.count(" checked") == 1
    assert "有 2 筆之前匯入過" in page
    confirm(app, client, location, include=[1, 2])   # 完全相同的就算勾了也不會重複
    with app.app_context():
        assert Portfolio.query.filter_by(source="award_record").count() == 3


def test_student_can_keep_a_similar_row_as_a_different_record(tmp_path, ocr):
    app, client = setup_awards(tmp_path)
    confirm(app, client, import_shot(client, ocr, ROWS[:1]))
    other = [(ROWS[0][0], "嘉獎", "1", ROWS[0][3].replace("衝", "街"), "")]
    confirm(app, client, import_shot(client, ocr, other), include=[0])
    with app.app_context():
        assert Portfolio.query.filter_by(source="award_record").count() == 2


def test_punishment_revoked_later_is_updated_and_old_screenshot_does_not_undo_it(tmp_path, ocr):
    app, client = setup_awards(tmp_path)
    confirm(app, client, import_shot(client, ocr, ROWS))
    revoked = (*ROWS[2][:3], ROWS[2][3].replace("未", "末"), "已銷過")   # 同時讀錯一個字
    location = import_shot(client, ocr, [revoked])
    assert "這次會更新銷過狀態" in client.get(location).get_data(as_text=True)
    confirm(app, client, location)
    confirm(app, client, import_shot(client, ocr, ROWS))
    with app.app_context():
        assert SchoolAwardRecord.query.filter_by(record_type="punishment").one().revoked == "已銷過"


def test_pasted_punishment_revoked_later_is_also_updated(tmp_path):
    app, client = setup_awards(tmp_path)
    for revoked in ("", "已銷過"):
        table = "\t".join(award_record_service.PASTE_HEADER) + "\n" + "\t".join(
            ["113534901", "測試學生", *ROWS[2][:4], revoked])
        location = client.post("/student/award-records/paste", data={"pasted_table": table}).headers["Location"]
        confirm(app, client, location)
    with app.app_context():
        assert SchoolAwardRecord.query.one().revoked == "已銷過"


def test_pasted_rows_with_similar_text_are_still_different_records(tmp_path):
    """貼上的是原文：同一天兩筆只差幾個字，就是兩筆，不能合併。"""
    app, client = setup_awards(tmp_path)
    for times in ("4", "5"):
        table = "\t".join(award_record_service.PASTE_HEADER) + "\n" + "\t".join(
            ["113534901", "測試學生", "2025/06/10", "嘉獎", "1", f"1132學期協助資管科國中社團活動共{times}次", ""])
        location = client.post("/student/award-records/paste", data={"pasted_table": table}).headers["Location"]
        assert "data-known" not in client.get(location).get_data(as_text=True)
        confirm(app, client, location)
    with app.app_context():
        assert Portfolio.query.filter_by(source="award_record").count() == 2
