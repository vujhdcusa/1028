"""備審一鍵打包（使用者 2026-11-13）：一個校系一個壓縮檔，可以下載或寄到學生自己的信箱。

壓縮檔內容（最外層一個資料夾「備審資料_校名科系」）：
- 01_備審資料.docx：和「下載 Word」同一份。
- 02_自傳_第N版.docx：最新一版自傳（還沒寫就沒有）。
- 03_成績單與證照原始檔／：學生上傳、已確認的原始檔。
- 04_經歷佐證／<經歷標題>／：已確認經歷的佐證檔。
- 05_學校指定表件／：簡章指定、學校提供的原始空白表（2026-12-12 指導老師：格式要用學校的）。
  打包時從學校官方網站（.edu.tw、.gov.tw）下載；下載不到就不放，在清單寫下載網址請學生自己下載。
  系統會填的表（目前只有北商表 A）另外附一份「已帶入你的資料」，規則見 school_form_fill.py。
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

from app.models import CredentialRecord, LearningCourseRecord, Portfolio, SourceDocument, User
from app.extensions import db
from app.services import (autobiography_backup, autobiography_service, package_exclusion, school_form_fill,
                          storage_service)
from app.services.admission_agent_service import fetch_url, official_url
from app.services.admission_required_forms import required_forms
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


def _school_form(item, fetch):
    """下載一份學校指定表件，回傳 (副檔名, 內容)；不能放就回傳 (None, 原因)。"""
    if not item.get("url"):
        return None, "學校沒有提供下載網址，請依簡章附錄自行準備"
    if not official_url(item["url"]):
        return None, f"下載網址不是學校或政府網站，沒有自動下載，請自己確認後下載：{item['url']}"
    try:
        content, content_type = fetch(item["url"])
    except Exception:  # 學校網站連不上、逾時、檔案太大：不讓整個打包失敗
        return None, f"暫時下載不到，請自己下載：{item['url']}"
    extension = _FORM_TYPES.get((content_type or "").split(";")[0].strip().lower()) or next(
        (ext for signature, ext in _FORM_SIGNATURES if content.startswith(signature)), None)
    if extension is None:
        return None, f"下載到的不是文件檔，請自己下載：{item['url']}"
    return extension, content


def _kept_documents(student, required, skipped):
    """已確認、而且裡面的資料學生願意放的原始檔。"""
    documents = (SourceDocument.query.filter_by(owner_id=student.id, status="confirmed")
                 .order_by(SourceDocument.id).all())
    kept = []
    for document in documents:
        if document.document_type == "transcript":
            rows = LearningCourseRecord.query.filter_by(student_id=student.id, source_document_id=document.id,
                                                        confirmation_status="confirmed").all()
            hidden = len(rows) - len(package_exclusion.keep_courses(rows, required))
        else:
            rows = CredentialRecord.query.filter_by(student_id=student.id, source_document_id=document.id,
                                                    confirmation_status="confirmed").all()
            hidden = len(rows) - len(package_exclusion.keep_credentials(rows, required))
        if not rows:
            continue  # 這份檔案沒有任何已確認的資料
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
            extension, result = _school_form(item, fetch)
            if extension is None:
                skipped.append(f"學校指定表件：{item['label']}：{result}")
                continue
            add(f"05_學校指定表件/{number:02d}_{_safe(item['label'])}.{extension}", result,
                f"學校指定表件：{item['label']}（{program.school_name}提供的原始空白表，請填寫後繳交）")
            filled = school_form_fill.fill(item["label"], result, student, program)
            if filled:   # 會填的表另外給一份帶好資料的；空白原表照樣附上
                add(f"05_學校指定表件/{number:02d}_{_safe(item['label'])}_已帶入你的資料.docx", filled,
                    f"學校指定表件：{item['label']}（已帶入你已確認的資料）")
                notes.append(f"「{item['label']}_已帶入你的資料」是系統用學校原始表格帶入你已確認的資料做成的草稿："
                             "請逐項核對，個人特質、個人或小組完成的勾選、補充說明要自己填，印出後親筆簽名")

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
