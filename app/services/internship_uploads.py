"""學生上傳自己改好的實習履歷（2026-12-01 使用者：「讓學生下載 Word 之後，能上傳他們自己寫好的版本到系統上記錄」）。

- 收 Word（.docx／.doc）與 PDF，一份最多 30 MB；檢查檔案開頭（不是只看副檔名）。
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
from app.services.pdf_lock import one_at_a_time

OUTPUT_TYPE = "internship_resume_upload"
MAX_BYTES = 30 * 1024 * 1024  # 12-28 使用者決定：實習履歷與備審上傳都從 10 MB 改成 30 MB（全站一次送出的上限也是 30 MB）
KINDS = {
    ".pdf": (b"%PDF",),
    ".docx": (b"PK\x03\x04",),
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}
MIMETYPES = {".pdf": "application/pdf",
             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             ".doc": "application/msword"}
# 12-28：備審上傳（app/services/package_uploads.py）共用這個檔的存檔、檢查與預覽，用「種類」分開資料夾。
# 種類＝learning_profile_outputs.output_type；沒登記的種類一律當實習履歷的資料夾（舊資料不受影響）。
FOLDERS = {OUTPUT_TYPE: "internship-resume-uploads", "package_upload": "package-uploads"}


# 上傳實習履歷檔案不合格的錯誤
# 功能 S-26｜共用程式
class UploadError(ValueError):
    pass


# 和剛剛存的那一份一模一樣（不是檔案不合格，是不用再存一次）
class SameUploadError(UploadError):
    pass


def _folder(student_id, output_type=OUTPUT_TYPE):
    return (Path(current_app.config["UPLOAD_FOLDER"]).resolve() / FOLDERS.get(output_type, FOLDERS[OUTPUT_TYPE])
            / str(int(student_id)))


# 讀寫的資料表：學習歷程產出
# 功能 S-26｜共用程式
def save(student, upload, private=False, *, output_type=OUTPUT_TYPE, accept=None, accept_text="只收 Word（.docx、.doc）或 PDF。",
         label="實習履歷", check_owner=True, extra=None, max_bytes=None, same_text=None):
    """存一份；回傳新的那一筆。檔名只留給人看，存檔用隨機名。private＝True（專五以後）：導師看不到這一份。
    12-28 起可帶種類（備審上傳用）：output_type 種類、accept 收哪些副檔名（不給＝全部）、accept_text 不收時的說明、
    label 檔名空白時的預設名稱、check_owner 要不要檢查內文有本人姓名或學號、extra 另外要記的欄位。
    不帶這些參數時和原本的實習履歷上傳完全一樣。
    12-28 大測試 S-05：帶 same_text 時多記檔案的 SHA-256；同一位學生 1 分鐘內已經存過「檔名、內容、extra 都一樣」的一份，
    就不再存，丟 SameUploadError(same_text)（連點兩下不會多出好幾筆一樣的）。"""
    if not upload or not upload.filename:
        raise UploadError("請選一個檔案。")
    ext = os.path.splitext(upload.filename)[1].lower()
    if ext not in KINDS or (accept is not None and ext not in accept):
        raise UploadError(accept_text)
    limit = max_bytes or MAX_BYTES  # 12-28：備審上傳帶 30 MB；不帶就是 MAX_BYTES
    data = upload.stream.read(limit + 1)
    if len(data) > limit:
        raise UploadError(f"檔案不可超過 {limit // (1024 * 1024)} MB。")
    if not data:
        raise UploadError("這個檔案是空的，請換一個檔案再上傳。")
    if not any(data.startswith(magic) for magic in KINDS[ext]):
        if ext == ".docx" and data.startswith(KINDS[".doc"][0]):
            raise UploadError("這份 Word 有設密碼，系統打不開。請在 Word 移除密碼後再上傳。")
        raise UploadError("這個檔案看起來不是 Word 或 PDF，請重新存檔後再上傳。" if accept is None or ".pdf" in accept
                          else "這個檔案看起來不是 Word，請用 Word 重新另存新檔後再上傳。")
    from app.services import input_guard
    try:
        input_guard.check_file_content(upload.filename, data)
    except ValueError as exc:
        raise UploadError(str(exc)) from exc
    _check_structure(student, ext, data, check_owner=check_owner)
    folder = _folder(student.id, output_type)
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    (folder / stored).write_bytes(data)
    name = os.path.basename(upload.filename.replace("\\", "/"))[:120] or f"{label}{ext}"
    if output_type != OUTPUT_TYPE:   # 新種類：檔名裡看不見的控制字元（換行、定位）拿掉，下載與顯示才不會出錯
        name = "".join(ch for ch in name if ch.isprintable()).strip() or f"{label}{ext}"
    digest = {}
    if same_text:
        import hashlib
        digest = {"sha256": hashlib.sha256(data).hexdigest()}
        if _saved_just_now(student, output_type, {"name": name, **digest, **(extra or {})}):
            (folder / stored).unlink(missing_ok=True)   # 剛寫進去的這一份不留
            raise SameUploadError(same_text)
    row = LearningProfileOutput(student_id=student.id, output_type=output_type,
                                content_json={"name": name, "stored": stored, "size": len(data), "ext": ext,
                                              **digest, **(extra or {}), **({"_private": True} if private else {})},
                                source_snapshot_json={})
    db.session.add(row)
    return row


SAME_SECONDS = 60   # 幾秒內重複送同一份算「剛剛傳過」


def _saved_just_now(student, output_type, wanted):
    """這位學生最近 SAME_SECONDS 秒內有沒有存過 wanted 這些欄位都一樣的一份。"""
    from datetime import datetime, timedelta, timezone
    since = datetime.now(timezone.utc) - timedelta(seconds=SAME_SECONDS)
    for row in list_for(student, output_type=output_type):
        made = row.created_at
        if made is None:
            continue
        if made.tzinfo is None:   # 資料庫取回來的時間不帶時區，存的是世界標準時間
            made = made.replace(tzinfo=timezone.utc)
        content = row.content_json or {}
        if made >= since and all(content.get(key) == value for key, value in wanted.items()):
            return True
    return False


MAX_DOCX_TEXT_BYTES = 50 * 1024 * 1024     # Word 內文解開後的上限
MAX_DOCX_TOTAL_BYTES = 150 * 1024 * 1024   # 整份 Word 解開後（含圖片）的上限


def _docx_text(data):
    """讀 Word 內文（含表格與文字方塊）的純文字；檔案壞掉丟 UploadError。
    12-28：Word 檔是壓縮檔，很小的檔可以解開成幾百 MB 把伺服器記憶體吃光，所以先看解開後的大小，太大當成壞檔不收。"""
    import io
    import re
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if (archive.getinfo("word/document.xml").file_size > MAX_DOCX_TEXT_BYTES
                    or sum(info.file_size for info in archive.infolist()) > MAX_DOCX_TOTAL_BYTES):
                raise ValueError("解開後太大")
            xml = archive.read("word/document.xml").decode("utf-8", "ignore")
    except (zipfile.BadZipFile, KeyError, OSError, EOFError, RuntimeError, ValueError):
        raise UploadError("這個 Word 檔已損壞或不完整，請用 Word 重新另存新檔後再上傳。")
    return re.sub(r"<[^>]+>", "", xml)


def _check_structure(student, ext, data, check_owner=True):
    """12-02 夜間防呆測試：壞檔、只剩一半的檔、空白範本、別人的履歷都被收下，導師看到的是打不開或不是本人的檔。
    Word：要打得開，內文要找得到本人的姓名或學號，也不能出現別的學號。PDF：要完整、不能有密碼。
    （PDF 的文字沒有讀，伺服器沒有 PDF 文字套件；PDF 是不是本人的履歷只能靠導師看。）"""
    import re
    if ext == ".docx":
        text = _docx_text(data)
        if not check_owner:   # 12-28 備審上傳：只要求打得開，不比對姓名學號（備審內文常有別的編號，寧可放過不要擋錯）
            return
        compact = re.sub(r"\s+", "", text)
        own_id = str(getattr(student, "username", "") or "")
        name = re.sub(r"\s+", "", str(getattr(student, "name", "") or getattr(student, "display_name", "") or ""))
        others = {n for n in re.findall(r"(?<!\d)1\d{8}(?!\d)", compact) if n != own_id}
        if others:
            raise UploadError("這份履歷裡出現別的學號，請上傳你自己的實習履歷。")
        if not ((own_id and own_id in compact) or (name and name in compact)):
            raise UploadError("檔案裡找不到你的姓名或學號，看起來是空白範本或還沒填好。請填好後再上傳。")
    elif ext == ".doc" and len(data) < 1536:   # 12-02 第二輪：12 位元組的亂碼 .doc 也被收下；真的舊版 Word 至少有一個 512 位元組的檔頭加資料
        raise UploadError("這個 Word 檔已損壞或不完整，請用 Word 重新另存新檔後再上傳。")
    elif ext == ".pdf":
        if b"/Encrypt" in data:
            raise UploadError("這份 PDF 有設密碼，系統打不開。請移除密碼後再上傳。")
        if b"%%EOF" not in data[-2048:]:
            raise UploadError("這個 PDF 檔不完整或已損壞，請重新匯出 PDF 後再上傳。")


# 列出學生上傳的實習履歷檔（導師只看得到已分享的）
# 讀寫的資料表：學習歷程產出
# 功能 S-25、T-12｜共用程式
def list_for(student, for_teacher=False, output_type=OUTPUT_TYPE):
    rows = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=output_type)
            .order_by(LearningProfileOutput.id.desc()).all())
    return [row for row in rows if not (for_teacher and (row.content_json or {}).get("_private"))]


# ---------- Word 轉 PDF 預覽（12-01 使用者：「這個版面怎麼跑掉了？」）----------
# 網頁轉換排不出 Word 的欄寬、照片框和分頁，所以上傳後在伺服器用 Word（或 LibreOffice）轉成 PDF，
# 檢視頁直接顯示這份 PDF，看到的和用 Word 打開一樣。轉檔在背景做，不拖慢上傳；做不到（伺服器沒有 Word／LibreOffice）
# 就退回網頁轉換並寫明。PDF 存在原檔旁邊：<隨機名>.preview.pdf。測試時不真的開 Word（UPLOAD_PDF_PREVIEW=False）。
CONVERT_TIMEOUT = 120
_converting = set()
_failed = set()      # 轉不了的檔案記下來，不要每次重新整理都再開一次 Word
import threading as _threading
_convert_slot = _threading.BoundedSemaphore(1)   # 12-28：一次只開一個 Word／LibreOffice 轉檔，其他的排隊（連續上傳不會同時開幾十個）


# 功能 S-26、S-28、T-13、T-15｜共用程式
def preview_pdf_path(row):
    path = path_of(row)
    if not path or (row.content_json or {}).get("ext") not in (".docx", ".doc"):
        return None
    return path.with_name(path.stem + ".preview.pdf")


def _soffice():
    import shutil
    for candidate in (shutil.which("soffice"), r"C:\Program Files\LibreOffice\program\soffice.exe",
                      r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


# 功能 S-26、T-13｜共用程式
def convert_to_pdf(source, target):
    """先轉到暫存檔名，完整轉好才改成正式檔名：轉到一半有人打開，不會讀到半個檔。"""
    partial = Path(target).with_name(f"{Path(target).stem}.{uuid.uuid4().hex[:8]}.part.pdf")
    try:
        if not _convert(source, partial) or not partial.exists():
            return False
        os.replace(partial, target)
        return True
    finally:
        partial.unlink(missing_ok=True)


def _convert(source, target):
    """把 Word 轉成 PDF；成功回 True。先用 LibreOffice，Windows 再試本機 Word。檔名只用系統產生的隨機名，不帶學生輸入。"""
    import shutil
    import subprocess
    import tempfile
    soffice = _soffice()
    if soffice:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(source)],
                           timeout=CONVERT_TIMEOUT, capture_output=True, check=False)
            made = Path(tmp) / (Path(source).stem + ".pdf")
            if made.exists():
                # 12-28：暫存資料夾和存檔位置在不同磁碟時 made.replace() 會丟 WinError 17，改用會跨磁碟搬的 shutil.move
                shutil.move(str(made), str(target))
                return True
    if os.name == "nt":
        script = (
            "$ErrorActionPreference='Stop'; $w = New-Object -ComObject Word.Application; $w.Visible = $false; "
            "$w.DisplayAlerts = 0; try { $d = $w.Documents.Open($env:RZ_SRC, $false, $true); "
            "$d.SaveAs2($env:RZ_DST, 17); $d.Close($false) } finally { $w.Quit() }")
        env = {**os.environ, "RZ_SRC": str(source), "RZ_DST": str(target)}
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                       timeout=CONVERT_TIMEOUT, capture_output=True, check=False)
        return Path(target).exists() and Path(target).stat().st_size > 0
    return False


MAX_PREVIEW_PAGES = 15
PREVIEW_SCALE = 1.6   # 約 950 像素寬，手機和電腦都看得清楚


def _pdf_source(row):
    """要轉成頁面圖的 PDF：上傳的就是 PDF 用原檔；Word 用轉好的預覽 PDF。"""
    if (row.content_json or {}).get("ext") == ".pdf":
        return path_of(row)
    target = preview_pdf_path(row)
    return target if target and target.exists() else None


# 功能 S-26、T-13｜共用程式
@one_at_a_time
def page_images(row):
    """把 PDF 每一頁轉成 PNG（第一次需要時才轉、存在原檔旁邊），回傳頁數；不能轉回 0。
    12-01：iframe 內嵌 PDF 在很多手機（特別是 Android）看不到，所以檢視頁一律顯示頁面圖。"""
    source = _pdf_source(row)
    if not source:
        return 0
    stem = path_of(row).stem
    folder = source.parent
    done = sorted(folder.glob(f"{stem}.page-*.png"))
    if done:
        return len(done)
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(source))
        count = min(len(pdf), MAX_PREVIEW_PAGES)
        for index in range(count):
            pdf[index].render(scale=PREVIEW_SCALE).to_pil().convert("RGB").save(
                folder / f"{stem}.page-{index + 1:02d}.png", optimize=True)
        pdf.close()
        return count
    except Exception:
        return 0


# 上傳履歷某一頁的預覽圖位置
# 功能 S-27、T-14｜共用程式
def page_image_path(row, number):
    path = path_of(row)
    if not path or not isinstance(number, int) or number < 1 or number > MAX_PREVIEW_PAGES:
        return None
    image = path.with_name(f"{path.stem}.page-{number:02d}.png")
    return image if image.exists() else None


# 功能 S-26、T-13｜共用程式
def start_pdf_preview(row):
    """上傳後在背景把 Word 轉成 PDF 預覽；已經有或正在轉就不重做。"""
    import threading
    if not current_app.config.get("UPLOAD_PDF_PREVIEW", not current_app.config.get("TESTING")):
        return False
    source, target = path_of(row), preview_pdf_path(row)
    if not source or not target or target.exists() or str(target) in _converting or str(target) in _failed:
        return False
    _converting.add(str(target))

    app = current_app._get_current_object()
    from types import SimpleNamespace
    plain = SimpleNamespace(student_id=row.student_id, output_type=row.output_type, content_json=dict(row.content_json or {}))  # 背景執行緒不碰資料庫物件

    def work():
        try:
            with _convert_slot:
                done = convert_to_pdf(source, target)
            if not done:
                _failed.add(str(target))
            else:
                with app.app_context():
                    page_images(plain)   # 順便先把頁面圖做好，打開檢視頁不用等
        except Exception:   # 轉不了就退回網頁轉換，不影響上傳
            if not target.exists():
                _failed.add(str(target))
        finally:
            _converting.discard(str(target))
    threading.Thread(target=work, daemon=True).start()
    return True


# 功能 S-26、T-13｜共用程式
def preview_state(row):
    """檢視頁要顯示什麼：pdf（原本就是 PDF 或已轉好）、converting（轉檔中）、html（沒辦法轉，退回網頁轉換）。"""
    ext = (row.content_json or {}).get("ext")
    if ext == ".pdf":
        return "pdf"
    target = preview_pdf_path(row)
    if target and target.exists():
        return "pdf"
    if target and str(target) in _converting:
        return "converting"
    return "html"


MAX_PREVIEW_IMAGES = 20
MAX_PREVIEW_IMAGE_BYTES = 3 * 1024 * 1024


# 功能 S-26、T-13｜共用程式
def docx_preview_html(path, image_alt="履歷裡的圖片"):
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
            out.append(f'<img src="data:{content_type};base64,{base64.b64encode(blob).decode()}" alt="{html.escape(image_alt)}">')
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


# 功能 S-28、T-15｜共用程式
def inline_pdf(row):
    """PDF 在瀏覽器裡直接顯示；只給 PDF（其他類型直接顯示可能被當成網頁執行）。"""
    from flask import abort, send_file
    path = path_of(row)
    if path and (row.content_json or {}).get("ext") in (".docx", ".doc"):
        path = preview_pdf_path(row)   # Word 轉好的 PDF 預覽
    if not path or not path.exists() or (path.suffix.lower() != ".pdf"):
        abort(404)
    response = send_file(path, mimetype="application/pdf")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# 把上傳的 Word 履歷轉成網頁預覽
# 功能 S-26、T-13｜共用程式
def preview_html(row):
    path = path_of(row)
    if path and (row.content_json or {}).get("ext") == ".docx":
        if getattr(row, "output_type", OUTPUT_TYPE) == "package_upload":
            return docx_preview_html(path, image_alt="備審裡的圖片")
        return docx_preview_html(path)
    return None


# 功能 S-26、S-27、S-28、S-29、T-13、T-14、T-15、T-16｜共用程式
def path_of(row):
    """這一筆的檔案路徑；檔名不合規定或檔案不見了回傳 None。"""
    content = row.content_json or {}
    stored = content.get("stored", "")
    if not stored or "/" in stored or "\\" in stored or os.path.splitext(stored)[1] not in KINDS:
        return None
    path = _folder(row.student_id, getattr(row, "output_type", OUTPUT_TYPE)) / stored
    return path if path.is_file() else None
