"""備審一鍵打包（使用者 2026-11-13）：一個校系一個壓縮檔，可以下載或寄到學生自己的信箱。

壓縮檔內容（最外層一個資料夾「備審資料_校名科系」）：
- 01_備審資料.docx：和「下載 Word」同一份。
- 02_自傳_第N版.docx：最新一版自傳（還沒寫就沒有）。
- 03_成績單與證照原始檔／：學生上傳、已確認的原始檔。
- 04_經歷佐證／<經歷標題>／：已確認經歷的佐證檔。
- 05_學校指定表件／：簡章指定、學校提供的原始空白表（2026-12-12 指導老師：格式要用學校的）。
  打包時從學校官方網站（.edu.tw、.gov.tw）下載；下載不到就不放，在清單寫下載網址請學生自己下載。
  Agent 已經存進系統的直接用那一份。系統會填的表另外附一份「已帶入你的資料」，規則見 school_form_fill.py。
- 連結清單.txt：已確認經歷的連結佐證（雲端網址），沒有連結就不放。
- 清單.txt：放了哪些、哪些沒放與原因；自傳提到學生選擇不放的經歷或證照時，另外提醒（自傳是學生的文字，系統不改）。

只放學生已確認的資料；學生選擇「不放進備審」的不放（簡章規定必備的類別除外，規則見 package_exclusion）。
原始成績單是整份檔案：裡面只要有一門課被選擇不放（且成績不是必備），整份就不放，免得那一科還是被看到。
檔案暫時拿不到（例如雲端沒連線）不會讓打包失敗，只在清單註明。
"""
import io
import re
import zipfile
from datetime import datetime, timedelta, timezone

from app.services.pdf_lock import one_at_a_time
from app.models import CredentialRecord, LearningCourseRecord, Portfolio, SourceDocument, User
from app.extensions import db
from app.services import (autobiography_backup, autobiography_service, package_exclusion, school_form_fill,
                          school_form_store, storage_service)
from app.services.admission_agent_service import fetch_url
from app.services.admission_forms_agent import trusted_url
from app.services.admission_required_forms import required_documents, required_forms
from app.services.certificate_name_check import waiting_document_ids
from app.services.package_service import build_package_docx

TAIPEI = timezone(timedelta(hours=8))
_UNSAFE = re.compile(r"[/\\:*?\"<>|\r\n\t]+")


def _safe(text, fallback="未命名"):
    return _UNSAFE.sub("_", str(text or "")).strip(" .")[:80] or fallback


def _link_field(value):
    """連結清單一行一筆：換行與連續空白換成一個空格，分隔用的「｜」換成「/」。"""
    return re.sub(r"\s+", " ", str(value or "")).replace("｜", "/").strip()


# 功能 S-59、S-60｜共用程式
def root_name(program):
    return f"備審資料_{_safe(program.school_name + program.department_name)}"


# 備審資料 ZIP 的下載檔名
# 功能 S-59、S-60｜共用程式
def download_name(program):
    return f"{root_name(program)}.zip"


# 檔案開頭的幾個位元組 → 副檔名。學校的下載網址多半沒有副檔名，所以看內容判斷；
# 認不出來（例如學校網站回傳的是錯誤網頁）就不放進壓縮檔。
_FORM_SIGNATURES = ((b"PK\x03\x04", "docx"), (b"%PDF", "pdf"), (b"\xd0\xcf\x11\xe0", "doc"))
_FORM_TYPES = {"application/vnd.oasis.opendocument.text": "odt",
               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}


@one_at_a_time
def _cut_pages(content, form_pages):
    """空白表印在整本簡章裡：只取那幾頁另存成 PDF，內容不改。"""
    from contextlib import closing

    import pypdfium2 as pdfium
    first, _, last = form_pages.partition("-")
    with closing(pdfium.PdfDocument(content)) as source, closing(pdfium.PdfDocument.new()) as target:
        target.import_pages(source, list(range(int(first) - 1, int(last or first))))
        output = io.BytesIO()
        target.save(output)
        return output.getvalue()


