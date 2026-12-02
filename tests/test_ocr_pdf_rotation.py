"""12-02 使用者回報（組員在公開站上傳成績單 PDF）的修正測試；檔案都是程式產生的合成檔，僅為測試資料。

1. 辨識失敗時學生看到白話，不出現套件、模型檔等給工程師看的字。
2. PDF、圖片在確認頁可以整份向左／向右轉 90°，存下方向；重新辨識用這個方向讀。
3. 手機掃描 App 把頁面尺寸寫成像素數的 PDF（以前「PDF 頁面過大」整份拒收）改成自動縮小倍率後照常辨識。

真實成績單的慢測試要設環境變數 RUN_REAL_OCR=1 才跑（RapidOCR 實際辨識，一份約數十秒）。
"""
import io
import os
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

from app.extensions import db
from app.models import AuditLog, SourceDocument
from app.services import ocr_engines, ocr_pipeline, ocr_queue
from test_learning_profile_confirmation import learning_profile_app, login

TECHNICAL = "RapidOCR 文字辨識失敗。請確認 rapidocr、onnxruntime 套件與 instance/ocr-models 模型檔。"


def _marked_image(width=60, height=40):
    """左上角塗紅的圖，用來分辨轉的方向（僅為測試資料）。"""
    image = Image.new("RGB", (width, height), "white")
    for x in range(10):
        for y in range(10):
            image.putpixel((x, y), (255, 0, 0))
    return image


def _pdf_bytes(image, resolution=72.0):
    stream = io.BytesIO()
    image.save(stream, format="PDF", resolution=resolution)
    return stream.getvalue()


# ---------- 1. 白話錯誤訊息 ----------

def test_engine_failure_message_is_plain_for_students(monkeypatch):
    def broken():
        raise OSError("onnxruntime DLL load failed")
    logged = []
    monkeypatch.setattr(ocr_engines, "_rapidocr_engine", broken)
    monkeypatch.setattr(ocr_engines._log, "exception", lambda message, *args: logged.append(message))
    with pytest.raises(RuntimeError) as error:
        ocr_engines._recognize_rapidocr(Image.new("RGB", (10, 10)))
    message = str(error.value)
    assert message == ocr_engines.OCR_ENGINE_UNAVAILABLE
    for word in ("onnxruntime", "rapidocr", "RapidOCR", "instance/", "模型檔", "套件"):
        assert word not in message
    assert "手動輸入" in message
    # 技術細節留在伺服器紀錄
    assert any("onnxruntime" in message for message in logged)


def test_old_technical_message_is_shown_plain():
    assert ocr_queue.student_error(TECHNICAL) == ocr_engines.OCR_ENGINE_UNAVAILABLE
    assert ocr_queue.shown_error(TECHNICAL) == ocr_engines.OCR_ENGINE_UNAVAILABLE
    assert ocr_queue.shown_error(None) is None
    # 本來就白話的中文原因照舊
    assert ocr_queue.student_error("PDF 須為 1–10 頁，請分批上傳。") == "PDF 須為 1–10 頁，請分批上傳。"


def test_review_page_hides_stored_technical_message(tmp_path):
    app, document_id = learning_profile_app(tmp_path)
    with app.app_context():
        document = db.session.get(SourceDocument, document_id)
        Path(document.file_path).write_bytes(_pdf_bytes(_marked_image()))
        document.status = "analysis_failed"
        document.extraction.status = "failed"
        document.extraction.error_message = TECHNICAL
        db.session.commit()
    client = app.test_client()
    login(client)
    page = client.get(f"/student/learning-profile/documents/{document_id}/review").get_data(as_text=True)
    assert "onnxruntime" not in page
    assert "系統的文字辨識暫時有問題" in page
    status = client.get(f"/student/learning-profile/documents/{document_id}/status").get_json()
    assert "onnxruntime" not in status["error"]


# ---------- 3. 頁面過大 ----------

def test_phone_scan_pdf_with_pixel_sized_pages_is_shrunk_not_rejected(tmp_path):
    # 1500×1500 點的頁面：照 300 DPI 換算約 3900 萬像素，以前會丟「PDF 頁面過大」
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf_bytes(_marked_image(1500, 1500)))
    pages = list(ocr_pipeline.load_document_pages(path))
    assert len(pages) == 1
    width, height = pages[0].size
    assert width * height <= ocr_pipeline.MAX_PAGE_PIXELS
    assert max(width, height) == 3508  # 和 A4 用 300 DPI 轉圖一樣（實測這樣讀得最好）


