"""首頁資料清單（11-26 指導老師：資料多時不能一張一張點開；使用者：字印在紙上太醜，改成下方清單）。僅為測試資料。"""
from tests.test_grade_share_rules import _grade
from tests.test_internship_resume_draft import app, login  # noqa: F401


def test_dashboard_lists_desk_items_below_the_desk(app):
    _grade(app, 4)
    page = login(app, "stu").get("/student/dashboard").get_data(as_text=True)
    assert "data-desk-list" in page and "列出桌上的" in page
    listing = page.split("data-desk-list", 1)[1].split("</details>", 1)[0]
    assert "校內程式競賽佳作" in listing and "desk-list__kind" in listing
    assert "dsheet__face" in page and "dsheet__title" in page  # 紙上手寫分類與標題（11-26 第三版）
