"""實習履歷草稿：學生在頁面上自己貼資料、拖進格子、貼圖，存起來（老師可以看），再下載學校格式的 Word。

- 不新增資料表：存成 LearningProfileOutput（output_type="internship_resume_draft"），每次儲存新增一筆，舊的保留。
- 系統有的資料（證照、經歷、自傳段落）只當「素材卡」給學生拖進去；沒有的（出生日期、電話、地址、操行、語文能力、
  缺曠、成績單圖片）由學生自己填、自己貼。證照圖片、競賽圖片：已確認的證照與競賽會自動依系統存檔帶入（11-26），學生可以換掉或拿掉。缺曠是學生自己輸入的數字，系統不自動帶入。
- 圖片沿用自傳貼圖的存放（autobiography_images）：本人與負責該班的導師看得到，不送 AI。
"""

import re
from copy import deepcopy
from io import BytesIO

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.shared import Cm

from app.extensions import db
from app.models import LearningProfileOutput
from app.services import autobiography_images, internship_resume as resume, package_exclusion

OUTPUT_TYPE = "internship_resume_draft"
CONDUCT = ["優", "甲", "乙", "丙", "丁"]
LANGUAGES = [("lang_en", "英語"), ("lang_ja", "日語"), ("lang_tw", "台語"), ("lang_hk", "客語")]
LEVELS = ["精通", "中等", "略懂"]
# 12-02 使用者：全部假別都要顯示（原本只有 7 種，學校總時數含心理假、疫苗假時，總計會被當成「比各項加起來還多」擋下）
from app.services.attendance_import import ABSENCE_LABELS as _ALL_ABSENCE
ABSENCE_ROWS = [*_ALL_ABSENCE, "總計"]
OLD_ABSENCE_ROWS = ["曠課", "遲到", "事假", "病假", "生理假", "公假", "喪假", "總計"]   # 12-02 以前的草稿順序
CERT_IMAGE_SLOTS = 8   # 最少顯示幾格
CONTEST_SLOTS = 8
CERT_COLUMNS = ["labor", "international", "domestic", "other"]
CERT_ROWS = 6          # 學校格式「相關證照」每欄的列數（學生可以增減）
MAX_CERT_ROWS = 9           # 再多履歷表會被擠到第二頁
MAX_GRID = 40         # 證照、競賽各最多幾格
TRANSCRIPT_MAX = 4
ADDRESS_KINDS = (("縣", "市"), ("區", "鄉", "鎮", "市"))
FIELD_LIMIT = 120


# 空白的實習履歷草稿欄位
# 功能 F-20、S-25、S-26、T-12｜共用程式
def empty():
    return {
        "period": "", "period_start": "", "period_end": "", "birth_date": "",
        "email": "", "birth": ["", "", ""], "gender": "", "phone": "", "address": ["", "", ""], "photo": "",
        "address_kinds": ["", ""],
        "conduct": "", "langs": {key: "" for key, _ in LANGUAGES},
        "certimg": [{"name": "", "image": ""} for _ in range(CERT_IMAGE_SLOTS)],
        "contest": [{"caption": "", "image": ""} for _ in range(CONTEST_SLOTS)],
        "transcript": [], "absence": {"range": "", "rows": ["" for _ in ABSENCE_ROWS], "image": ""},
        "certcells": None,   # {欄: [6 格文字]}；None＝學生還沒自己編輯過，依勾選的證照預填
        "credits": {},       # 12-01：已修習專業核心科目的學分，學生改過的格子 {"列-第幾組": "文字"}；沒改的照系統算的
        "include": {"transcript": True, "cert": True, "contest": True, "absence": True},  # 這一頁要不要放進履歷
    }


PRIVATE_KEY = "_private"  # 12-01 使用者：專五也能改，但不送導師；專五存的版本標這個，導師端略過


# 讀寫的資料表：學習歷程產出
# 功能 F-20、S-25、T-07、T-12｜共用程式
def latest_row(student, for_teacher=False):
    """最新一筆草稿。for_teacher＝True 時略過專五以後學生自己存的版本（導師看到的仍是專四最後那一份）。"""
    query = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
             .order_by(LearningProfileOutput.id.desc()))
    if not for_teacher:
        return query.first()
    return next((row for row in query.all() if not (row.content_json or {}).get(PRIVATE_KEY)), None)


# 讀寫的資料表：證照成果、學習歷程產出、學習歷程成果、使用者帳號
# 功能 F-20、S-25、T-12｜共用程式
def load(student, for_teacher=False):
    """最新草稿；沒有就是空白。缺的欄位補預設值，舊草稿改版後也不會壞。"""
    row = latest_row(student, for_teacher)
    base = empty()
    if row:
        for key, value in (row.content_json or {}).items():
            if key in base:
                base[key] = value
        base["include"] = {**empty()["include"], **(base.get("include") or {})}
        base["absence"] = _upgrade_absence(base.get("absence"))
    auto_fill_images(student, base)
    return base


