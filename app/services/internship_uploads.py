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


MAX_PREVIEW_IMAGES = 20
MAX_PREVIEW_IMAGE_BYTES = 3 * 1024 * 1024


def docx_preview_html(path):
    """把學生上傳的 .docx 轉成網頁看（12-01 使用者：「word 檔案上傳可以在系統上看」）。
    照文件順序列段落與表格；保留粗體、斜體、底線、標題與圖片（轉成 data: 網址）。
    所有文字都先跳脫（html.escape），學生檔案裡的東西不會變成網頁程式。讀不了回傳 None。"""
    import base64
    import html
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    try:
        document = Document(str(path))
    except Exception:
        return None
    images = {"count": 0}

    def picture(run_element, part):
        out = []
        for blip in run_element.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            related = part.related_parts.get(rid) if rid else None
            if not related or images["count"] >= MAX_PREVIEW_IMAGES:
                continue
            blob = getattr(related, "blob", b"")
            content_type = getattr(related, "content_type", "")
            if not blob or len(blob) > MAX_PREVIEW_IMAGE_BYTES or content_type not in ("image/png", "image/jpeg", "image/gif"):
                continue
            images["count"] += 1
            out.append(f'<img src="data:{content_type};base64,{base64.b64encode(blob).decode()}" alt="履歷裡的圖片">')
        return "".join(out)

    def paragraph_html(paragraph, part):
        pieces = []
        for run in paragraph.runs:
            text = html.escape(run.text)
            if run.bold:
                text = f"<b>{text}</b>"
            if run.italic:
                text = f"<i>{text}</i>"
            if run.underline:
                text = f"<u>{text}</u>"
            pieces.append(text + picture(run._r, part))
        inner = "".join(pieces) or "&nbsp;"
        style = (paragraph.style.name or "") if paragraph.style is not None else ""
        if style.startswith("Heading") or style.startswith("標題"):
            return f"<h3>{inner}</h3>"
        align = {1: "center", 2: "right", 3: "justify"}.get(int(paragraph.alignment) if paragraph.alignment is not None else 0)
        return f'<p style="text-align:{align}">{inner}</p>' if align else f"<p>{inner}</p>"

    def table_html(table, part):
        """照 Word 的合併儲存格畫：左右合併（gridSpan）→ colspan；上下合併（vMerge）→ rowspan。"""
        grid = []
        for tr in table._tbl.tr_lst:
            column, cells = 0, []
            for tc in tr.tc_lst:
                span = tc.grid_span or 1
                cells.append((column, span, tc, tc.vMerge))
                column += span
            grid.append(cells)
        rows = []
        for r, cells in enumerate(grid):
            out = []
            for column, span, tc, merge in cells:
                if merge == "continue":          # 被上面那格合併掉了，不畫
                    continue
                rowspan = 1
                if merge == "restart":
                    for below in grid[r + 1:]:
                        if any(c == column and m == "continue" for c, _, _, m in below):
                            rowspan += 1
                        else:
                            break
                body = "".join(paragraph_html(Paragraph(p, table), part) for p in tc.p_lst)
                body += "".join(table_html(Table(t, table), part) for t in tc.tbl_lst)
                attrs = (f' colspan="{span}"' if span > 1 else "") + (f' rowspan="{rowspan}"' if rowspan > 1 else "")
                out.append(f"<td{attrs}>{body}</td>")
            rows.append("<tr>" + "".join(out) + "</tr>")
        return '<table class="upload-preview__table">' + "".join(rows) + "</table>"

    blocks = []
    empty = "<p>&nbsp;</p>"
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            block = paragraph_html(Paragraph(child, document), document.part)
            if block == empty and blocks and blocks[-1] == empty:   # Word 常有一串空行，網頁上只留一行
                continue
            blocks.append(block)
        elif child.tag == qn("w:tbl"):
            blocks.append(table_html(Table(child, document), document.part))
    return "".join(blocks)


def inline_pdf(row):
    """PDF 在瀏覽器裡直接顯示；只給 PDF（其他類型直接顯示可能被當成網頁執行）。"""
    from flask import abort, send_file
    path = path_of(row)
    if not path or (row.content_json or {}).get("ext") != ".pdf":
        abort(404)
    response = send_file(path, mimetype="application/pdf")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def preview_html(row):
    path = path_of(row)
    if path and (row.content_json or {}).get("ext") == ".docx":
        return docx_preview_html(path)
    return None


def path_of(row):
    """這一筆的檔案路徑；檔名不合規定或檔案不見了回傳 None。"""
    content = row.content_json or {}
    stored = content.get("stored", "")
    if not stored or "/" in stored or "\\" in stored or os.path.splitext(stored)[1] not in KINDS:
        return None
    path = _folder(row.student_id) / stored
    return path if path.is_file() else None