def _school_form(item, fetch, year=None):
    """下載一份學校指定表件，回傳 (副檔名, 內容)；不能放就回傳 (None, 原因)。"""
    if not item.get("url"):
        return None, "學校沒有提供下載網址，請依簡章附錄自行準備"
    if not trusted_url(item["url"], item.get("linked_from")):
        return None, f"下載網址不是學校或政府網站，沒有自動下載，請自己確認後下載：{item['url']}"
    try:
        content = school_form_store.load(year, item["url"], item.get("form_pages")) if year else None
        if content and item.get("form_pages"):
            return "pdf", content
        # 系統裡存的檔案沒有記格式：壓縮格式的（docx、odt、xlsx）看裡面的標記
        content_type = next((mime for mime, mark in ((list(_FORM_TYPES)[0], b"opendocument.text"), (list(_FORM_TYPES)[1], b"xl/workbook"))
                             if content and mark in content), "")
        if content is None:
            content, content_type = fetch(item["url"].split("#")[0])
        if item.get("form_pages"):
            return "pdf", _cut_pages(content, item["form_pages"])
    except Exception:  # 學校網站連不上、逾時、檔案太大：不讓整個打包失敗
        return None, f"暫時下載不到，請自己下載：{item['url']}"
    extension = _FORM_TYPES.get((content_type or "").split(";")[0].strip().lower()) or next(
        (ext for signature, ext in _FORM_SIGNATURES if content.startswith(signature)), None)
    if extension is None:
        return None, f"下載到的不是文件檔，請自己下載：{item['url']}"
    return extension, content


def _blank_and_filled(item, fetch, year, student, program):
    """(副檔名, 空白表或原因, 帶好資料的那一份或 None)。管理員核准過 Word 範本的，用範本；其他照舊。"""
    from app.services import word_template
    template = word_template.approved(program, item) if item.get("filled_by", "student") == "student" else None
    if template:
        values = word_template.values_for(template, student, program)
        return ("docx", word_template.render(template["content"], template["fields"], {}),
                word_template.render(template["content"], template["fields"], values) if values else None)
    extension, content = _school_form(item, fetch, year)
    return extension, content, school_form_fill.fill(item["label"], content, student, program) if extension else None


def blank_pdf(program, number):
    """線上填要用的空白表：回傳 (內容, 拿不到的原因)。第一次從學校網站拿，存一份，之後不用再連。"""
    item = required_forms(program)["items"][number - 1]
    extension, content = _school_form(item, fetch_url, program.admission_year)
    if extension != "pdf":
        return None, content if extension is None else "學校給的不是 PDF，請下載原始檔填寫"
    if school_form_store.load(program.admission_year, item["url"], item.get("form_pages")) is None:
        school_form_store.save(program.admission_year, item["url"], item.get("form_pages"), content)
    return content, None