def _upgrade_absence(absence):
    """舊草稿的缺曠表只有 8 格（7 種假＋總計），照名稱搬到新的位置；格數不對的補空白。"""
    absence = dict(absence or {})
    rows = list(absence.get("rows") or [])
    if len(rows) == len(OLD_ABSENCE_ROWS) and len(rows) != len(ABSENCE_ROWS):
        old = dict(zip(OLD_ABSENCE_ROWS, rows))
        rows = [old.get(label, "") for label in ABSENCE_ROWS]
    absence["rows"] = (rows + [""] * len(ABSENCE_ROWS))[:len(ABSENCE_ROWS)]
    absence.setdefault("range", "")
    absence.setdefault("image", "")
    return absence


def _blank(entries, text_key):
    return all(not entry.get(text_key) and not entry.get("image") for entry in entries)


# 讀寫的資料表：證照成果、學習歷程成果、使用者帳號
# 功能 F-20、S-25、T-12｜共用程式
def auto_images(student):
    """學生「已確認」的證照與競賽，依系統存檔路徑轉成履歷用的圖（11-26 使用者：不用一張一張上傳）。

    證照：已確認的證照紀錄 → 它的原始上傳檔（圖片或 PDF 第一頁），和備審 A4、Word 用同一個來源。
    競賽：已確認的競賽經歷 → 學生附的佐證檔（獎狀照片、PDF）。轉不成圖的略過，那格留給學生自己放。
    """
    from app.models import CredentialRecord, Portfolio
    from app.services import storage_service
    from app.services.autobiography_service import CONFIRMED_PORTFOLIO_STATUSES

    certs = []
    for record in (CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed")
                   .order_by(CredentialRecord.issue_date, CredentialRecord.id).all()):
        source = record.source_document
        path = storage_service.local_path_or_none(source.file_path) if source else None
        image = autobiography_images.import_source_once(student.id, f"doc:{source.id}", path, source.display_name) if path else None
        if image:
            certs.append({"name": resume.credential_label(record), "image": image})
    contests = []
    records = [record for record in (Portfolio.active().filter(Portfolio.student_id == student.id,
                                                              Portfolio.status.in_(CONFIRMED_PORTFOLIO_STATUSES))
                                     .order_by(Portfolio.school_year, Portfolio.semester, Portfolio.id).all())
               if "competition" in package_exclusion.portfolio_keys(record)]
    for record in records:
        for evidence in record.evidence_items:
            if evidence.deleted_at or not evidence.file_path or evidence.external_url:
                continue
            path = storage_service.local_path_or_none(evidence.file_path)
            image = autobiography_images.import_source_once(student.id, f"evidence:{evidence.id}", path,
                                                            evidence.display_name) if path else None
            if image:
                contests.append({"caption": record.title, "image": image})
                break  # 每一筆競賽放一張就好
    return certs[:MAX_GRID], contests[:MAX_GRID]


# 讀寫的資料表：原始文件
# 功能 F-20、S-25、T-12｜共用程式
def auto_transcripts(student):
    """學生上傳、已確認的成績單原檔轉成履歷用的圖（12-02 使用者：成績單頁要能依學生上傳的檔案放進來）。

    最多 TRANSCRIPT_MAX 頁：頁數超過時留最新上傳的；PDF 逐頁轉，橫的轉成直的。轉不成圖的略過。
    """
    from app.models import SourceDocument
    from app.services import storage_service

    documents = (SourceDocument.query.filter_by(owner_id=student.id, document_type="transcript", status="confirmed")
                 .order_by(SourceDocument.id.desc()).all())
    from app.services.certificate_name_check import waiting_document_ids
    waiting = waiting_document_ids(student.id)      # 姓名不符、等導師確認的不能自動放進履歷
    documents = [row for row in documents if row.id not in waiting]
    groups = []
    left = TRANSCRIPT_MAX
    for source in documents:
        if left <= 0:
            break
        path = storage_service.local_path_or_none(source.file_path)
        if not path:
            continue
        pages = []
        for number in range(left):
            image = autobiography_images.import_source_once(
                student.id, f"doc:{source.id}:p{number}:直", path, source.display_name, page=number, portrait=True)
            if not image:
                break
            pages.append(image)
            if not (source.display_name or "").lower().endswith(".pdf"):
                break  # 圖片檔只有一張
        if pages:
            groups.append(pages)
            left -= len(pages)
    return [image for pages in reversed(groups) for image in pages]  # 畫面上照上傳的先後排


# 讀寫的資料表：證照成果、學習歷程成果、原始文件、使用者帳號
# 功能 F-20、S-25、T-12｜共用程式
def auto_fill_images(student, draft):
    """證照圖片、競賽圖片、成績單那一組完全空白時（學生還沒自己放過），自動帶入；學生放過、改過的不動。"""
    if not draft.get("transcript"):
        draft["transcript"] = auto_transcripts(student)
    cert_blank = _blank(draft["certimg"], "name")
    contest_blank = _blank(draft["contest"], "caption")
    if not (cert_blank or contest_blank):
        return draft
    certs, contests = auto_images(student)
    if cert_blank and certs:
        draft["certimg"] = certs + [{"name": "", "image": ""} for _ in range(max(0, CERT_IMAGE_SLOTS - len(certs)))]
    if contest_blank and contests:
        draft["contest"] = contests + [{"caption": "", "image": ""} for _ in range(max(0, CONTEST_SLOTS - len(contests)))]
    return draft


