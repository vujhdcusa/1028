"""上傳前調整 PDF（12-02 使用者：「成績單能不能在上傳前就調整版面、還有裁切」）。合成 PDF，不用真實成績單。"""
import json
from io import BytesIO

import fitz
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import pdf_edit


def make_pdf(pages=1, width=400, height=600):
    doc = fitz.open()
    for index in range(pages):
        page = doc.new_page(width=width, height=height)
        page.insert_text((40, 60), f"PAGE {index + 1} test only", fontsize=18)
    data = doc.tobytes()
    doc.close()
    return data


def test_render_pages_returns_one_preview_per_page():
    pages = pdf_edit.render_pages(make_pdf(3))
    assert len(pages) == 3
    assert all(page["src"].startswith("data:image/png;base64,") and page["w"] > page["h"] * 0.5 for page in pages)


def test_apply_turns_and_crops_in_shown_orientation():
    out = pdf_edit.apply(make_pdf(1, 400, 600), [{"turn": 90, "crop": {"x": 0, "y": 0, "w": 0.5, "h": 1}}])
    page = fitz.open(stream=out, filetype="pdf")[0]
    assert page.rotation == 90
    # 轉 90 度後看到 600 寬 × 400 高，裁左半 → 300 × 400
    assert round(page.rect.width) == 300 and round(page.rect.height) == 400


def test_apply_without_changes_keeps_page_size():
    out = pdf_edit.apply(make_pdf(2), [{"turn": 0}, {"turn": 0}])
    doc = fitz.open(stream=out, filetype="pdf")
    assert doc.page_count == 2 and round(doc[0].rect.width) == 400 and doc[0].rotation == 0


@pytest.mark.parametrize("edits, message", [
    ([{"turn": 45}], "90 度"),
    ([{"turn": 0}, {"turn": 0}], "頁數對不上"),
    ([{"turn": 0, "crop": {"x": 0.9, "y": 0, "w": 0.5, "h": 1}}], "超出頁面"),
    ([{"turn": 0, "crop": {"x": "a"}}], "格式不對"),
    ("not a list", "頁數對不上"),
])
def test_bad_edits_are_rejected_with_chinese_message(edits, message):
    with pytest.raises(pdf_edit.PdfEditError, match=message):
        pdf_edit.apply(make_pdf(1), edits)


def test_not_pdf_and_too_many_pages_are_rejected():
    with pytest.raises(pdf_edit.PdfEditError, match="不是 PDF"):
        pdf_edit.render_pages(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    with pytest.raises(pdf_edit.PdfEditError, match="上限"):
        pdf_edit.render_pages(make_pdf(pdf_edit.MAX_PAGES + 1))


def _client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        user = User(username="111534999", display_name="合成學生", role="student")
        user.set_password("Garden2026walk")
        db.session.add(user)
        db.session.commit()
    return app.test_client()


def test_routes_need_login_and_return_pages_and_pdf():
    client = _client()
    anonymous = client.post("/upload/pdf-pages", data={"file": (BytesIO(make_pdf()), "a.pdf")})
    assert anonymous.status_code == 401
    client.post("/login", data={"username": "111534999", "password": "Garden2026walk"})
    pages = client.post("/upload/pdf-pages", data={"file": (BytesIO(make_pdf(2)), "a.pdf")})
    assert pages.status_code == 200 and len(pages.get_json()["pages"]) == 2
    edits = json.dumps([{"turn": 270, "crop": {"x": 0, "y": 0, "w": 1, "h": 1}}, {"turn": 0}])
    out = client.post("/upload/pdf-apply", data={"file": (BytesIO(make_pdf(2)), "a.pdf"), "edits": edits})
    assert out.status_code == 200 and out.mimetype == "application/pdf"
    assert fitz.open(stream=out.data, filetype="pdf")[0].rotation == 270
    wrong = client.post("/upload/pdf-pages", data={"file": (BytesIO(b"MZ" + b"0" * 64), "a.pdf")})
    assert wrong.status_code == 400 and "副檔名" in wrong.get_json()["error"]
    image = client.post("/upload/pdf-pages", data={"file": (BytesIO(b"\x89PNG\r\n\x1a\n"), "a.png")})
    assert image.status_code == 400 and "只有 PDF" in image.get_json()["error"]