def test_huge_photo_is_shrunk_not_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr_pipeline, "MAX_PAGE_PIXELS", 1000)
    path = tmp_path / "photo.png"
    _marked_image(100, 50).save(path)
    page = next(iter(ocr_pipeline.load_document_pages(path)))
    assert page.width * page.height <= 1000
    assert page.width > page.height


def test_too_large_page_explains_steps(tmp_path):
    app, _ = learning_profile_app(tmp_path)
    app.config["MAX_CONTENT_LENGTH"] = 1024
    client = app.test_client()
    login(client)
    response = client.post("/student/learning-profile/documents", data={
        "document_type": "transcript", "file": (io.BytesIO(b"%PDF-" + b"0" * 4096), "big.pdf")},
        content_type="multipart/form-data")
    assert response.status_code == 413
    page = response.get_data(as_text=True)
    assert "畫質選「中」" in page and "一次只選一個檔案" in page


# ---------- 2. 轉向 ----------

def test_load_pages_rotates_clockwise(tmp_path):
    path = tmp_path / "page.png"
    _marked_image(60, 40).save(path)
    right = next(iter(ocr_pipeline.load_document_pages(path, rotation=90)))
    assert right.size == (40, 60)
    assert right.getpixel((35, 2)) == (255, 0, 0)  # 左上角順時針轉到右上角
    with ocr_pipeline.use_input_rotation(270):
        pages = ocr_pipeline.load_document_pages(path)
    left = next(iter(pages))  # 方向在建立時就讀好，離開 with 才開始讀也一樣
    assert left.size == (40, 60)
    assert left.getpixel((2, 57)) == (255, 0, 0)  # 左上角逆時針轉到左下角
    assert ocr_pipeline.normalize_rotation(-90) == 270
    assert ocr_pipeline.normalize_rotation(45) == 0


@pytest.fixture
def pdf_document(tmp_path):
    app, document_id = learning_profile_app(tmp_path)
    app.config["DOCUMENT_ANALYSIS_PROVIDER"] = "fake"
    with app.app_context():
        document = db.session.get(SourceDocument, document_id)
        Path(document.file_path).write_bytes(_pdf_bytes(_marked_image(300, 200)))
        db.session.commit()
    client = app.test_client()
    login(client)
    return app, client, document_id


def test_rotation_is_saved_and_turns_back(pdf_document):
    app, client, doc_id = pdf_document
    url = f"/student/learning-profile/documents/{doc_id}/rotation"
    response = client.post(url, data={"turn": "right"}, headers={"Accept": "application/json"})
    assert response.status_code == 200
    assert response.get_json()["rotation"] == 90
    assert client.post(url, data={"turn": "left"}, headers={"Accept": "application/json"}).get_json()["rotation"] == 0
    assert client.post(url, data={"turn": "left"}, headers={"Accept": "application/json"}).get_json()["rotation"] == 270
    # 沒有 JavaScript 時送表單，回到確認頁
    assert client.post(url, data={"turn": "right"}).status_code == 302
    with app.app_context():
        document = db.session.get(SourceDocument, doc_id)
        assert document.page_rotation == 0
        assert AuditLog.query.filter_by(action="learning_profile.document_rotate").count() == 4
        # 縮圖照轉好的方向重做（原本 300×200 橫的）
        with Image.open(ocr_queue.preview_path(document.file_path)) as preview:
            assert preview.width > preview.height


def test_rotation_rejects_bad_turn_pending_and_other_student(pdf_document):
    app, client, doc_id = pdf_document
    url = f"/student/learning-profile/documents/{doc_id}/rotation"
    assert client.post(url, data={"turn": "up"}, headers={"Accept": "application/json"}).status_code == 400
    with app.app_context():
        db.session.get(SourceDocument, doc_id).status = "queued"
        db.session.commit()
    assert client.post(url, data={"turn": "right"}, headers={"Accept": "application/json"}).status_code == 409
    other = app.test_client()
    login(other, "other_student")
    assert other.post(url, data={"turn": "right"}).status_code == 403


