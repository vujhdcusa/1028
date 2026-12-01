"""12-02 走查清單第 23 項：搜「行事曆」「密碼」「小助手」要找得到功能（示範帳號，僅為測試資料）。"""
from app.extensions import db
from tests.test_deep_test_1201_fixes import _demo_app


def test_search_finds_calendar_password_and_assistant():
    from app.models import User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = User.query.filter_by(username="113534901").one().id
        expected = {"行事曆": "/student/schedule", "密碼": "/account/password", "小助手": "#ask-assistant"}
        for word, href in expected.items():
            results = client.get(f"/student/search?q={word}&format=json").get_json()["results"]
            assert any(kind == "功能" and link == href for kind, _title, link in results), (word, results)
        page = client.get("/student/search?q=小助手").get_data(as_text=True)
        assert 'href="#ask-assistant"' in page and "student-search-assistant.js" in page