# 讀寫的資料表：學習歷程產出
# 功能 F-20、S-25、T-12｜共用程式
def saved_choices(student, for_teacher=False):
    """上次儲存的證照、經歷、自傳文字選擇；沒有存過回傳 None。"""
    row = latest_row(student, for_teacher)
    return (row.content_json or {}).get("choices") if row else None


def _text(value):
    return (value or "").strip()[:FIELD_LIMIT]


# 12-01 使用者：「實習期間」「出生日期」改成日期欄，但要符合學校原本的日期（民國年）。
# 畫面用日期選擇器（防亂填），存檔與 Word 轉成學校格式：「中華民國115年2月23日至6月26日」「出生日期： 94 年 3 月 5 日」。
BIRTH_AGE = (12, 40)  # 出生日期合理範圍：12～40 歲
MAX_INTERNSHIP_DAYS = 366


# 功能 S-25｜共用程式
def roc(day):
    return f"{day.year - 1911}年{day.month}月{day.day}日"


# 功能 S-25｜共用程式
def roc_period(start, end):
    """學校格式的實習期間（不含「中華民國」）；同一年結束日省略年份，和學校範例一樣。"""
    if start and end:
        return f"{roc(start)}至{f'{end.month}月{end.day}日' if end.year == start.year else roc(end)}"
    return roc(start or end) if (start or end) else ""


def _iso(value):
    from datetime import date
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def birth_iso(draft):
    """日期欄要的西元日期：新草稿存 birth_date；舊草稿只有民國年月日三格，換算回西元。"""
    if draft.get("birth_date"):
        return draft["birth_date"]
    try:
        year, month, day = (int(part) for part in draft.get("birth") or [])
        from datetime import date
        return date(year + 1911, month, day).isoformat()
    except (TypeError, ValueError):
        return ""


# 功能 S-25｜共用程式
def check_dates(form):
    """存檔前檢查實習期間與出生日期；不合理丟 ValueError（中文訊息）。舊頁面沒送這些欄位就不檢查。"""
    from datetime import date
    from app.services import input_guard
    start = input_guard.parse(form.get("period_start"), "實習開始日")
    end = input_guard.parse(form.get("period_end"), "實習結束日")
    if bool(start) != bool(end):
        raise ValueError("實習期間的開始和結束日期都要填（或都不填）。")
    if start and end < start:
        raise ValueError("實習結束日不能早於開始日。")
    if start and (end - start).days > MAX_INTERNSHIP_DAYS:
        raise ValueError("實習期間最長一年，請再確認日期。")
    text = (form.get("birth_date") or "").strip()
    if text:
        birth = _iso(text)
        if birth is None or birth.isoformat() != text:
            raise ValueError("出生日期格式不對，請用日期選擇器選。")
        today = input_guard._today()
        youngest = today.replace(year=today.year - BIRTH_AGE[0]) if not (today.month == 2 and today.day == 29) else date(today.year - BIRTH_AGE[0], 2, 28)
        oldest = date(today.year - BIRTH_AGE[1], 1, 1)
        if not oldest <= birth <= youngest:
            raise ValueError(f"出生日期不合理（要在 {BIRTH_AGE[0]}～{BIRTH_AGE[1]} 歲之間），請再確認。")
    check_absence(form)
    check_credits(form)
    check_email(form)
    check_phone(form)


EMAIL_MAX = 80


# 功能 S-25｜共用程式
def check_email(form):
    """12-02 夜間走查（S1-17）：信箱填 `abc` 也能存並印進 Word。規則和備用信箱相同（backup_email）；
    空白可以（之後再填），超過 80 字或格式不對就擋下，不再默默截斷。"""
    from app.services import backup_email
    text = (form.get("email") or "").strip()
    if not text:
        return
    if len(text) > EMAIL_MAX:
        raise ValueError(f"信箱最多 {EMAIL_MAX} 個字，現在是 {len(text)} 個字。")
    if not backup_email.is_valid_address(text, EMAIL_MAX):
        raise ValueError(f"信箱格式不對（現在是「{text[:30]}」），請填像 name@gmail.com 的格式。")


ABSENCE_MAX = 9999


# 功能 S-25｜共用程式
def check_credits(form):
    """12-02 夜間走查：學分格填 -3 也能存。學分只收空白、0～20（最多一位小數），上下學期寫成 3/3。"""
    import re as _re
    for key in form:
        if _re.fullmatch(r"credit_\d{1,2}-[0-2]", key):
            text = (form.get(key) or "").strip()
            parts = text.split("/") if text else []
            if parts and not (len(parts) <= 2 and all(_re.fullmatch(r"\d{1,2}(\.\d)?", part) and float(part) <= 20
                                                      for part in parts)):
                raise ValueError(f"學分只能填 0～20 的數字（上下學期可寫成 3/3），現在有一格是「{text[:6]}」。")


