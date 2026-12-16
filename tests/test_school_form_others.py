"""線上填北商表 B 與其他學校的表。空白表用測試裡自己畫的假表，不連網；資料都是合成資料。"""
from io import BytesIO
from unicodedata import normalize

import pymupdf
import pytest
from docx import Document

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, StudentSchoolForm
from app.services import package_zip, school_form_fields as fields, school_form_store
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_school_form_online import ANSWERS, app, blank, ids, login  # noqa: F401（app 是 fixture）

URL = "https://www.example.edu.tw/form.pdf"


def blank_b():
    """和學校 Word 原檔同樣的結構：_ 之間的字畫底線，就是學校留的空格。"""
    def put(paragraph, line):
        for index, part in enumerate(line.split("_")):
            if part:
                paragraph.add_run(part).underline = True if index % 2 else None
    document = Document()
    for line in ("表 B", "申請者姓名：_     _", "就讀學校：_     _；科別：_     _", "專題/作業/作品集名稱：_     _"):
        put(document.add_paragraph(), line)
    table = document.add_table(rows=8, cols=4)
    for number, row in enumerate(table.rows):
        if 1 <= number <= 6:
            row.cells[0].text = str(number)
            row.cells[1].paragraphs[0].text = "申請者" if number == 1 else "組員"
            put(row.cells[1].add_paragraph(), "_     _")
            put(row.cells[3].paragraphs[0], "_     _%")
    table.rows[7].cells[3].text = "總計:100%"
    document.add_paragraph("申請者親筆簽名：______")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def blank_page(note="", lines=12):
    """學校的自傳表：姓名、身分證字號、兩個勾選框、一排橫線。"""
    document = pymupdf.open()
    page = document.new_page()
    text = lambda x, y, words: page.insert_text((x, y), words, fontname="china-t", fontsize=12)  # noqa: E731
    text(220, 60, "測試科技大學 自傳")
    if note:
        text(60, 80, note)
    for x in (60, 140, 300, 400, 540):
        page.draw_line((x, 100), (x, 130))
    for y in (100, 130):
        page.draw_line((60, y), (540, y))
    text(80, 120, "姓名")
    text(310, 120, "身分證字號")
    for n in range(lines + 1):
        page.draw_line((60, 180 + n * 28), (540, 180 + n * 28))
    return document.tobytes()


@pytest.fixture()
def other(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: ("pdf", blank_page()))
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="999001").one()
        program.required_form_rows = [AdmissionRequiredForm(label="自傳", download_url=URL, form_pages="1"),
                                      AdmissionRequiredForm(label="推薦函", download_url=URL, form_pages="1")]
        db.session.commit()
        school_form_store.save(116, URL, "1", blank_page())
        return f"/student/targets/{program.id}/school-forms/"


def fields_of(content, label="自傳"):
    detected = fields.detect(content, label)
    return detected, {field["kind"]: field for field in detected["fields"]}


def text_of(content):
    with pymupdf.open(stream=content) as document:
        # 標楷體有些字（例如「行」）兩個編碼共用一個字形，從 PDF 讀出來會是另一個編碼，看起來一樣；比對前先統一
        return [normalize("NFKC", "".join(page.get_text().split())) for page in document]


# ── 表 B ──
def form_b(**extra):
    return {"copy_1_title": "失物招領網站", "copy_1_1_work": "資料庫設計", "copy_1_1_share": "60",
            "copy_1_2_name": "合成組員", "copy_1_2_work": "畫面設計", "copy_1_2_share": "40%", **extra}


@pytest.fixture()
def b_url(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: ("docx", blank_b() if "貢獻" in item["label"] else blank()))
    return f"/student/targets/{ids(app)[0]}/school-forms/2/fill"


def test_form_b_writes_into_the_school_word_file(app, b_url):  # noqa: F811
    client = login(app)
    document = Document(BytesIO(client.post(b_url, data=form_b(go="download")).data))
    assert [p.text for p in document.paragraphs][1:4] == ["申請者姓名：合成903", "就讀學校：康寧大學；科別：資訊管理科", "專題/作業/作品集名稱：失物招領網站"]
    rows = [[cell.text for cell in row.cells] for row in document.tables[0].rows]
    assert rows[1] == ["1", "申請者\n合成903", "資料庫設計", "60%"] and rows[2] == ["2", "組員\n合成組員", "畫面設計", "40%"]
    assert rows[3][2] == "" and document.paragraphs[-1].text == "申請者親筆簽名：______"
    assert "合成組員" in client.get(b_url).get_data(as_text=True)
    assert "合成組員" not in login(app, "111534904").get(b_url).get_data(as_text=True)


def test_two_team_results_make_two_copies(app, b_url):  # noqa: F811
    data = form_b(copy_2_title="校園地圖", copy_2_1_work="測試", copy_2_1_share="100", go="download")
    document = Document(BytesIO(login(app).post(b_url, data=data).data))
    assert len(document.tables) == 2 and document.tables[1].rows[1].cells[2].text == "測試"
    second = [p for p in document.paragraphs if p.paragraph_format.page_break_before]
    assert len(second) == 1 and second[0].text == "表 B"