def test_view_shows_rotated_pdf_and_image(pdf_document, tmp_path):
    app, client, doc_id = pdf_document
    client.post(f"/student/learning-profile/documents/{doc_id}/rotation", data={"turn": "right"})
    response = client.get(f"/student/learning-profile/documents/{doc_id}/view")
    assert response.mimetype == "application/pdf"
    pdf = pdfium.PdfDocument(response.get_data())
    assert pdf[0].get_rotation() == 90
    pdf.close()
    with app.app_context():
        document = db.session.get(SourceDocument, doc_id)
        image_path = tmp_path / "card.png"
        _marked_image(60, 40).save(image_path)
        document.display_name, document.file_path = "card.png", str(image_path)
        db.session.commit()
    response = client.get(f"/student/learning-profile/documents/{doc_id}/view")
    assert response.mimetype == "image/png"
    assert Image.open(io.BytesIO(response.get_data())).size == (40, 60)


def test_review_page_has_rotate_buttons_and_reanalyze_hint(pdf_document):
    app, client, doc_id = pdf_document
    page = client.get(f"/student/learning-profile/documents/{doc_id}/review").get_data(as_text=True)
    assert "向左轉 90°" in page and "向右轉 90°" in page
    assert "source-rotate.js" in page
    client.post(f"/student/learning-profile/documents/{doc_id}/rotation", data={"turn": "right"})
    page = client.get(f"/student/learning-profile/documents/{doc_id}/review").get_data(as_text=True)
    assert "已轉 90°" in page
    assert 'data-used-rotation="0">' in page  # 方向和辨識當時不同：顯示「用這個方向重新辨識」


def test_reanalyze_uses_student_rotation(pdf_document, monkeypatch):
    app, client, doc_id = pdf_document
    seen = []

    def fake_analyze(document_type, path, provider):
        seen.append(ocr_pipeline._input_rotation.get())
        return {"courses": [{"course_name": "測試課", "credits": 2, "score": 80, "source_page": 1,
                             "source_bbox": [0, 0, 20, 20], "source_rotation": 0}], "credentials": []}
    monkeypatch.setattr("app.routes.student.analyze_document", fake_analyze)
    client.post(f"/student/learning-profile/documents/{doc_id}/rotation", data={"turn": "left"})
    response = client.post(f"/student/learning-profile/documents/{doc_id}/reanalyze")
    assert response.status_code == 302
    assert seen == [270]
    with app.app_context():
        assert db.session.get(SourceDocument, doc_id).extraction.result_json["input_rotation"] == 270
    # 原圖裁切照辨識當時的方向：轉過的頁面是 200 寬 300 高，裁切範圍在裡面
    crop = client.get(f"/student/learning-profile/documents/{doc_id}/courses/0/source")
    assert crop.status_code == 200
    page = client.get(f"/student/learning-profile/documents/{doc_id}/review").get_data(as_text=True)
    assert 'data-used-rotation="270" hidden' in page


def test_background_queue_uses_student_rotation(pdf_document, monkeypatch):
    app, client, doc_id = pdf_document
    seen = []

    def fake_analyze(document_type, path, provider, ocr_engine=None):
        seen.append(ocr_pipeline._input_rotation.get())
        return {"courses": [], "credentials": []}
    monkeypatch.setattr(ocr_queue, "analyze_document", fake_analyze)
    with app.app_context():
        document = db.session.get(SourceDocument, doc_id)
        document.page_rotation = 90
        document.status = "queued"
        db.session.commit()
    ocr_queue.run_job(app, doc_id)
    assert seen == [90]
    with app.app_context():
        assert db.session.get(SourceDocument, doc_id).extraction.result_json["input_rotation"] == 90


# ---------- 真實成績單（慢，可選） ----------

REAL_TRANSCRIPT = Path(r"D:\democase\ai\docs\OCR測試資料\1~3年級成績單11410.pdf")


@pytest.mark.skipif(os.getenv("RUN_REAL_OCR") != "1" or not REAL_TRANSCRIPT.is_file(),
                    reason="真實 RapidOCR 辨識很慢：設 RUN_REAL_OCR=1 才跑")
def test_real_transcript_rotated_pdf_reads_same_courses(tmp_path):
    from app import create_app
    from app.services.document_analysis_service import analyze_document

    # 把真實成績單轉成「整份被轉 90° 的 PDF」（只改頁面方向，原檔不動）
    pdf = pdfium.PdfDocument(str(REAL_TRANSCRIPT))
    for index in range(len(pdf)):
        pdf[index].set_rotation(90)
    rotated = tmp_path / "rotated.pdf"
    pdf.save(str(rotated))
    pdf.close()
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        upright = len(analyze_document("transcript", REAL_TRANSCRIPT, "rapidocr")["courses"])
        with ocr_pipeline.use_input_rotation(270):  # 學生按「向左轉」轉回正向
            turned = len(analyze_document("transcript", rotated, "rapidocr")["courses"])
    print(f"正向 {upright} 門；轉 90° 後由學生轉回 {turned} 門")
    assert upright >= 80
    assert turned == upright


