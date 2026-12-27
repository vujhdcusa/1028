"""12-28 大測試剩下的學生端小瑕疵（S-04、S-08、S-10～S-15）。以下皆僅為測試資料。"""
import pytest

from app.extensions import db
from app.models import Portfolio, StudentTarget
from app.security import validate_upload_filename
from app.services.admission_service import published_programs
from tests.test_autobiography import app, login  # noqa: F401
from tests.test_student_portfolio import login as portfolio_login, portfolio_app

ALLOWED = {"png", "jpg", "pdf"}


# S-04：檔名只有表情符號或只有副檔名，以前被說成「只接受 PNG、JPG 圖片或 PDF 檔」
@pytest.mark.parametrize("raw, expected", [
    ("\U0001F600.png", "未命名.png"),
    (".png", "未命名.png"),
    ("___.PDF", "未命名.PDF"),
    ("成績單 1.png", "成績單_1.png"),      # 正常檔名照舊
])
def test_s04_symbol_only_filename_gets_a_name(raw, expected):
    assert validate_upload_filename(raw, ALLOWED) == expected


@pytest.mark.parametrize("raw", ["\U0001F600.exe", ".exe", "png", "\U0001F600", "../a.png", ""])
def test_s04_still_rejects_wrong_type_and_unsafe_names(raw):
    with pytest.raises(ValueError):
        validate_upload_filename(raw, ALLOWED)


def _own_record(app_, title="測試經歷（僅為測試資料）"):
    with app_.app_context():
        from app.models import User
        owner = User.query.filter_by(username="student").one()
        row = Portfolio(student_id=owner.id, title=title, category="activity")
        db.session.add(row)
        db.session.commit()
        return row.id


def _loaded_at(page):
    return page.split('name="loaded_at" value="', 1)[1].split('"', 1)[0]


# S-10：兩個分頁開同一筆，後存的要先被提醒一次
def test_s10_second_tab_is_warned_before_overwriting(tmp_path):
    app_ = portfolio_app(tmp_path)
    pid = _own_record(app_)
    client = app_.test_client()
    portfolio_login(client)
    stamp = _loaded_at(client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True))
    form = {"category": "activity", "loaded_at": stamp}
    # 分頁 A 先存
    assert client.post(f"/student/portfolio/{pid}/edit", data={**form, "title": "分頁甲改的"}).status_code == 302
    with app_.app_context():  # 把更新時間往後撥，確定和打開時不同（同一毫秒內連存兩次才會一樣）
        from datetime import timedelta
        row = db.session.get(Portfolio, pid)
        row.updated_at = row.updated_at + timedelta(seconds=5)
        db.session.commit()
    # 分頁 B 帶舊的時間來存：不存、留在表單、有提醒、填的字還在
    late = client.post(f"/student/portfolio/{pid}/edit", data={**form, "title": "分頁乙改的"})
    page = late.get_data(as_text=True)
    assert late.status_code == 400 and "在別的分頁或裝置被改過" in page and "分頁乙改的" in page
    with app_.app_context():
        assert db.session.get(Portfolio, pid).title == "分頁甲改的"
    # 回頁的表單已帶最新時間，再按一次就存
    assert client.post(f"/student/portfolio/{pid}/edit",
                       data={**form, "loaded_at": _loaded_at(page), "title": "分頁乙改的"}).status_code == 302
    with app_.app_context():
        assert db.session.get(Portfolio, pid).title == "分頁乙改的"


def test_s10_post_without_stamp_still_saves(tmp_path):
    app_ = portfolio_app(tmp_path)
    pid = _own_record(app_)
    client = app_.test_client()
    portfolio_login(client)
    assert client.post(f"/student/portfolio/{pid}/edit",
                       data={"category": "activity", "title": "沒帶時間照舊存"}).status_code == 302


# S-14：別人的和不存在的回一樣的 404
def test_s14_other_students_record_looks_like_missing(tmp_path):
    app_ = portfolio_app(tmp_path)
    pid = _own_record(app_)
    client = app_.test_client()
    portfolio_login(client, "other")
    for path in (f"/student/portfolio/{pid}/edit", "/student/portfolio/999999/edit"):
        assert client.get(path).status_code == 404
    assert client.post(f"/student/portfolio/{pid}/delete").status_code == 404
    with app_.app_context():
        assert db.session.get(Portfolio, pid).deleted_at is None