def check_phone(form):
    """12-02 防呆：連絡電話只收數字、+、-、括號、#、空白，至少 6 個數字（原本什麼都能打，中文也印到履歷上）。"""
    import re
    phone = (form.get("phone") or "").strip()
    if not phone:
        return
    if not re.fullmatch(r"[0-9+\-() #]{6,30}", phone) or sum(ch.isdigit() for ch in phone) < 6:
        raise ValueError(f"連絡電話只能打數字、+、-、括號和空白（例如 0912-345-678），現在是「{phone[:20]}」。")


# 功能 S-25｜共用程式
def check_absence(form):
    """12-02 夜間防呆測試：缺曠時數後端照收 -5、「很多」、1.5，總計 100 但各項只有 5 也能存。
    每格只收空白或 0～9999 的整數；總計有填時，不能小於任一項，也不能大於各項加起來。"""
    values = {}
    for i, label in enumerate(ABSENCE_ROWS):
        text = (form.get(f"abs_{i}") or "").strip().removesuffix("節").strip()   # 畫面離開欄位時會補上「節」
        if not text:
            continue
        if not (text.isascii() and text.isdigit()) or int(text) > ABSENCE_MAX:  # 上標、全形數字也擋（12-02）
            raise ValueError(f"缺曠「{label}」只能填 0～{ABSENCE_MAX} 的整數（節數），現在是「{text[:10]}」。")
        values[label] = int(text)
    total = values.pop("總計", None)
    if total is None or not values:
        return
    if total < max(values.values()):
        raise ValueError(f"缺曠總計 {total} 比其中一項還少，請再確認。")
    if total > sum(values.values()):
        raise ValueError(f"缺曠總計 {total} 比各項加起來的 {sum(values.values())} 還多，請再確認。")


def _image(student, ref):
    ref = (ref or "").strip()
    return ref if ref and autobiography_images.image_path(student.id, ref) else ""