# 單獨打開一張學校指定表件（備審準備頁的「用這張表帶入我的資料」）
# 功能 S-60｜共用程式
def school_form(student, program, number, fetch=None):
    """number 從 1 開始；沒有這張表、或不是學生自己填的，回傳 None。"""
    forms = required_forms(program)
    items = forms["items"] if forms else ()
    if not 1 <= number <= len(items) or items[number - 1].get("filled_by", "student") != "student":
        return None
    item = items[number - 1]
    extension, content, filled = _blank_and_filled(item, fetch or fetch_url, None if fetch else program.admission_year, student, program)
    if extension is None:
        return {"error": content}
    mimetypes = {"pdf": "application/pdf", "doc": "application/msword",
                 "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 **{ext: mime for mime, ext in _FORM_TYPES.items()}}
    return {"error": None, "filled": bool(filled), "content": filled or content, "extension": extension,
            "mimetype": mimetypes.get(extension, "application/octet-stream"),
            "name": f"{_safe(program.school_name)}_{_safe(item['label'])}{'_已帶入你的資料' if filled else ''}.{extension}"}


_CLOUD_MIMES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf",
                "doc": "application/msword", "odt": "application/vnd.oasis.opendocument.text",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


# 「存到我的雲端」要放的檔案（備審 Word、學校的空白原表、系統帶好資料的草稿）
# 功能 S-60 備審資料打包 ZIP｜共用程式
def cloud_files(student, program, fetch=None):
    """回傳 (檔案清單, 沒放進去的原因)。檔案是 {"name", "data", "mime"}。

    使用者 2026-12-14 決定：學校指定的表由學生拿官方原檔自己填，放在學生自己的雲端；
    系統不收填好的表，所以這裡只有「系統做的備審」和「學校的空白原表」，沒有學生另外填的東西。
    """
    from app.services.package_service import build_package_docx
    stored_year = None if fetch else program.admission_year
    fetch = fetch or fetch_url
    files = [{"name": f"備審資料-{_safe(program.school_name)}-{_safe(program.department_name)}.docx",
              "data": build_package_docx(student, program).getvalue(), "mime": _CLOUD_MIMES["docx"]}]
    skipped = []
    forms = required_forms(program)
    for number, item in enumerate(forms["items"] if forms else [], start=1):
        extension, result, filled = _blank_and_filled(item, fetch, stored_year, student, program)
        if extension is None:
            skipped.append(f"{item['label']}：{result}")
            continue
        mime = _CLOUD_MIMES.get(extension, "application/octet-stream")
        files.append({"name": f"學校指定表件{number:02d}_{_safe(item['label'])}_空白原表.{extension}", "data": result, "mime": mime})
        if filled:
            files.append({"name": f"學校指定表件{number:02d}_{_safe(item['label'])}_已帶入你的資料.{extension}", "data": filled, "mime": mime})
    return files, skipped


def _kept_documents(student, required, skipped):
    """已確認、而且裡面的資料學生願意放的原始檔。"""
    documents = (SourceDocument.query.filter_by(owner_id=student.id, status="confirmed")
                 .order_by(SourceDocument.id).all())
    kept, waiting = [], waiting_document_ids(student.id)
    for document in documents:
        if document.document_type == "transcript":
            rows = LearningCourseRecord.query.filter_by(student_id=student.id, source_document_id=document.id,
                                                        confirmation_status="confirmed").all()
            hidden = len(rows) - len(package_exclusion.keep_courses(rows, required))
        else:
            rows = CredentialRecord.query.filter_by(student_id=student.id, source_document_id=document.id,
                                                    confirmation_status="confirmed").all()
            hidden = len(rows) - len(package_exclusion.keep_credentials(rows, required))
        if not rows:  # 這份檔案沒有任何已確認的資料
            if document.id in waiting:
                skipped.append(f"{document.display_name}：姓名或學號和帳號不一樣，導師確認後才會放")
            continue
        if hidden:
            skipped.append(f"{document.display_name}：裡面有你選擇不放進備審的資料，原始檔沒有放")
            continue
        kept.append(document)
    return kept


def _excluded_mentions(student, required, content):
    """自傳裡提到、但學生選擇不放進備審的經歷與證照名稱（B24 2026-11-16 實測）。"""
    text = "\n".join(paragraph.get("text", "") for paragraph in content.get("paragraphs", []))
    portfolios = Portfolio.active().filter_by(student_id=student.id, status="confirmed").all()
    credentials = CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    names, kept = [], []
    for record in portfolios:
        kept_flag = package_exclusion.is_kept(record, package_exclusion.portfolio_keys(record), required)
        (kept if kept_flag else names).append(record.title)
    for record in credentials:
        (kept if package_exclusion.is_kept(record, ("credential",), required) else names).append(record.credential_name)
    # 有放的資料名稱先拿掉：排除「資料庫應用」時，自傳寫的「資料庫應用乙級」（有放）不算提到
    for name in sorted({name for name in kept if name}, key=len, reverse=True):
        text = text.replace(name, "\0")
    return [name for name in dict.fromkeys(names) if name and name in text]


# 讀寫的資料表：課程與畢業規則、證照成果、課程規劃科目、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果……
# 功能 S-59、S-60｜共用程式
def build_zip(student, program, fetch=None):
    """回傳 (BytesIO, 清單)。清單是 {"included": [...], "skipped": [...], "notes": [...]}。
    fetch 是下載學校指定表件用的函式，測試時換成假的，不真的連線。"""
    stored_year = None if fetch else program.admission_year     # 測試用假下載時不看系統裡存的檔案
    fetch = fetch or fetch_url
    required = package_exclusion.required_keys(program)
    root = root_name(program)
    included, skipped, notes, used = [], [], [], set()
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        def add(path, data, label):
            name, index = path, 1
            while name in used:  # 同名檔案加編號，不互相蓋掉
                stem, dot, extension = path.rpartition(".")
                index += 1
                name = f"{stem}_{index}.{extension}" if dot else f"{path}_{index}"
            used.add(name)
            archive.writestr(f"{root}/{name}", data)
            included.append(label)

        def add_stored(path, location, label):
            try:
                data = storage_service.read_bytes(location)
            except storage_service.StorageUnavailable:
                skipped.append(f"{label}：檔案暫時拿不到，沒有放")
                return
            add(path, data, label)

        add("01_備審資料.docx", build_package_docx(student, program).getvalue(), "備審資料 Word")

        draft = autobiography_service.latest_draft(student, program)
        if draft:
            content = draft.content_json
            editor = db.session.get(User, content["editor_id"]) if content.get("editor_id") else None
            version = autobiography_service.version_of(draft)
            add(f"02_自傳_第{version}版.docx", autobiography_backup.build_docx(student, program, content, editor),
                f"自傳第 {version} 版")
            for name in _excluded_mentions(student, required, content):
                notes.append(f"自傳第 {version} 版提到「{name}」，但你選擇不把它放進備審；"
                             "自傳是你自己的文字，系統不會改，請自己決定要不要修改")
        else:
            skipped.append("自傳：還沒有草稿")

        for document in _kept_documents(student, required, skipped):
            add_stored(f"03_成績單與證照原始檔/{_safe(document.display_name)}", document.file_path,
                       f"原始檔：{document.display_name}")

        portfolios = (Portfolio.active().filter_by(student_id=student.id, status="confirmed")
                      .order_by(Portfolio.id).all())
        records = package_exclusion.keep_portfolios(portfolios, required)
        for record in portfolios:
            if record in records:
                continue
            for evidence in record.evidence_items:
                if evidence.file_path and evidence.is_available:
                    skipped.append(f"佐證：{record.title}／{evidence.display_name}：這筆經歷你選擇不放進備審，佐證沒有放")
        link_rows = []
        for record in records:
            for evidence in record.evidence_items:
                if evidence.external_url and evidence.is_available:
                    link_rows.append("｜".join(_link_field(value) for value in
                                              (record.title, evidence.display_name, evidence.external_url)))
                    included.append(f"作品連結：{record.title}／{evidence.display_name}：{evidence.external_url}")
                    continue
                if not evidence.file_path or not evidence.is_available:
                    continue
                add_stored(f"04_經歷佐證/{_safe(record.title)}/{_safe(evidence.display_name)}", evidence.file_path,
                           f"佐證：{record.title}／{evidence.display_name}")

        forms = required_forms(program)
        for number, item in enumerate(forms["items"] if forms else [], start=1):
            extension, result, filled = _blank_and_filled(item, fetch, stored_year, student, program)
            if extension is None:
                skipped.append(f"學校指定表件：{item['label']}：{result}")
                continue
            add(f"05_學校指定表件/{number:02d}_{_safe(item['label'])}.{extension}", result,
                f"學校指定表件：{item['label']}（{program.school_name}提供的原始空白表，請填寫後繳交）")
            if filled:   # 會填的表另外給一份帶好資料的；空白原表照樣附上
                add(f"05_學校指定表件/{number:02d}_{_safe(item['label'])}_已帶入你的資料.{extension}", filled,
                    f"學校指定表件：{item['label']}（已帶入你已確認的資料）")
                notes.append(f"「{item['label']}_已帶入你的資料」是系統用學校原始表格帶入你已確認的資料做成的草稿："
                             "請逐項核對；身分證字號、報名編號、勾選、補充說明這類空著的欄位要自己填，印出後親筆簽名")

        for item in required_documents(program):
            notes.append(f"{program.school_name}規定{'要繳' if item['is_required'] else '可以繳'}：{item['label']}"
                         f"{'（' + item['page_label'] + '）' if item['page_label'] else ''}，請確認已經準備")

        if link_rows:  # 一行一筆「經歷標題｜連結名稱｜網址」；沒有連結就不放這個檔
            archive.writestr(f"{root}/連結清單.txt", "\r\n".join(link_rows) + "\r\n")

        now = datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M")
        lines = [f"備審資料打包｜{program.school_name} {program.department_name}", f"產生時間：{now}（台北時間）", "",
                 "只包含你已確認、而且沒有選擇「不放進備審」的資料。正式規定以當年度招生簡章為準。", "",
                 "已放入："] + [f"- {item}" for item in included]
        if skipped:
            lines += ["", "沒有放入："] + [f"- {item}" for item in skipped]
        if notes:
            lines += ["", "請注意："] + [f"- {item}" for item in notes]
        archive.writestr(f"{root}/清單.txt", "\r\n".join(lines) + "\r\n")

    buffer.seek(0)
    return buffer, {"included": included, "skipped": skipped, "notes": notes}
