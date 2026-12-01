"""12-02 走查清單第 17 項：學年選「還不確定」的資料也要上首頁桌面、算進筆數（僅為測試資料）。"""
from app import create_app
from app.services.journey_home import UNSORTED_LABEL, desk_sheets, table_pieces
from app.services.journey_service import CATEGORY_KEYS, GRADE_LABELS


def _journey(unsorted_items):
    years = [{"grade": g, "label": GRADE_LABELS[g], "categories": {k: [] for k in CATEGORY_KEYS}, "count": 0}
             for g in GRADE_LABELS]
    years[0]["categories"][CATEGORY_KEYS[-1]].append({"id": "portfolio-1", "title": "已分年級的活動"})
    unsorted = {k: [] for k in CATEGORY_KEYS}
    unsorted[CATEGORY_KEYS[-1]].extend(unsorted_items)
    return {"years": years, "unsorted": unsorted}


def test_unsorted_records_are_on_the_desk_and_counted():
    pieces = table_pieces(_journey([{"id": "portfolio-2", "title": "測試活動（僅為測試資料）"}]))["pieces"]
    titles = {piece["title"]: piece["grade_label"] for piece in pieces}
    assert titles["測試活動（僅為測試資料）"] == UNSORTED_LABEL
    with create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True}).test_request_context():
        desk = desk_sheets(pieces)  # 紙上的連結要用 url_for
    assert desk["count"] == 2
    assert any(sheet["title"] == "測試活動（僅為測試資料）" and sheet["phone"] for sheet in desk["sheets"])