def test_form_b_takes_team_titles_from_form_a_and_guesses_nothing_else(app, b_url):  # noqa: F811
    client = login(app)
    client.post(b_url.replace("/2/", "/1/"), data={**ANSWERS, "project_1_title": "失物招領網站", "project_1_done_by": "team"})
    page = client.get(b_url).get_data(as_text=True)
    assert 'name="copy_1_title" value="失物招領網站"' in page and 'name="copy_1_1_share" value=""' in page


@pytest.mark.parametrize("bad, reason", [({"copy_1_1_work": "字" * 101}, "工作內容"), ({"copy_1_1_share": "一半"}, "貢獻度"), ({"copy_1_1_share": "101"}, "貢獻度")])
def test_form_b_keeps_the_school_limits(app, b_url, bad, reason):  # noqa: F811
    response = login(app).post(b_url, data=form_b(**bad))
    assert response.status_code == 400 and reason in response.get_data(as_text=True)
    with app.app_context():
        assert StudentSchoolForm.query.count() == 0


# ── 其他學校：自動找空格 ──
def test_finds_blanks_but_never_the_id_number():
    detected, kinds = fields_of(blank_page())
    assert not detected["reason"] and kinds["rows"]["y1"] - kinds["rows"]["y0"] > 300
    assert "姓名" in [field["label"] for field in detected["fields"]]
    assert all(field["x0"] < 390 for field in detected["fields"])       # 身分證字號右邊那一格不開放


@pytest.mark.parametrize("label, note", [("自傳", "本表請親筆書寫"), ("推薦證明書", "")])
def test_handwritten_or_recommender_forms_are_closed(label, note):
    assert fields_of(blank_page(note), label)[0]["reason"]


def test_writing_keeps_the_school_page_and_adds_pages_for_long_text():
    content = blank_page()
    detected, kinds = fields_of(content)
    short = text_of(fields.write(content, detected, {kinds["rows"]["id"]: "第一段。\n第二段。"}))
    assert len(short) == 1 and "測試科技大學自傳" in short[0] and "第一段。第二段。" in short[0]
    long = text_of(fields.write(content, detected, {kinds["rows"]["id"]: "\n".join(f"第{n}行" for n in range(20))}))
    assert len(long) == 2 and "第12行" in long[0] and "第13行" not in long[0] and "第19行" in long[1] and "測試科技大學自傳" in long[1]


def test_one_page_rule_blocks_text_that_does_not_fit():
    detected, kinds = fields_of(blank_page("本表限1頁"))
    assert detected["one_page"] and fields.overflow(detected, {kinds["rows"]["id"]: "字\n" * 20})
    assert not fields.overflow(detected, {kinds["rows"]["id"]: "字\n" * 5})


def test_other_school_form_saves_downloads_and_stays_private(app, other):  # noqa: F811
    client, name = login(app), fields_of(blank_page())[1]["rows"]["id"]
    page = client.get(other + "1/fill").get_data(as_text=True)
    assert "合成903" in page and client.get(other + "1/page/0.png").data.startswith(b"\x89PNG")
    response = client.post(other + "1/fill", data={name: "我做了失物招領網站。", "go": "download"})
    assert response.data.startswith(b"%PDF") and "我做了失物招領網站。" in text_of(response.data)[0]
    assert "我做了失物招領網站。" in client.get(other + "1/fill").get_data(as_text=True)
    assert "我做了失物招領網站。" not in login(app, "111534904").get(other + "1/fill").get_data(as_text=True)


def test_recommendation_letter_has_no_online_form(app, other):  # noqa: F811
    client = login(app)
    assert client.get(other + "2/fill").status_code == 404 and client.get(other + "2/page/0.png").status_code == 404
    page = client.get(other.split("/school-forms")[0]).get_data(as_text=True)
    assert other + "1/fill" in page and other + "2/fill" not in page


@pytest.mark.parametrize("width", [375, 1280])
def test_browser_tells_when_the_text_needs_another_page(app, other, browser, width):  # noqa: F811
    with open_page(browser, login(app), other + "1/fill", width=width, height=800) as page:
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.fill("textarea[data-gap]", "第一段")
        assert "格填了" in page.inner_text("[data-sf-left]") and page.inner_text("[data-sf-saved]") == "還沒儲存"
        page.fill("textarea[data-gap]", "一行\n" * 20)
        assert "加頁" in page.inner_text("[data-sf-left]")


def test_small_boxes_do_not_cover_each_other_on_a_phone(app, other, browser):  # noqa: F811
    """共用樣式規定手機輸入格至少 44 點高，高科大「年　月」那種小格子會疊住隔壁（12-16 實測）。"""
    with open_page(browser, login(app), other + "1/fill", has_touch=True, is_mobile=True) as page:
        boxes = page.evaluate("""() => [...document.querySelectorAll('input.sp-field')].map(e => [e.getBoundingClientRect().height,
          parseFloat(getComputedStyle(e).getPropertyValue('--h')) * e.closest('.sp-page').getBoundingClientRect().width / parseFloat(getComputedStyle(e.closest('.sp-page')).getPropertyValue('--pw'))])""")
        assert boxes and all(abs(real - paper) < 1.5 for real, paper in boxes)
