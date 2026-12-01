"""備審簡歷表的證照：等級高的先列、多的註明「另有 N 項」（2026-12-01 備審下載實測發現）。假資料，僅為測試資料。"""
from app.services import package_service


def test_credentials_prefer_higher_level_and_keep_order_within_level():
    items = [{"title": "電腦軟體應用丙級", "detail": "丙級"}, {"title": "電腦硬體裝修丙級", "detail": "丙級"},
             {"title": "會計事務丙級", "detail": "丙級"}, {"title": "網頁設計乙級", "detail": "乙級"},
             {"title": "資料庫應用乙級", "detail": "乙級"}, {"title": "ITS Python", "detail": ""}]
    picked = [item["title"] for item in package_service._resume_pick("credentials", items)]
    assert picked[:3] == ["網頁設計乙級", "資料庫應用乙級", "電腦軟體應用丙級"]
    assert picked[-1] == "ITS Python"


def test_other_sections_keep_their_order():
    items = [{"title": "B"}, {"title": "A"}]
    assert package_service._resume_pick("competitions", items) == items