# S-13：已經在志願序裡再按一次，那一列不能再寫「已加入志願序」
def test_s13_adding_same_program_twice_says_already_there(app):
    client = login(app)
    with app.app_context():
        first = [program.id for program in published_programs()][0]
    assert client.post("/student/targets?track=twotech", data={"program_id": first}).status_code == 302
    again = client.post("/student/targets?track=twotech", data={"program_id": first})
    location = again.headers["Location"]
    assert again.status_code == 302 and "already=1" in location and f"added={first}" in location
    page = client.get(location.split("#")[0]).get_data(as_text=True)
    assert "已經在志願序裡，沒有重複加入" in page
    assert "已加入志願序。可以繼續加下一個" not in page
    with app.app_context():
        assert StudentTarget.query.filter_by(rule_version_id=first).count() == 1
    # 第一次加的那種網址（沒有 already）照舊寫「已加入志願序」
    assert "已加入志願序。可以繼續加下一個" in client.get(
        location.split("#")[0].replace("already=1", "x=1")).get_data(as_text=True)


# S-15：重現結果不是「勾分析」造成的。網址有空白時是全站的半形欄位檢查先擋：瀏覽器送出（有來源頁）會退回表單並說明；
# 只有程式直接送（沒有來源頁）才是通用 400 頁。沒有空白的壞網址，勾不勾分析都留在表單、同一句說明。這裡把現況釘住。
@pytest.mark.parametrize("extra", [{}, {"analyze": "1"}])
def test_s15_bad_link_stays_on_form_with_same_message(tmp_path, extra):
    app_ = portfolio_app(tmp_path)
    client = app_.test_client()
    portfolio_login(client)
    data = {"category": "works", "title": "測試作品（僅為測試資料）", **extra}
    response = client.post("/student/portfolio", data={**data, "external_url": "notaurl"})
    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "請填寫 500 字以內的有效 http 或 https 網址" in page
    assert 'id="record-form"' in page and "測試作品（僅為測試資料）" in page
    # 有空白的網址、從表單頁送出：退回表單頁，訊息說明是作品連結的問題
    back = client.post("/student/portfolio", data={**data, "external_url": "not a url"},
                       headers={"Referer": "http://localhost/student/portfolio/new?category=works"})
    assert back.status_code == 302 and back.headers["Location"].endswith("/student/portfolio/new?category=works")
    assert "作品連結只能用半形英數字和符號" in client.get(back.headers["Location"]).get_data(as_text=True)
    with app_.app_context():
        assert Portfolio.query.count() == 0


# S-08：實習履歷上傳處說明 Word 與 PDF 檢查的差別
def test_s08_resume_upload_hint_explains_word_and_pdf_checks():
    from pathlib import Path
    text = Path("app/templates/student_internship_resume.html").read_text(encoding="utf-8")
    assert "Word 會檢查內文有沒有你的姓名或學號；PDF 讀不到內文，不檢查" in text
    gap = Path("app/templates/student_gap.html").read_text(encoding="utf-8")
    assert "系統不檢查內文有沒有你的姓名學號，上傳前請確認是自己的這一份" in gap


# S-12：存好後按上一頁回到新增表單，要能提示「已經存好」（記號由清單頁留下，提示預設藏著）
def test_s12_saved_marker_and_hidden_note(tmp_path):
    app_ = portfolio_app(tmp_path)
    pid = _own_record(app_)
    client = app_.test_client()
    portfolio_login(client)
    new_page = client.get("/student/portfolio/new").get_data(as_text=True)
    assert "data-just-saved hidden>剛剛那筆已經存好了" in new_page
    assert "data-just-saved" not in client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)
    marker = 'sessionStorage.setItem("portfolio-just-saved"'
    assert marker in client.get(f"/student/portfolio?added={pid}").get_data(as_text=True)
    assert marker not in client.get("/student/portfolio").get_data(as_text=True)


# S-11：送審過的經歷刻意「可以改、不能刪」（規格 M10）；刪除被擋時畫面要把這件事說清楚
def test_s11_submitted_record_can_be_edited_but_not_deleted(tmp_path, monkeypatch):
    from app.services import review_snapshot_service
    app_ = portfolio_app(tmp_path)
    pid = _own_record(app_)
    client = app_.test_client()
    portfolio_login(client)
    monkeypatch.setattr(review_snapshot_service, "is_submitted", lambda portfolio: True)
    assert client.post(f"/student/portfolio/{pid}/edit",
                       data={"category": "activity", "title": "送審後再改"}).status_code == 302
    page = client.post(f"/student/portfolio/{pid}/delete", follow_redirects=True).get_data(as_text=True)
    assert "不能刪除；如果內容有誤，請修改後再送一次" in page
    with app_.app_context():
        row = db.session.get(Portfolio, pid)
        assert row.title == "送審後再改" and row.deleted_at is None