def _count(form, name, default, low=0, high=None):
    """證照、競賽的格子數（學生可以增加，也可以一格一格拿掉，拿光就等於整張表不放）；
    欄位沒送（舊頁面）用預設，不合理的數字夾在範圍內。"""
    try:
        value = int(form.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(low, min(value, high or MAX_GRID))


# 功能 S-25｜共用程式
def parse(form, student):
    """把表單整理成乾淨的草稿；圖片編號一律檢查是這位學生自己的。"""
    draft = empty()
    if "period_start" in form or "period_end" in form:
        start, end = _iso(form.get("period_start")), _iso(form.get("period_end"))
        draft["period_start"] = start.isoformat() if start else ""
        draft["period_end"] = end.isoformat() if end else ""
        draft["period"] = roc_period(start, end)
    else:  # 舊頁面：自由文字
        draft["period"] = _text(form.get("period"))
    draft["email"] = _text(form.get("email"))[:80]
    if "birth_date" in form:
        birth = _iso(form.get("birth_date"))
        draft["birth_date"] = birth.isoformat() if birth else ""
        draft["birth"] = [str(birth.year - 1911), str(birth.month), str(birth.day)] if birth else ["", "", ""]
    else:  # 舊頁面：民國年月日三格
        draft["birth"] = [_text(form.get(f"birth_{i}"))[:4] for i in range(3)]
    draft["gender"] = form.get("gender") if form.get("gender") in ("男", "女") else ""
    draft["phone"] = _text(form.get("phone"))
    draft["address"] = [_text(form.get(f"addr_{i}")) for i in range(3)]
    draft["address_kinds"] = [
        form.get(f"addr_kind_{i}") if form.get(f"addr_kind_{i}") in allowed else ""
        for i, allowed in enumerate(ADDRESS_KINDS)
    ]
    draft["photo"] = _image(student, form.get("photo"))
    draft["conduct"] = form.get("conduct") if form.get("conduct") in CONDUCT else ""
    draft["langs"] = {key: (form.get(key) if form.get(key) in LEVELS else "") for key, _ in LANGUAGES}
    cert_count = _count(form, "certimg_count", CERT_IMAGE_SLOTS)
    contest_count = _count(form, "contest_count", CONTEST_SLOTS)
    draft["certimg"] = [{"name": _text(form.get(f"certimg_name_{i}")), "image": _image(student, form.get(f"certimg_image_{i}"))}
                        for i in range(cert_count)]
    draft["contest"] = [{"caption": _text(form.get(f"contest_caption_{i}")), "image": _image(student, form.get(f"contest_image_{i}"))}
                        for i in range(contest_count)]
    draft["transcript"] = autobiography_images.clean_ids(student.id, form.getlist("transcript_image"))[:TRANSCRIPT_MAX]
    if "certcells_present" in form:
        rows = _count(form, "certrows", CERT_ROWS, low=1, high=MAX_CERT_ROWS)
        draft["certcells"] = {key: [_text(form.get(f"cert_{key}_{n}")) for n in range(rows)] for key in CERT_COLUMNS}
    # 12-01 使用者：學分格要可以修改。只存和系統算的不一樣的格子，成績之後更新時沒改過的格子仍會跟著變
    draft["credits"] = {}
    for key in form:
        if key.startswith("credit_") and re.fullmatch(r"credit_\d{1,2}-[0-2]", key):
            cell = key[len("credit_"):]
            value = _text(form.get(key))[:6]
            if value != _text(form.get(f"credit_default_{cell}")):
                draft["credits"][cell] = value
    if "inc_present" in form:
        draft["include"] = {key: bool(form.get(f"inc_{key}")) for key in draft["include"]}
    draft["absence"] = {
        "range": _text(form.get("abs_range")),
        "rows": [_text(form.get(f"abs_{i}"))[:6] for i in range(len(ABSENCE_ROWS))],
        "image": _image(student, form.get("abs_image")),
    }
    return draft


# 讀寫的資料表：學習歷程產出
# 功能 S-25、S-26｜共用程式
def save(student, draft, choices=None, private=False):
    """存成新的一筆；choices 是證照與自傳的選擇（internship_resume.read_choices 的結果）。
    private＝True（專五以後）：只有學生自己看得到，不送導師。"""
    content = dict(draft)
    if private:
        content[PRIVATE_KEY] = True
    if choices is not None:
        content["choices"] = {
            "credentials": [{"id": c["id"], "column": c["column"]} for c in choices["credentials"]],
            "experiences": [{"id": e["id"], "section": e["section"]} for e in choices["experiences"]],
            "texts": choices["texts"],
            "bio_mode": choices.get("bio_mode", "guided"),
            "extras": choices.get("extras", []),   # 12-01：學生自己加的段落
        }
    row = LearningProfileOutput(student_id=student.id, output_type=OUTPUT_TYPE, content_json=content, source_snapshot_json={})
    db.session.add(row)
    return row


FAMILY_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


# 讀寫的資料表：學生基本資料、系統設定、使用者帳號
# 功能 C-06、S-26｜共用程式
def family_paragraph(student, raw):
    """小助手把學生說的家庭生活整理成履歷用的一段。只用學生說的內容，不編；AI 不能用時原文整理後放進去。
    回傳 (文字, 說明)。外送前遮蔽自由文字並排除缺曠資料。"""
    from app.services import ai_gateway
    from app.services.ai_privacy import known_identities, outbound_payload
    from app.services.deidentify import known_values_for
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("請先說說你的家庭生活。")
    safe_text = outbound_payload(raw, (*known_values_for(student), *known_identities()))[:1200]
    raw = raw[:1200]
    from app.services import assistant_guard
    if not assistant_guard.writing_is_safe(raw):
        return raw, assistant_guard.WRITING_MESSAGE
    prompt = ("你是資管科的自傳小助手。請把學生說的家庭生活整理成一段自傳文字（第一人稱、約 100 到 200 字、語氣自然誠懇）。"
              "只能使用學生說的內容，不可以編造事實、數字或人物；不要加標題。只輸出 JSON：{\"text\": \"...\"}。\n學生說的：" + safe_text)
    try:
        ai_gateway.require("internship_resume_bio")  # G9：管理員在 AI 總覽關閉這項功能就丟 AIUnavailable，呼叫端走替代做法
        result, _provider = ai_gateway.generate_json(prompt, FAMILY_SCHEMA)
        text = str(result.get("text", "")).strip()
        if text:
            return text[:3000], "小助手已整理，請看過再改成你自己的話。"
    except Exception:  # noqa: BLE001  AI 沒開、沒金鑰或失敗都退回原文
        pass
    return raw, "AI 目前沒有開啟，先把你說的原文放進去，請自己再修。"


def has_content(draft):
    return any([draft["period"], any(draft["birth"]), draft["gender"], draft["phone"], any(draft["address"]),
                draft["photo"], draft["conduct"], any(draft["langs"].values()),
                any(c["name"] or c["image"] for c in draft["certimg"]),
                any(c["caption"] or c["image"] for c in draft["contest"]), draft["transcript"],
                draft["absence"]["range"], any(draft["absence"]["rows"]), draft["absence"]["image"]])


# 功能 S-25｜共用程式
def address_text(draft):
    city, district, rest = draft["address"]
    kinds = draft.get("address_kinds", ["", ""])
    parts = []
    for value, kind in zip((city, district), kinds):
        if value:
            suffix = "" if kind and value.endswith(kind) else kind or " "
            parts.append(value + suffix)
    return ("".join(parts) + rest).strip()


# ---------- Word ----------

def _mark(options, chosen):
    return "　".join(("■" if item == chosen else "□") + item for item in options)


def _set_text(paragraph, text):
    for run in paragraph.runs[1:]:
        run.text = ""
    if paragraph.runs:
        paragraph.runs[0].text = text
    else:
        paragraph.add_run(text)


def _picture(cell, student, ref, width_cm):
    path = autobiography_images.image_path(student.id, ref) if ref else None
    if not path:
        return False
    first = cell.paragraphs[0]
    paragraph = first if not first.text.strip() else cell.add_paragraph()
    paragraph.add_run().add_picture(str(path), width=Cm(width_cm))
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER          # 圖片在格子裡置中（和學校 PDF 一樣）
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    return True


def _hide_borders(cell, *sides):
    """把格子的某幾條邊線設成不畫（學校 PDF 照片周圍沒有這幾條線）；tcBorders 的子項照結構定義的順序排。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    properties = cell._tc.get_or_add_tcPr()
    borders = properties.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        properties.insert_element_before(borders, "w:shd", "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText",
                                         "w:vAlign", "w:hideMark")
    found = {tag: borders.find(qn(f"w:{tag}")) for tag in ("top", "left", "bottom", "right")}
    for tag in sides:
        if found[tag] is None:
            found[tag] = OxmlElement(f"w:{tag}")
        found[tag].set(qn("w:val"), "nil")
    for child in list(borders):
        borders.remove(child)
    for tag in ("top", "left", "bottom", "right"):
        if found[tag] is not None:
            borders.append(found[tag])


def _drop(element):
    """拿掉一個區塊；它前面如果是只有換頁的空段落也一起拿掉，免得多出空白頁。"""
    previous = element.getprevious()
    parent = element.getparent()
    if parent is None:
        return
    parent.remove(element)
    if previous is not None and previous.tag.endswith("}p") and not "".join(previous.itertext()).strip() \
            and previous.xpath('.//w:br[@w:type="page"]'):
        previous.getparent().remove(previous)


def _remove_unwanted_pages(document, include, transcript_table, cert_table, cert_heading, absence_anchor):
    """學生選「這一頁不放」的成績單、證照、缺曠記錄，從 Word 裡整頁拿掉（學校格式的空白表格也不留）。"""
    if not include.get("transcript", True) and transcript_table is not None:
        _drop(transcript_table)
    if not include.get("cert", True):
        for element in (cert_table, cert_heading):
            if element is not None:
                _drop(element)
    if not include.get("absence", True) and absence_anchor is not None:
        for sibling in list(absence_anchor.itersiblings()):
            if not sibling.tag.endswith("}sectPr"):
                sibling.getparent().remove(sibling)
        _drop(absence_anchor)


WPS_NS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _fill_photo_box(document, cell, student, ref):
    """學校格式的「照片」是一個畫在格子裡的方框（沒有文字框）：把照片當成方框的填滿圖，照方框比例從中間裁。
    找不到方框回傳 False，由呼叫端改放在格子裡。"""
    from docx.oxml import parse_xml
    from PIL import Image
    path = autobiography_images.image_path(student.id, ref) if ref else None
    shape = next(cell._tc.iter(WPS_NS + "wsp"), None)
    if path is None or shape is None:
        return False
    properties = shape.find(WPS_NS + "spPr")
    fill = properties.find(f"{{{A_NS}}}noFill") if properties is not None else None
    if fill is None:
        return False
    extent = next(cell._tc.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"), None)
    ratio = (int(extent.get("cx")) / int(extent.get("cy"))) if extent is not None else 3.33 / 3.76
    with Image.open(path) as source:
        image = source.convert("RGB")
    width, height = image.size
    if width / height > ratio:
        new_width = int(height * ratio)
        left = (width - new_width) // 2
        image = image.crop((left, 0, left + new_width, height))
    else:
        new_height = int(width / ratio)
        top = (height - new_height) // 2
        image = image.crop((0, top, width, top + new_height))
    data = BytesIO()
    image.save(data, "JPEG", quality=88)
    data.seek(0)
    rel_id, _ = document.part.get_or_add_image(data)
    blip = parse_xml(f'<a:blipFill xmlns:a="{A_NS}" xmlns:r="{R_NS}"><a:blip r:embed="{rel_id}"/>'
                     f'<a:stretch><a:fillRect/></a:stretch></a:blipFill>')
    properties.replace(fill, blip)
    return True


def _fill_grid(table, entries, student, image_width_cm=6.5):
    """證照圖片與競賽共用：兩格一組（圖片列＋名稱列）。格數不夠整組複製、多的整組拿掉；
    有名稱時把學校印的「證照名稱」字樣換成名稱本身（和學校 PDF 一樣只寫名稱）；單數時最後空的那格不留字樣。"""
    cells = resume._unique_cells
    kept = len(entries)
    while len(table.rows) // 2 * 2 < kept:
        last_two = [table.rows[-2]._tr, table.rows[-1]._tr]
        copies = [deepcopy(row) for row in last_two]
        table.rows[-1]._tr.addnext(copies[0])
        copies[0].addnext(copies[1])
    while kept and len(table.rows) // 2 > (kept + 1) // 2:
        for row in (table.rows[-1], table.rows[-2]):
            table._tbl.remove(row._tr)
    slots = []
    rows = table.rows
    for index in range(0, len(rows) - 1, 2):
        for column in range(len(cells(rows[index]))):
            slots.append((cells(rows[index])[column], cells(rows[index + 1])[column]))
    if kept and kept % 2 == 1 and slots:
        for cell in slots[-1]:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.text = ""
    for (image_cell, name_cell), entry in zip(slots, entries):
        if entry["image"]:
            for paragraph in image_cell.paragraphs:
                for run in paragraph.runs:
                    run.text = ""
            _picture(image_cell, student, entry["image"], image_width_cm)
        if entry["text"]:
            _set_text(name_cell.paragraphs[0], entry["text"])
            name_cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            name_cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def _page_break(document):
    paragraph = document.add_paragraph()
    paragraph.add_run().add_break(WD_BREAK.PAGE)
    return paragraph._p


def _fill_absence_table(table, values, cells):
    """12-02：學校格式的表格只有 7 種假＋總計，依「名稱」填（原本照順序填，改成全部假別後會錯位）。
    格式裡沒有的假別（心理假、產假、婚假、疫苗假）有時數才在「總計」上面插一列。"""
    from copy import deepcopy

    def label_of(row):
        row_cells = cells(row)
        return row_cells[0].text.strip() if row_cells else ""

    def put(row, value):
        row_cells = cells(row)
        if len(row_cells) > 1 and value:
            row_cells[1].paragraphs[0].add_run(value if value.endswith("節") else value + "節")

    rows = list(table.rows)[1:]
    by_label = {label_of(row): row for row in rows}
    total_row = by_label.get("總計")
    for label, value in values.items():
        if label in by_label:
            put(by_label[label], value)
        elif value and total_row is not None and rows:
            new = deepcopy(rows[0]._tr)
            total_row._tr.addprevious(new)
            from docx.table import _Row
            added = _Row(new, table)
            for cell in cells(added):
                for paragraph in cell.paragraphs:
                    for run in list(paragraph.runs):
                        run._r.getparent().remove(run._r)
            cells(added)[0].paragraphs[0].add_run(label)
            put(added, value)


def _place_absence_screenshot(document, student, ref):
    """缺曠記錄：學校空白檔在「查詢區間」下面放了一張別人的範例截圖。學生貼了自己的就換掉它（放在同一個位置、同樣寬度）；
    沒貼就把範例拿掉，免得履歷上出現不是自己的缺曠資料。"""
    caption = next((i for i, p in enumerate(document.paragraphs) if "查詢區間" in p.text), None)
    sample = None
    if caption is not None:
        sample = next((p for p in document.paragraphs[caption:] if p._p.xpath(".//wp:inline")), None)
    path = autobiography_images.image_path(student.id, ref) if ref else None
    if sample is None:
        if path:
            sample = document.add_paragraph()
        else:
            return
    for run in list(sample.runs):
        if run._r.xpath(".//w:drawing"):
            run._r.getparent().remove(run._r)
    if path:
        sample.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sample.add_run().add_picture(str(path), width=Cm(16.5))


def _finish_layout(document):
    """拿掉最後面多餘的空段落（含只有換頁的），再補一個極小的段落收尾：Word 規定表格後面要有段落，
    太大會把空白擠成多出來的一頁。"""
    from docx.oxml import parse_xml
    body = document.element.body
    children = [c for c in body if not c.tag.endswith("}sectPr")]
    while children:
        last = children[-1]
        has_drawing = any(el.tag.endswith(("}drawing", "}pict", "}AlternateContent")) for el in last.iter())
        if last.tag.endswith("}p") and not "".join(last.itertext()).strip() and not has_drawing:
            body.remove(last)
            children.pop()
            continue
        break
    tiny = parse_xml('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:pPr>'
                     '<w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>'
                     '<w:rPr><w:sz w:val="2"/></w:rPr></w:pPr></w:p>')
    body.sectPr.addprevious(tiny)


def _fit_picture(cell, student, ref, max_width_cm, max_height_cm):
    """整頁圖（成績單）：照原比例縮到放得進指定的寬高，不超出 A4。"""
    size = autobiography_images.size_of(student.id, ref) if ref else None
    if not size:
        return False
    width_cm = min(max_width_cm, max_height_cm * size[0] / size[1])
    return _picture(cell, student, ref, round(width_cm, 2))


# 功能 S-25｜共用程式
def build_docx(student, options, choices, draft):
    """先用既有的填字（核心科目、證照欄、自傳），再補學生自己填的欄位與圖片。"""
    include = draft.get("include") or {}
    if draft.get("email"):
        options = {**options, "email": draft["email"]}   # 學生在履歷頁自己填、改的信箱
    if draft.get("certcells"):
        options = {**options, "cert_rows": len(draft["certcells"].get("labor") or []) or CERT_ROWS}
    if draft.get("certcells"):  # 學生自己在「相關證照」格子打的字（或拖進去的）才算數，不再看勾選的卡片
        choices = {**choices, "credentials": [{"id": None, "name": name, "column": column}
                                              for column in CERT_COLUMNS for name in draft["certcells"].get(column, []) if name]}
    # 學生在「證照圖片」格子自己放了名稱或圖片才取代預設的名稱欄；沒放就沿用舊做法（依勾選的證照填名稱）
    if any(entry["name"] or entry["image"] for entry in draft["certimg"]):
        options = {**options, "skip_cert_slots": True}
    document = Document(resume.build_docx(options, choices))
    sheet = document.tables[0]
    cells = resume._unique_cells
    for cell_key, value in (draft.get("credits") or {}).items():  # 12-01：學生改過的學分格
        row, pair = (int(part) for part in cell_key.split("-"))
        if row < len(sheet.rows):
            target = cells(sheet.rows[row])
            if 2 * pair + 1 < len(target):
                _set_text(target[2 * pair + 1].paragraphs[0], value)
    transcript_table = document.tables[2]._tbl
    cert_table_element = document.tables[3]._tbl
    cert_heading = next((p._p for p in document.paragraphs if p.text.strip() == "證照"), None)
    absence_paragraph = resume._find_paragraph(document.paragraphs, "缺曠記錄")
    absence_anchor = absence_paragraph._p if absence_paragraph is not None else None

    period = resume._find_paragraph(document.paragraphs, "實習期間")
    if period is not None and draft["period"]:
        text = draft["period"]
        _set_text(period, f"實習期間：{'' if text.startswith('中華民國') else '中華民國'}{text}")  # 學校格式
    first = cells(sheet.rows[0])
    year, month, day = draft["birth"]
    if any((year, month, day)):
        _set_text(first[2].paragraphs[0], f"出生日期： {year or '　'} 年 {month or '　'} 月 {day or '　'} 日")
    if draft["gender"]:
        _set_text(first[3].paragraphs[0], "性別：" + _mark(["男", "女"], draft["gender"]))
    contact = cells(sheet.rows[1])
    _hide_borders(contact[0], "right", "bottom")
    if len(contact) > 1:
        _hide_borders(contact[1], "left", "bottom")
    _hide_borders(cells(sheet.rows[2])[0], "top")
    if draft["phone"]:
        phone = resume._find_paragraph(contact[0].paragraphs, "連絡電話")
        if phone is not None:
            resume._append(phone, draft["phone"])
    if draft["photo"] and len(contact) > 1:
        if not _fill_photo_box(document, contact[1], student, draft["photo"]):
            _picture(contact[1], student, draft["photo"], 3.2)
    address = address_text(draft)
    if address:
        _set_text(cells(sheet.rows[2])[0].paragraphs[0], f"地址： {address}")
    for row in sheet.rows:
        row_cells = cells(row)
        if not row_cells:
            continue
        label = row_cells[0].text.strip()
        if label == "操行平均成績" and draft["conduct"] and len(row_cells) > 1:
            _set_text(row_cells[1].paragraphs[0], _mark(CONDUCT, draft["conduct"]))
        if label == "語文能力" and any(draft["langs"].values()):
            for cell in row_cells[1:]:
                for paragraph in cell.paragraphs:
                    for key, name in LANGUAGES:
                        if paragraph.text.strip().startswith(name):
                            level = draft["langs"][key]
                            _set_text(paragraph, f"{name} " + (_mark(LEVELS, level) if level else "□精通　□中等　□略懂"))

    if draft["transcript"]:
        cell = cells(document.tables[2].rows[0])[0]
        for ref in draft["transcript"]:
            _fit_picture(cell, student, ref, 17.0, 23.0)

    kept = len(draft["certimg"])                    # 學生留下幾格（一格一格拿掉的不算）
    if kept == 0:
        include = {**include, "cert": False}        # 一格都沒留＝整張證照圖片表不放
    cert_table = document.tables[3]
    pristine = Document(str(resume.TEMPLATE))        # 競賽頁照學校證照頁的樣子做：從沒動過的格式檔複製表格與標題
    contest_pattern = deepcopy(pristine.tables[3]._tbl)
    heading_source = next((p._p for p in pristine.paragraphs if p.text.strip() == "證照"), None)
    heading_pattern = deepcopy(heading_source) if heading_source is not None else None
    _fill_grid(cert_table, [{"image": c["image"], "text": c["name"]} for c in draft["certimg"]], student)

    if draft["absence"]["range"]:
        for paragraph in document.paragraphs:
            if "查詢區間" in paragraph.text:
                _set_text(paragraph, f"（查詢區間：{draft['absence']['range']}）")
    _fill_absence_table(document.tables[4], dict(zip(ABSENCE_ROWS, draft["absence"]["rows"])), cells)
    _place_absence_screenshot(document, student, draft["absence"]["image"])

    entries = [{"image": c["image"], "text": c["caption"]} for c in draft["contest"] if c["image"] or c["caption"]] \
        if include.get("contest", True) else []
    if entries and heading_pattern is not None:
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        contest_table = Table(contest_pattern, document._body)
        _fill_grid(contest_table, entries, student)
        contest_heading = Paragraph(heading_pattern, document._body)
        _set_text(contest_heading, "競賽")
        anchor = absence_anchor
        before = [_page_break(document), contest_heading._p, contest_table._tbl, _page_break(document)]
        for element in before:
            if anchor is not None:
                anchor.addprevious(element)
            else:
                document.element.body.sectPr.addprevious(element)
    _remove_unwanted_pages(document, include, transcript_table, cert_table_element, cert_heading, absence_anchor)
    _finish_layout(document)
    stream = BytesIO()
    document.save(stream)
    stream.seek(0)
    return stream
