"""成績單與證照的背景辨識排隊。

上傳時只存檔並把文件標成 queued，真正的 OCR 交給本機一條背景執行緒依序處理，
學生先看到「辨識中」頁。不用 Celery 等外部服務；一次只跑一份，避免顯示卡記憶體不夠。

狀態沿用 SourceDocument.status：queued → processing → extracted／analysis_failed。
OCR_QUEUE_MODE：thread＝背景執行緒（預設）；inline＝在請求裡直接跑完（自動化測試預設）；
manual＝只排隊不執行（測試自己呼叫 run_job）。
只適用單一程序的伺服器：開多個程序時，啟動時的「中斷工作標成失敗」會誤標別的程序的工作。
"""
from math import ceil
from pathlib import Path
import queue
import threading
import time
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import AuditLog, DocumentExtraction, Notification, SourceDocument
from app.models.graduation_case import utcnow
from app.services import ocr_pipeline, storage_service
from app.services.document_analysis_service import analyze_document, require_real_provider
from app.services.file_name import short_name
from app.services.pii_mask import mask_text
from app.services.upload_quality import resolution_check

PENDING_STATUSES = ("queued", "processing")
PREVIEW_LONG_SIDE = 1100
UNEXPECTED_ERROR = "辨識時發生未預期的錯誤，請按「重新辨識」或改傳其他檔案。"
UNREADABLE_ERROR = "檔案讀不出來，可能是檔案損毀、加了密碼，或不是成績單／證照的圖片或 PDF。"
INTERRUPTED_ERROR = "伺服器重新啟動，這次辨識被中斷了，請按「重新辨識」。"

# 每頁一般要幾秒（11-30 用 docs/OCR測試資料 的檔案、CPU 辨識量到的）；跑過一份之後改用這台電腦實際的秒數
DEFAULT_PAGE_SECONDS = {"transcript": 50, "credential": 15}
DOCUMENT_LABELS = {"transcript": "成績單", "credential": "證照"}

_progress = {}       # 辨識中的文件 → 第幾頁、共幾頁、開始時間（只放記憶體，重開就沒了）
_page_seconds = {}   # 文件類型 → 上一份實際每頁秒數

_jobs = queue.Queue()
_worker = None
_worker_lock = threading.Lock()


# 排入背景辨識工作，讓上傳請求先回應。
# 讀寫的資料表：操作稽核紀錄、文件辨識結果、通知、原始文件、系統設定、使用者帳號
# 功能 S-15、S-31｜共用程式
def enqueue(app, document_id):
    """把已標成 queued 的文件交給辨識；呼叫前要先提交資料庫。"""
    mode = app.config.get("OCR_QUEUE_MODE", "thread")
    if mode == "inline":
        run_job(app, document_id)
    elif mode == "thread":
        _ensure_worker()
        _jobs.put((app, document_id))


def _ensure_worker():
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work_forever, name="ocr-queue", daemon=True)
            _worker.start()


def _work_forever():
    while True:
        app, document_id = _jobs.get()
        try:
            run_job(app, document_id)
        except Exception:  # 單一工作出錯不能讓整條排隊停掉
            app.logger.exception("OCR 背景工作失敗：document_id=%s", document_id)
        finally:
            _jobs.task_done()


def wait_until_idle(timeout=None):
    """等排隊中的工作都跑完（測試與瀏覽器實測用）；逾時回傳 False。"""
    with _jobs.all_tasks_done:
        return _jobs.all_tasks_done.wait_for(lambda: not _jobs.unfinished_tasks, timeout)


