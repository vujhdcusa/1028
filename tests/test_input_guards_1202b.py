"""12-02 使用者：「這個怎麼可以打中文」「請用相關問題去檢查其他部分」——欄位只收該收的字元。僅為測試資料。"""
import pytest

from app.services import internship_resume_draft as drafts


@pytest.mark.parametrize("phone, ok", [
    ("0912-345-678", True), ("(02) 2345-6789 #12", True), ("+886 912345678", True), ("", True),
    ("我的電話", False), ("0912三四五", False), ("12-3", False), ("abc1234567", False),
])
def test_resume_phone_only_digits_and_phone_symbols(phone, ok):
    if ok:
        drafts.check_phone({"phone": phone})
    else:
        with pytest.raises(ValueError, match="連絡電話"):
            drafts.check_phone({"phone": phone})


def test_certificate_verify_code_format_is_explained():
    from app import create_app
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        from app.extensions import db
        db.create_all()
    client = app.test_client()
    bad = client.get("/verify?code=我我燦").get_data(as_text=True)
    assert "8 個英文字母和數字" in bad
    missing = client.get("/verify?code=ABCD2345").get_data(as_text=True)
    assert "查無這個驗證碼" in missing


def test_get_logout_shows_chinese_page_not_english_405():
    from app import create_app
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        from app.extensions import db
        db.create_all()
    res = app.test_client().get("/logout")
    body = res.get_data(as_text=True)
    assert res.status_code == 405 and "這個網址不能直接打開" in body and "Method Not Allowed" not in body


def test_dark_contrast_stylesheet_is_loaded_last():
    from pathlib import Path
    base = (Path(__file__).resolve().parents[1] / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    assert base.index("css/contrast-dark.css") > base.index("css/apple-mobile.css")
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "contrast-dark.css").read_text(encoding="utf-8")
    assert all(line.startswith(("html[data-theme=\"dark\"]", " ", "/*", "}", "   ")) or not line.strip() for line in css.splitlines())


def test_teacher_suggestion_list_is_not_folded_into_question_mark():
    """12-02 使用者截圖：導師自傳頁「建議修改」只剩「第 1 段」和「?」，建議內容被收進問號。"""
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "app" / "templates" / "teacher_autobiography_edit.html").read_text(encoding="utf-8")
    start = html.index("建議修改</strong>")
    assert "data-no-tip" in html[html.rindex("<div", 0, start - 200):start]


def test_staff_topbar_uses_same_transparent_style_as_student():
    """12-02 使用者：導師端頂端列要和學生端一樣用透明的方式顯示（不受「透明效果」設定變成實心）。"""
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "staff-topbar-fade.css").read_text(encoding="utf-8")
    assert 'html[data-staff-ui]:not([data-layout="v3"]) .topbar::before' in css
