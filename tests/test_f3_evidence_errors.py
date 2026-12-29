"""12-02 走查清單第 24 項：作品證據連結錯誤或沒選檔，回原頁說明原因、保留剛填的連結（僅為測試資料）。"""
from app.models import Portfolio, PortfolioEvidence
from tests.test_student_records import login, records_app


def _record(client, app, category="works"):
    client.post("/student/portfolio", data={"title": "測試作品（僅為測試資料）", "category": category})
    with app.app_context():
        return Portfolio.query.order_by(Portfolio.id.desc()).first().id


def test_bad_link_returns_to_links_with_message_and_values(tmp_path):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _record(client, app)
    response = client.post(f"/student/portfolio/{record_id}/evidence",
                           data={"external_url": "github.com/test", "link_name": "我的程式"})
    assert response.status_code == 302
    assert response.location.endswith(f"/student/portfolio/{record_id}/edit#project-links-title")
    html = client.get(response.location).get_data(as_text=True)
    assert "連結沒有加入" in html and "https://" in html
    assert 'value="github.com/test"' in html
    assert 'name="link_name"' not in html  # 12-02 使用者：作品連結只要網址，不再問連結名稱
    with app.app_context():
        assert PortfolioEvidence.query.count() == 0


def test_missing_file_is_explained_in_chinese(tmp_path):
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    record_id = _record(client, app, "activity")
    response = client.post(f"/student/portfolio/{record_id}/evidence", data={}, content_type="multipart/form-data")
    assert response.status_code == 302
    html = client.get(response.location).get_data(as_text=True)
    assert "file is required" not in html and "沒有收到檔案或網址" in html