# 讀寫的資料表：操作稽核紀錄、文件辨識結果、通知、原始文件、系統設定、使用者帳號
# 功能 S-15、S-31｜共用程式
def run_job(app, document_id):
    """辨識一份 queued 文件；同一份文件重複呼叫只會真的跑一次。"""
    with app.app_context():
        # 先搶下這份工作，避免兩個執行者同時辨識同一份文件
        claimed = SourceDocument.query.filter_by(id=document_id, status="queued").update(
            {"status": "processing"}, synchronize_session=False)
        db.session.commit()
        if claimed != 1:
            return False

        document = db.session.get(SourceDocument, document_id)
        provider = app.config["DOCUMENT_ANALYSIS_PROVIDER"]
        result, error, raw_error = None, None, None
        started = time.monotonic()
        job = _progress[document_id] = {"started": started, "page": None, "pages": None, "page_started": started}

        def on_page(page, pages):
            job.update(page=page, pages=pages, page_started=time.monotonic())

        try:
            # 檔案可能在 Google 雲端硬碟：先取回本機快取（拿不到會丟出中文的 StorageUnavailable）
            require_real_provider(app.config)
            source_path = storage_service.local_path(document.file_path)
            # 先做第一頁縮圖給「辨識中」頁顯示；PDF 轉圖不能跨執行緒同時做，所以放在同一條執行緒
            # 學生在確認頁選過方向（向左轉／向右轉）時，縮圖與辨識都先照那個方向轉；自動判斷方向照舊在後面做
            rotation = ocr_pipeline.normalize_rotation(document.page_rotation)
            make_preview(app, document.file_path, rotation)
            with ocr_pipeline.watch_progress(on_page), ocr_pipeline.use_input_rotation(rotation):
                result = analyze_document(document.document_type, source_path, provider,
                                          ocr_engine=app.config.get("OCR_ENGINE"))
            result = {**result, "draft_revision": uuid4().hex, "input_rotation": rotation}
            resolution = resolution_check(document.document_type, source_path.read_bytes(), document.display_name)
            if resolution:
                result["processing_steps"] = [*(result.get("processing_steps") or []), {
                    "step": "resolution_checked", "long_side": resolution["long_side"], "level": resolution["level"]}]
                if resolution["level"] in ("low", "too_small"):
                    result["warnings"] = [*(result.get("warnings") or []), resolution["message"]]
        except RuntimeError as exc:
            result, error, raw_error = None, student_error(str(exc)), str(exc)
            app.logger.warning("OCR 辨識失敗：document_id=%s，原因：%s", document_id, raw_error)
        except Exception as exc:
            app.logger.exception("OCR 辨識發生未預期錯誤：document_id=%s", document_id)
            result, error, raw_error = None, UNEXPECTED_ERROR, repr(exc)

        _progress.pop(document_id, None)
        db.session.rollback()
        document = db.session.get(SourceDocument, document_id)
        if error is None:
            _page_seconds[document.document_type] = (time.monotonic() - started) / (job["pages"] or 1)
        extraction = document.extraction or DocumentExtraction(source_document_id=document.id)
        extraction.provider = provider
        if error is None:
            from app.services import certificate_name_check
            extraction.result_json = certificate_name_check.seal_identity(result, document.owner)
            extraction.status = document.status = "extracted"
            extraction.error_message = None
        else:
            extraction.status = "failed"
            extraction.error_message = error
            document.status = "analysis_failed"
        db.session.add(extraction)
        notify_finished(document, error)
        # 有些提供者以 None 表示「此類型沒有這一欄」，所以用 or [] 而不是預設值
        db.session.add(AuditLog(
            user_id=document.owner_id,
            action="learning_profile.ocr_completed" if error is None else "learning_profile.ocr_failed",
            target_type="source_document",
            target_id=document.id,
            detail_json={
                "document_type": document.document_type,
                "file_name": document.display_name,
                "provider": provider,
                "status": extraction.status,
                "parsed_count": len((result or {}).get("courses") or []) + len((result or {}).get("credentials") or []),
                "processing_steps": (result or {}).get("processing_steps", []),
                "raw_text": mask_text(((extraction.result_json if error is None else result) or {}).get("raw_text")),  # 操作紀錄也要遮身分證字號、出生日期與成績單上的姓名學號
                "error_message": extraction.error_message,
                "raw_error": raw_error,
            },
        ))
        db.session.commit()
        return True


# 功能 S-15、S-16｜共用程式
def usual_seconds(document_type):
    """一份一頁的文件一般要幾秒。"""
    return max(5, round(_page_seconds.get(document_type) or DEFAULT_PAGE_SECONDS.get(document_type, 50)))


# 功能 S-15、S-16｜共用程式
def estimate_remaining(per_page, page, pages, elapsed, page_elapsed):
    """大約還要幾秒（5 秒一格）；超過預估就回 None，畫面改說「比預期久」。

    page_elapsed 是讀到目前這一頁之前花掉的秒數：有讀完的頁，就用這份文件自己的速度估。
    """
    if page > 1 and page_elapsed > 0:
        per_page = page_elapsed / (page - 1)
    remaining = per_page * pages - elapsed
    return int(ceil(remaining / 5) * 5) if remaining > 0 else None


# 功能 S-15、S-16｜共用程式
def progress_of(document_id, document_type):
    """正在辨識的文件目前的進度；沒有在跑回傳空字典。"""
    job = _progress.get(document_id)
    if not job:
        return {}
    elapsed = time.monotonic() - job["started"]
    return {"page": job["page"], "pages": job["pages"], "elapsed": int(elapsed),
            "eta": estimate_remaining(usual_seconds(document_type), job["page"] or 1, job["pages"] or 1,
                                      elapsed, job["page_started"] - job["started"])}


# 辨識完成通知用的代碼
# 功能 S-15、S-31｜共用程式
def notify_key(document_id):
    return f"ocr:{document_id}"


# 讀寫的資料表：通知
# 功能 S-15、S-31｜共用程式
def notify_finished(document, error):
    """辨識結束發一則站內通知；同一份文件重新辨識時沿用同一筆，改回未讀。不自己提交。"""
    label = DOCUMENT_LABELS.get(document.document_type, "文件")
    base = f"/student/learning-profile/documents/{document.id}"
    if error is None:
        message, link = f"{label}辨識完成，請打開確認：{short_name(document.display_name)}", f"{base}/review"
    else:
        message, link = f"{label}辨識失敗，請重新辨識或改傳：{short_name(document.display_name)}", f"{base}/processing"
    note = Notification.query.filter_by(recipient_id=document.owner_id, notify_key=notify_key(document.id)).first()
    if note is None:
        note = Notification(recipient_id=document.owner_id, notify_key=notify_key(document.id))
        db.session.add(note)
    note.message, note.link, note.read_at, note.created_at = message[:255], link, None, utcnow()


