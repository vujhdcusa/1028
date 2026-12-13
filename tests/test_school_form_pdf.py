"""把學生資料填進簡章裡的 PDF 空白表（2026-12-12 指導老師：學校有附件格式，就要用它的格式）。

空白表是這裡自己畫的，學校、學生皆僅為測試資料。
"""
import pymupdf

from app.services import school_form_pdf, school_form_store
from app.services.school_form_pdf import fill_pdf

VALUES = {"name": "測試學生", "school": "康寧大學", "department": "資訊管理科", "target": "資訊管理系",
          "club": ["資訊社社長", "系學會"], "language": [], "work": [], "special": ["專題競賽佳作"], "project": []}


def _pdf(draw):
    document = pymupdf.open()
    page = document.new_page()
    text = lambda x, y, value: page.insert_text((x, y), value, fontname="china-t", fontsize=11)   # noqa: E731
    draw(page, text)
    return document.tobytes()


def _table(page, text):
    for x0, y0, x1, y1 in ((50, 50, 130, 80), (130, 50, 300, 80), (300, 50, 380, 80), (380, 50, 540, 80),
                           (50, 80, 130, 200), (130, 80, 540, 200)):
        page.draw_rect(pymupdf.Rect(x0, y0, x1, y1))
    text(60, 70, "姓名")
    text(305, 70, "身分證字號")
    text(60, 140, "社團參與")
    for index in range(3):
        text(135, 100 + index * 30, f"{index + 1}.")


def _words(content, page=0):
    return pymupdf.open(stream=content)[page].get_text("words")


def test_student_data_goes_into_the_right_cells_and_unknown_cells_stay_blank():
    blank = _pdf(_table)
    words = _words(fill_pdf(blank, VALUES))
    at = {word[4]: (word[0], word[1]) for word in words}

    assert 130 < at["測試學生"][0] < 300 and 50 < at["測試學生"][1] < 80
    assert at["資訊社社長"][1] < at["系學會"][1] < 160 and at["系學會"][0] > 135
    assert not [w for w in words if 380 < w[0] < 540 and 50 < w[1] < 80]       # 身分證字號不代填
    assert {w[4] for w in _words(blank)} <= {w[4] for w in words}              # 學校印的字都還在


def test_autobiography_follows_the_ruled_lines_and_continues_on_the_same_form():
    def ruled(page, text):
        text(60, 40, "考生姓名：")
        page.draw_line((118, 43), (220, 43))
        page.draw_rect(pymupdf.Rect(50, 60, 540, 260))
        for index in range(1, 10):
            page.draw_line((50, 60 + index * 20), (540, 60 + index * 20))

    result = fill_pdf(_pdf(ruled), VALUES, "自傳內容測試。" * 120)
    document = pymupdf.open(stream=result)
    tops = sorted({round(w[3]) for w in _words(result) if w[1] > 60})

    assert len(document) == 2 and len(tops) == 10                  # 一格一行；寫不下用同一張表加頁
    assert all("測試學生" in page.get_text() for page in document)
    assert "".join(page.get_text() for page in document).replace("\n", "").count("自傳內容測試") >= 100


def test_a_form_without_recognizable_blanks_is_left_alone():
    assert fill_pdf(_pdf(lambda page, text: text(60, 60, "招生日程表")), VALUES) is None


def test_stored_blank_forms_of_different_years_do_not_overwrite_each_other(tmp_path):
    from flask import Flask
    app = Flask(__name__)
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    with app.app_context():
        school_form_store.save(115, "https://a.edu.tw/f.pdf#page=3", "3", b"old")
        school_form_store.save(116, "https://a.edu.tw/f.pdf", "3", b"new")
        assert school_form_store.load(115, "https://a.edu.tw/f.pdf", "3") == b"old"
        assert school_form_store.load(117, "https://a.edu.tw/f.pdf", "3") is None
    assert school_form_pdf.MAX_PAGES >= 2
