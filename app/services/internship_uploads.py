"""學生上傳自己改好的實習履歷（2026-12-01 使用者：「讓學生下載 Word 之後，能上傳他們自己寫好的版本到系統上記錄」）。

- 收 Word（.docx／.doc）與 PDF，一份最多 10 MB；檢查檔案開頭（不是只看副檔名）。
- 每次上傳另存一筆 learning_profile_outputs（output_type＝internship_resume_upload），舊的保留不刪（歷史版本完整保留）。
- 檔案放在 UPLOAD_FOLDER/internship-resume-uploads/<學生編號>/<隨機名>.<副檔名>，下載時只給本人和看得到這位學生的導師。
- 不送 AI、不讀內容。
"""
import os
import uuid
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.models import LearningProfileOutput

OUTPUT_TYPE = "internship_resume_upload"
MAX_BYTES = 10 * 1024 * 1024
KINDS = {
    ".pdf": (b"%PDF",),
    ".docx": (b"PK\x03\x04",),
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}
MIMETYPES = {".pdf": "application/pdf",
             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             ".doc": "application/msword"}


class UploadError(ValueError):
    pass


def _folder(student_id):
    return Path(current_app.config["UPLOAD_FOLDER"]).resolve() / "internship-resume-uploads" / str(int(student_id))


def save(student, upload):
    """存一份；回傳新的那一筆。檔名只留給人看，存檔用隨機名。"""
    if not upload or not upload.filename:
        raise UploadError("請選一個檔案。")
    ext = os.path.splitext(upload.filename)[1].lower()
    if ext not in KINDS:
        raise UploadError("只收 Word（.docx、.doc）或 PDF。")
    data = upload.stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UploadError("檔案不可超過 10 MB。")
    if not data or not any(data.startswith(magic) for magic in KINDS[ext]):
        raise UploadError("這個檔案看起來不是 Word 或 PDF，請重新存檔後再上傳。")
    folder = _folder(student.id)
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    (folder / stored).write_bytes(data)
    name = os.path.basename(upload.filename.replace("\\", "/"))[:120] or f"實習履歷{ext}"
    row = LearningProfileOutput(student_id=student.id, output_type=OUTPUT_TYPE,
                                content_json={"name": name, "stored": stored, "size": len(data), "ext": ext},
                                source_snapshot_json={})
    db.session.add(row)
    return row


def list_for(student):
    return (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
            .order_by(LearningProfileOutput.id.desc()).all())


def path_of(row):
    """這一筆的檔案路徑；檔名不合規定或檔案不見了回傳 None。"""
    content = row.content_json or {}
    stored = content.get("stored", "")
    if not stored or "/" in stored or "\\" in stored or os.path.splitext(stored)[1] not in KINDS:
        return None
    path = _folder(row.student_id) / stored
    return path if path.is_file() else None