# 讀寫的資料表：通知
# 功能 S-15、S-31｜共用程式
def mark_notification_read(document):
    """學生已經看到結果（確認頁或失敗原因頁），那則通知就不用再算未讀。"""
    rows = Notification.query.filter_by(recipient_id=document.owner_id,
                                        notify_key=notify_key(document.id), read_at=None).all()
    for row in rows:
        row.read_at = utcnow()
    if rows:
        db.session.commit()


# 12-02：給工程師看的字（套件名稱、模型檔、安裝指示）不給學生看，換成白話；原文仍留在操作日誌與伺服器紀錄
TECHNICAL_WORDS = ("onnxruntime", "rapidocr", "tesseract", "paddle", "instance/", "requirements", "套件", "模型檔", "管理員啟用")


# 功能 S-15、S-16、S-31｜共用程式
def student_error(message):
    """辨識套件的英文錯誤學生看不懂：沒有中文就換成中文說明，原文留在操作日誌。"""
    from app.services.ocr_engines import OCR_ENGINE_UNAVAILABLE
    lowered = (message or "").lower()
    if any(word in lowered for word in TECHNICAL_WORDS):
        return OCR_ENGINE_UNAVAILABLE
    if any(0x4E00 <= ord(char) <= 0x9FFF for char in message or ""):
        return message
    return UNREADABLE_ERROR


# 功能 S-15、S-16｜共用程式
def shown_error(message):
    """畫面上顯示的失敗原因：舊紀錄存的是技術用詞時，顯示時也換成白話；沒有原因回傳 None。"""
    return student_error(message) if message else None


# 讀寫的資料表：使用者帳號
# 功能 S-15、S-16、S-17、S-31｜共用程式
def preview_path(file_path):
    """第一頁縮圖存在原檔（雲端檔案則是本機快取）旁邊。"""
    path = storage_service.cache_path(file_path)
    return path.with_name(path.name + ".preview.png")


# 讀寫的資料表：使用者帳號
# 功能 S-15、S-31｜共用程式
def make_preview(app, file_path, rotation=0):
    """做不出縮圖（檔案壞掉、格式不對）不影響辨識，頁面改用示意圖。rotation：學生選的方向（順時針度數）。"""
    from app.services.ocr_pipeline import load_document_pages, rotate_clockwise

    pages = None
    try:
        pages = load_document_pages(storage_service.local_path(file_path))
        page = rotate_clockwise(next(iter(pages)), rotation)
        page.thumbnail((PREVIEW_LONG_SIDE, PREVIEW_LONG_SIDE))
        page.save(preview_path(file_path), format="PNG")
        page.close()
        return True
    except Exception:
        app.logger.info("無法產生辨識中頁的預覽圖：%s", Path(file_path).name, exc_info=True)
        return False
    finally:
        if pages is not None and hasattr(pages, "close"):
            pages.close()


# 讀寫的資料表：原始文件
# 功能 S-15、S-16｜共用程式
def queue_position(document):
    """前面還有幾份在排隊或辨識中（含別人的，只回數字）。"""
    return SourceDocument.query.filter(
        SourceDocument.status.in_(PENDING_STATUSES), SourceDocument.id < document.id).count()


# 讀寫的資料表：操作稽核紀錄、文件辨識結果、通知、原始文件
def recover_interrupted_jobs():
    """伺服器重開時，上一次沒跑完的工作已經沒有執行緒在跑：標成失敗，讓學生按重新辨識。"""
    documents = SourceDocument.query.filter(SourceDocument.status.in_(PENDING_STATUSES)).all()
    for document in documents:
        extraction = document.extraction or DocumentExtraction(
            source_document_id=document.id, provider="ocr_queue")
        extraction.status = "failed"
        extraction.error_message = INTERRUPTED_ERROR
        document.status = "analysis_failed"
        db.session.add(extraction)
        notify_finished(document, INTERRUPTED_ERROR)
        db.session.add(AuditLog(
            user_id=document.owner_id,
            action="learning_profile.ocr_failed",
            target_type="source_document",
            target_id=document.id,
            detail_json={"document_type": document.document_type, "status": "failed",
                         "error_message": INTERRUPTED_ERROR},
        ))
    db.session.commit()
    return len(documents)


# 讀寫的資料表：操作稽核紀錄、文件辨識結果、通知、原始文件
def recover_on_startup(app):
    """create_app 時呼叫；資料表還沒建（例如第一次資料庫遷移）就略過。"""
    with app.app_context():
        try:
            if inspect(db.engine).has_table(SourceDocument.__tablename__):
                count = recover_interrupted_jobs()
                if count:
                    app.logger.warning("有 %s 份文件的辨識因伺服器重開而中斷，已標成失敗。", count)
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.warning("啟動時無法檢查中斷的辨識工作，略過。", exc_info=True)
