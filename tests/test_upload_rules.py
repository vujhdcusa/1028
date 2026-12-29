"""上傳防呆規定（docs/05_交接與專案管理/上傳防呆規定_2026-12-01.md）的把關測試。

系統裡每一個收檔案的路由都登記在下面。新增上傳點時這個測試會失敗，
提醒你先照規定加上檢查（副檔名、空檔、內容相符、大小、文件判斷），再把它登記進來。
"""
import re
from pathlib import Path

ROUTES = Path(__file__).resolve().parents[1] / "app" / "routes"

# 檔名 → 這個檔裡收檔案的地方有幾處（2026-12-01 盤點）
REGISTERED = {
    "admin.py": 1,  # 12-27 科章上傳隨電子獎狀拿掉
    "admin_batch_ai.py": 1,
    "admin_curriculum_edit.py": 1,  # 12-17 修業科目表 PDF（只讀文字、不存檔）
    "admin_schools.py": 1,
    "admin_upkeep.py": 1,  # 12-17 年度資料檔（.json，檢查欄位後存成新版本）
    "attendance.py": 1,
    "award.py": 2,  # 12-17 加獎懲截圖（本機辨識）
    "forms.py": 2,
    "main.py": 1,
    "package_upload.py": 1,  # 12-28 學生上傳自己改好的備審（只收 Word，檢查沿用 internship_uploads.save）
    "pdf_edit.py": 1,  # 12-02 上傳前調整 PDF（只在記憶體處理、不存檔）
    "student.py": 8,  # 12-20 加學校 Word 表的照片（只放進當次下載，不存）
    "word_template.py": 1,  # 12-20 學校的 Word 空白表（.docx，做成範本，核准才給學生用）
}


def test_every_upload_point_is_registered():
    found = {}
    for path in sorted(ROUTES.glob("*.py")):
        count = len(re.findall(r"request\.files", path.read_text(encoding="utf-8")))
        if count:
            found[path.name] = count
    assert found == REGISTERED, (
        "收檔案的地方和登記的不一樣。新增或移除上傳點時，請先照《上傳防呆規定_2026-12-01.md》檢查，"
        "再更新 tests/test_upload_rules.py 的 REGISTERED 與規定文件裡的表格。"
    )


def test_image_with_another_image_extension_is_accepted():
    """12-01 實測：WebP 內容、副檔名 .png 的圖（手機另存常見）要能上傳；不是圖片的內容照樣擋。"""
    import pytest
    from app.services import input_guard
    webp = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"0" * 16
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 16
    input_guard.check_file_content("scan.png", webp)
    input_guard.check_file_content("scan.png", jpeg)
    input_guard.check_file_content("scan.jpg", b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.png", b"MZ\x90\x00" + b"0" * 16)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.pdf", webp)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.png", b"RIFF\x10\x00\x00\x00WAVEfmt " + b"0" * 16)


def test_credentials_can_be_uploaded_several_at_once(tmp_path):
    """12-02 使用者「可以增加上傳多張證照嗎？」：證照 OCR 一次選多張，每張各自成為一份待確認的文件。僅為測試資料。"""
    import io
    from app.extensions import db
    from app.models import SourceDocument
    from tests.test_cloud_storage_routes import login, make_app, png_bytes
    app = make_app(tmp_path)
    client = login(app)
    response = client.post("/student/learning-profile/documents", data={
        "document_type": "credential", "credential_upload_mode": "ocr",
        "file": [(io.BytesIO(png_bytes()), f"證照{i}.png") for i in range(3)]}, content_type="multipart/form-data")
    assert response.status_code == 302 and response.headers["Location"].endswith("/student/learning-profile/credentials")
    with app.app_context():
        docs = SourceDocument.query.filter_by(document_type="credential").order_by(SourceDocument.id).all()
        assert [doc.display_name for doc in docs] == ["證照0.png", "證照1.png", "證照2.png"]
    page = client.get("/student/learning-profile/upload?type=credential").get_data(as_text=True)
    assert "一次上傳多張證照" in page and "multiple" in page


def test_credential_batch_rejects_whole_batch_when_one_file_is_bad(tmp_path):
    """有一張不合格（內容和副檔名不符）就整批不存，並說是哪一張；成績單不能一次多份；超過 10 張也擋。"""
    import io
    from app.models import SourceDocument
    from tests.test_cloud_storage_routes import login, make_app, png_bytes
    app = make_app(tmp_path)
    client = login(app)
    bad = client.post("/student/learning-profile/documents", data={
        "document_type": "credential", "credential_upload_mode": "ocr",
        "file": [(io.BytesIO(png_bytes()), "好的.png"), (io.BytesIO(b"MZ not a pdf"), "壞的.pdf")]},
        content_type="multipart/form-data")
    assert bad.status_code == 400 and "壞的.pdf" in bad.get_data(as_text=True)
    many = client.post("/student/learning-profile/documents", data={
        "document_type": "credential", "credential_upload_mode": "ocr",
        "file": [(io.BytesIO(b"x"), f"{i}.png") for i in range(11)]}, content_type="multipart/form-data")
    assert many.status_code == 400 and "一次最多上傳 10 張" in many.get_data(as_text=True)
    transcript = client.post("/student/learning-profile/documents", data={
        "document_type": "transcript",
        "file": [(io.BytesIO(png_bytes()), "a.png"), (io.BytesIO(png_bytes()), "b.png")]}, content_type="multipart/form-data")
    assert transcript.status_code == 400 and "一次只能上傳一份" in transcript.get_data(as_text=True)
    with app.app_context():
        assert SourceDocument.query.count() == 0


def test_credential_single_and_batch_are_tabs_not_below_the_fold(tmp_path):
    """12-02 使用者：多張上傳不要放在捲軸底下，改成頂端「單張｜一次多張」切換；網址 ?batch=1 或多張出錯回頁時停在多張。"""
    import io
    import re
    from tests.test_cloud_storage_routes import login, make_app, png_bytes

    def hidden(html, name):
        tag = re.search(r'<section[^>]*data-upload-panel="%s"[^>]*>' % name, html).group(0)
        return tag.rstrip(">").endswith(" hidden")

    client = login(make_app(tmp_path))
    page = client.get("/student/learning-profile/upload?type=credential").get_data(as_text=True)
    assert page.index("data-upload-switch") < page.index('data-upload-panel="single"')
    assert not hidden(page, "single") and hidden(page, "batch")
    batch = client.get("/student/learning-profile/upload?type=credential&batch=1").get_data(as_text=True)
    assert hidden(batch, "single") and not hidden(batch, "batch")
    bad = client.post("/student/learning-profile/documents", data={
        "document_type": "credential", "credential_upload_mode": "ocr", "upload_batch": "1",
        "file": [(io.BytesIO(png_bytes()), "a.png"), (io.BytesIO(b"MZ"), "b.pdf")]}, content_type="multipart/form-data")
    assert hidden(bad.get_data(as_text=True), "single")
    assert "role=\"tablist\" aria-label=\"上傳方式\"" not in client.get("/student/learning-profile/upload?type=transcript").get_data(as_text=True)