def _fake_words_by_angle(counts):
    """假的讀字：依呼叫順序（0、270、90、180 度）回傳幾個有把握的字串。僅為測試資料。"""
    order = iter(counts)

    def recognize(image, engine="rapidocr"):
        return [{"text": "康寧學", "confidence": .95, "bbox": [0, 0, 1, 1]}] * next(order)
    return recognize


def test_text_rotation_turns_sideways_transcript_when_clearly_better(monkeypatch):
    """12-02 公開站實測：橫躺的低解析度成績單找不到表格框線，改用讀字判斷方向。依序試 0、270、90、180 度。"""
    image = Image.new("RGB", (600, 900), "white")
    monkeypatch.setattr(ocr_engines, "recognize", _fake_words_by_angle([41, 30, 86, 22]))
    assert ocr_pipeline.best_text_rotation(image, "rapidocr") == 90
    # 差不多（沒有多 50% 且多 15 個）就維持原方向，不亂轉
    monkeypatch.setattr(ocr_engines, "recognize", _fake_words_by_angle([40, 30, 50, 22]))
    assert ocr_pipeline.best_text_rotation(image, "rapidocr") == 0
    # 低把握的字不算
    monkeypatch.setattr(ocr_engines, "recognize", lambda image, engine="rapidocr": [{"text": "亂", "confidence": .3, "bbox": [0, 0, 1, 1]}] * 99)
    assert ocr_pipeline.best_text_rotation(image, "rapidocr") == 0


def test_upload_page_resolution_hint_uses_server_thresholds():
    """A：上傳前量照片大小的門檻要和確認頁的警告一樣（app/services/upload_quality.py）。"""
    from app.services import upload_quality
    text = (Path(__file__).resolve().parents[1] / "app" / "templates" / "learning_profile_upload.html").read_text(encoding="utf-8")
    assert f'data-min-long-side="{upload_quality.TRANSCRIPT_MIN_LONG_SIDE}"' in text
    assert f'data-recommended-long-side="{upload_quality.TRANSCRIPT_RECOMMENDED_LONG_SIDE}"' in text


def _faint_transcript_grid():
    """五個學年欄的成績單框線，線是淡灰色（低解析度照片糊掉的樣子）。僅為測試資料。"""
    from PIL import ImageDraw
    image = Image.new("RGB", (1000, 700), "white")
    draw = ImageDraw.Draw(image)
    for panel in range(5):
        left = 20 + panel * 190
        edges = [left, left + 20, left + 110, *[left + 110 + 18 * k for k in range(1, 5)]]
        for x in edges:
            draw.line([(x, 100), (x, 650)], fill=(205, 205, 205))
        for y in (100, 130, 600, 650):
            draw.line([(left, y), (edges[-1], y)], fill=(205, 205, 205))
    return image


def test_small_photo_with_faint_lines_is_enlarged_to_find_tables():
    """12-02 公開站實測：1024 像素的成績單照片框線太淡找不到表格；放大並加深淡線後要找得到五個學年欄。"""
    image = _faint_transcript_grid()
    assert not ocr_pipeline.detect_transcript_panels(image)
    enlarged = ocr_pipeline.enlarge_small_photo(image)
    assert max(enlarged.size) == ocr_pipeline.ENLARGED_LONG_SIDE
    assert len(ocr_pipeline.detect_transcript_panels(ocr_pipeline.darken_faint_lines(enlarged))) == 5
    # 夠大的圖不放大
    big = Image.new("RGB", (3508, 2480), "white")
    assert ocr_pipeline.enlarge_small_photo(big) is big


def test_five_unread_grade_headers_follow_left_to_right_order():
    """放大後五個「第 N 學年」都讀不出來時，依五專成績單由左到右的順序推定，且標示請核對。"""
    grades = ocr_pipeline.resolve_panel_grades([[{"text": "第车", "bbox": [0, 0, 1, 1], "confidence": .5}]] * 5)
    assert [grade for grade, _conf, _note in grades] == ["1年級", "2年級", "3年級", "4年級", "5年級"]
    assert all(conf is None and "請核對" in note for _grade, conf, note in grades)
