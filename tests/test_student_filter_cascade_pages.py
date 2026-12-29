"""12-02 篩選連動：學生搜尋頁的類型、經歷表單換類別清掉舊範本句子（示範帳號，僅為測試資料）。"""
import html
from pathlib import Path

from app.extensions import db
from tests.test_deep_test_1201_fixes import _demo_app


def test_search_kind_with_zero_results_explains_and_hides_empty_kinds():
    from app.models import User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = User.query.filter_by(username="113534901").one().id
        page = html.unescape(client.get("/student/search", query_string={"q": "行事曆", "kind": "證照"}).get_data(as_text=True))
        assert "「行事曆」在「證照」裡沒有結果" in page and "改看全部類型" in page
        assert "證照<small data-kind-count>（0）</small>" in page            # 目前選的類型保留
        assert "成績<small data-kind-count>" not in page                     # 其他 0 筆的類型不列
        assert "功能<small data-kind-count>（" in page
        # 不帶類型時照舊全部列出
        results = client.get("/student/search?q=行事曆&format=json").get_json()["results"]
        assert any(kind == "功能" for kind, _t, _l in results)


def test_record_form_clears_previous_category_preset_when_category_changes():
    text = (Path(__file__).resolve().parents[1] / "app" / "templates" / "partials" / "record_fields.html").read_text(encoding="utf-8")
    assert "data-preset-note" in text and "clearOldPreset();\n    apply(e.target.value);" in text


def test_calendar_with_all_categories_unchecked_explains_why_empty():
    from app.models import User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = User.query.filter_by(username="113534901").one().id
        page = client.get("/student/schedule?filtered=1&month=2026-08").get_data(as_text=True)
        assert "分類全部取消勾選了" in page and "全部顯示" in page


def test_review_status_filter_disables_zero_count_buttons():
    text = (Path(__file__).resolve().parents[1] / "app" / "templates" / "student_targets.html").read_text(encoding="utf-8")
    assert '{% if not review_status.counts[key] %} disabled title="目前沒有這一類，點了會是空的"{% endif %}' in text
