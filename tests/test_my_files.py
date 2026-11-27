"""B27：上傳佐證後說清楚放到哪、「我的檔案」總覽、小助手找檔案直接指路。資料僅為測試資料。"""
import io

from app.extensions import db
from app.models import Portfolio, User
from app.services.assistant_agent_service import is_file_question, navigation_links
from tests.test_cloud_storage_routes import FakeDriveClient, login, make_app, png_bytes, upload_transcript


def make_portfolio(app, username="student_syn", title="合成經歷", category="activity"):
    with app.app_context():
        student = User.query.filter_by(username=username).one()
        portfolio = Portfolio(student_id=student.id, title=title, category=category)
        db.session.add(portfolio)
        db.session.commit()
        return portfolio.id


def post_evidence(client, portfolio_id, **extra):
    return client.post(f"/student/portfolio/{portfolio_id}/evidence",
                       data={"file": (io.BytesIO(png_bytes()), "photo.png"), **extra},
                       content_type="multipart/form-data")


def test_card_drop_stays_on_list_and_highlights_the_card(tmp_path):
    app = make_app(tmp_path)
    portfolio_id = make_portfolio(app)
    client = login(app)

    response = post_evidence(client, portfolio_id, return_to="list")

    assert response.status_code == 302
    assert f"/student/portfolio?added={portfolio_id}#record-{portfolio_id}" in response.headers["Location"]
    page = client.get(f"/student/portfolio?added={portfolio_id}").get_data(as_text=True)
    assert "已把「photo.png」加到「合成經歷」的佐證" in page
    assert f'is-just-added" id="record-{portfolio_id}"' in page


def test_edit_page_upload_jumps_to_evidence_section_with_message(tmp_path):
    app = make_app(tmp_path)
    portfolio_id = make_portfolio(app)
    client = login(app)

    response = post_evidence(client, portfolio_id)

    assert response.headers["Location"].endswith(f"/student/portfolio/{portfolio_id}/edit#evidence-title")
    page = client.get(f"/student/portfolio/{portfolio_id}/edit").get_data(as_text=True)
    assert "已把「photo.png」加到「合成經歷」的佐證" in page


def test_my_files_lists_documents_and_evidence_with_location(tmp_path):
    app = make_app(tmp_path)
    mine = make_portfolio(app)
    others = make_portfolio(app, "other_syn", "別人的經歷")
    client = login(app)
    upload_transcript(client)
    post_evidence(client, mine)
    post_evidence(login(app, "other_syn"), others)

    page = client.get("/student/files").get_data(as_text=True)

    assert "transcript.png" in page and "成績單" in page
    assert "photo.png" in page and "合成經歷" in page
    assert "別人的經歷" not in page
    assert "本系統的伺服器" in page
    assert "這筆經歷確認後才會放進備審" in page
    assert 'href="/student/files"' in page  # 「我的資料」分頁有「我的檔案」


def test_my_files_shows_drive_location(tmp_path):
    app = make_app(tmp_path, FakeDriveClient())
    portfolio_id = make_portfolio(app)
    client = login(app)
    post_evidence(client, portfolio_id)

    assert "學校的 Google 雲端硬碟" in client.get("/student/files").get_data(as_text=True)


def test_assistant_points_file_questions_to_my_files(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    assert is_file_question("我剛剛上傳的成績單在哪裡？")
    assert not is_file_question("畢業門檻要幾張證照？")
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        links = navigation_links(student, "我剛剛上傳的成績單在哪裡？")
    assert links[0] == {"label": "前往我的檔案", "url": "/student/files"}

    reply = client.post("/assistant/ask", data={"message": "我剛剛上傳的成績單在哪裡？"}).get_json()
    assert "我的資料 → 我的檔案" in reply["answer"]
    assert "重補修" not in reply["answer"]


def test_r1_my_files_tables_use_stack_class_for_mobile(tmp_path):
    """R1：我的檔案兩個表格要有手機直排專用類別，操作格不能擠成一直欄。"""
    app = make_app(tmp_path)
    mine = make_portfolio(app)
    client = login(app)
    upload_transcript(client)
    post_evidence(client, mine)

    page = client.get("/student/files").get_data(as_text=True)

    assert page.count("sv2-table--stack") == 2
    css = open("app/static/css/student-v2/ocr.css", encoding="utf-8").read()
    assert ".sv2-table.sv2-table--stack" in css and "grid-template-columns: minmax(0, 1fr)" in css


def test_a3_card_drop_on_internship_and_coursework_returns_to_their_own_list(tmp_path):
    """走查 A3：實習、學習檔案的清單卡片上傳佐證後，回到各自的分類清單並捲到那一筆。"""
    app = make_app(tmp_path)
    internship_id = make_portfolio(app, title="合成實習", category="internship")
    coursework_id = make_portfolio(app, title="合成學習檔案", category="coursework")
    client = login(app)
    for portfolio_id, category in ((internship_id, "internship"), (coursework_id, "coursework")):
        location = post_evidence(client, portfolio_id, return_to="list", list_category=category).headers["Location"]
        assert f"category={category}" in location and location.endswith(f"#record-{portfolio_id}")


def test_c7_card_drop_from_all_list_returns_to_all_list(tmp_path):
    """走查 C7：從「全部」清單（沒有 list_category）拖檔案進實習卡片，回到原本的全部清單；分類清單頁的卡片表單要帶 list_category。"""
    app = make_app(tmp_path)
    internship_id = make_portfolio(app, title="合成實習", category="internship")
    client = login(app)
    location = post_evidence(client, internship_id, return_to="list").headers["Location"]
    assert "category=" not in location and location.endswith(f"#record-{internship_id}")
    page = client.get("/student/portfolio?category=internship").get_data(as_text=True)
    assert 'name="list_category" value="internship"' in page
