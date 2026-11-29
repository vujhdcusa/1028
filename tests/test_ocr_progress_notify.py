"""辨識中的頁數與剩餘時間、辨識完成通知（企劃書 A3）。僅為測試資料。"""
from app.extensions import db
from app.models import Notification, SourceDocument
from app.services import document_analysis_service, ocr_pipeline, ocr_queue

from tests.test_ocr_background_queue import login, only_document_id, queue_app, upload


def start(tmp_path):
    app = queue_app(tmp_path)
    client = app.test_client()
    login(client)
    upload(client)
    return app, client, only_document_id(app)


def notes(app):
    with app.app_context():
        return [(n.message, n.link, n.read_at is None) for n in Notification.query.all()]


def test_pipeline_reports_which_page_it_is_reading():
    seen = []
    with ocr_pipeline.watch_progress(lambda page, total: seen.append((page, total))):
        pages = list(ocr_pipeline.numbered_pages(iter("甲乙丙"), 3))

    assert pages == [(1, "甲"), (2, "乙"), (3, "丙")]
    assert seen == [(1, 3), (2, 3), (3, 3)]
    # 離開之後不再回報
    list(ocr_pipeline.numbered_pages(iter("甲"), 1))
    assert len(seen) == 3


def test_remaining_seconds_uses_finished_pages_of_this_job():
    # 還沒讀完任何一頁：用一般每頁秒數估
    assert ocr_queue.estimate_remaining(per_page=40, page=1, pages=3, elapsed=10, page_elapsed=0) == 110
    # 讀完兩頁共花 60 秒：每頁 30 秒，剩第 3 頁
    assert ocr_queue.estimate_remaining(per_page=40, page=3, pages=3, elapsed=65, page_elapsed=60) == 25
    # 超過預估就不亂猜
    assert ocr_queue.estimate_remaining(per_page=40, page=1, pages=1, elapsed=55, page_elapsed=0) is None


def test_status_reports_page_count_and_remaining_time_while_reading(tmp_path, monkeypatch):
    app, client, document_id = start(tmp_path)
    seen = {}

    def reading(*args, **kwargs):
        ocr_pipeline.report_page(2, 3)
        seen.update(client.get(f"/student/learning-profile/documents/{document_id}/status").get_json())
        return document_analysis_service.analyze_document(*args, **kwargs)

    monkeypatch.setattr(ocr_queue, "analyze_document", reading)
    ocr_queue.run_job(app, document_id)

    assert seen["state"] == "processing"
    assert (seen["page"], seen["pages"]) == (2, 3)
    assert seen["eta"] > 0
    assert seen["elapsed"] >= 0
    assert ocr_queue.progress_of(document_id, "transcript") == {}  # 跑完就清掉


def test_processing_page_says_how_long_and_offers_to_go_home(tmp_path):
    app, client, document_id = start(tmp_path)

    page = client.get(f"/student/learning-profile/documents/{document_id}/processing").get_data(as_text=True)

    assert 'id="ocr-eta"' in page
    assert "可以先去做別的事，辨識完會通知你" in page
    assert 'class="button ocr-home" href="/student/dashboard"' in page


def test_finished_job_notifies_student_with_link_to_review(tmp_path):
    app, client, document_id = start(tmp_path)

    ocr_queue.run_job(app, document_id)

    [(message, link, unread)] = notes(app)
    assert message.startswith("成績單辨識完成")
    assert "synthetic_transcript.pdf" in message
    assert link == f"/student/learning-profile/documents/{document_id}/review"
    assert unread
    # 點通知會到確認頁；看過確認頁就不再算未讀
    with app.app_context():
        note_id = Notification.query.one().id
    assert client.get(f"/notifications/{note_id}/open").headers["Location"] == link
    assert client.get(link).status_code == 200
    assert not notes(app)[0][2]


def test_failed_then_retried_job_keeps_a_single_notification(tmp_path, monkeypatch):
    app, client, document_id = start(tmp_path)

    def broken(*args, **kwargs):
        raise RuntimeError("辨識引擎沒有回應")

    monkeypatch.setattr(ocr_queue, "analyze_document", broken)
    ocr_queue.run_job(app, document_id)
    [(message, link, unread)] = notes(app)
    assert message.startswith("成績單辨識失敗")
    assert link == f"/student/learning-profile/documents/{document_id}/processing"
    # 看過失敗原因頁就算讀過
    client.get(link)
    assert not notes(app)[0][2]

    monkeypatch.setattr(ocr_queue, "analyze_document", document_analysis_service.analyze_document)
    client.post(f"/student/learning-profile/documents/{document_id}/retry")
    ocr_queue.run_job(app, document_id)

    [(message, link, unread)] = notes(app)
    assert message.startswith("成績單辨識完成")
    assert unread


def test_restart_interrupted_job_also_notifies(tmp_path):
    app, client, document_id = start(tmp_path)

    with app.app_context():
        ocr_queue.recover_interrupted_jobs()

    assert notes(app)[0][0].startswith("成績單辨識失敗")


def test_deleting_the_upload_removes_its_notification(tmp_path):
    app, client, document_id = start(tmp_path)
    ocr_queue.run_job(app, document_id)

    client.post(f"/student/learning-profile/documents/{document_id}/delete")

    with app.app_context():
        assert db.session.get(SourceDocument, document_id) is None
        assert Notification.query.count() == 0
