"""證照姓名比對（2026-12-17 使用者決定；12-03 評審問「拿別人的證照上傳，系統認得出來嗎」）。

和去識別化不衝突：
- 比對只在我們自己的主機做，用的是本機文字辨識已經讀到的字，不會送到外部 AI。
- 這裡只回傳比對結果（一致／差一個字／不一致／讀不到），不回傳證照上的姓名，也不另外存進資料庫；每次打開頁面當場比。
- 只提醒、不擋儲存（上傳防呆規定第 11 條）：電腦可能讀錯字，最後由學生和導師看原檔確認。
- 2026-12-24 組員決定（回報 F-136）：姓名「不一致」的證照照樣可以存，但狀態是「待導師確認」（awaiting_teacher），
  導師看過原圖按「是本人的」之前，不算進準備度、畢業門檻、備審和自傳。差一個字、讀不到的維持只提醒。
- 2026-12-24 成績單也比（回報 F-279）：比表頭的姓名和學號。辨識當下比完只存結果（name_check），
  表頭讀到的姓名學號不存；不符的成績不會蓋掉學生原本的成績，導師確認後才併進去。
"""
import re

from app.services.credential_analysis import traditional_text

MESSAGES = {
    "match": "證照上的姓名和帳號姓名一致。",
    "similar": "證照上的姓名和帳號姓名差一個字，可能是電腦讀錯字，也可能不是本人的證照，請對照原圖。",
    "mismatch": "證照上的姓名和帳號姓名不一樣，請確認沒有傳到別人的證照。儲存後要等導師看過原圖確認，才會算進準備度和畢業門檻。",
    "verified": "證照上的姓名和帳號姓名不一樣，導師已看過原圖，確認是本人的證照。",
    "unreadable": "電腦讀不到證照上的姓名（英文證照、照片不清楚或姓名被遮住時會這樣），請對照原圖確認是本人的證照。",
    "manual": "這份是手動登錄，電腦沒有比對姓名，請對照原圖確認是本人的證照。",
}
SHORT_LABELS = {"match": "姓名一致", "similar": "姓名差一個字", "mismatch": "姓名不一致", "verified": "導師已確認本人",
                "unreadable": "讀不到姓名", "manual": "未比對姓名"}
TONES = {"match": "ok", "similar": "warn", "mismatch": "warn", "verified": "ok", "unreadable": "muted", "manual": "muted"}

AWAITING = "awaiting_teacher"        # CredentialRecord.confirmation_status：姓名不符、等導師確認
VERIFIED_KEY = "name_verified_by"    # 記在辨識結果裡：哪位導師看過原圖
_CJK = "\u4e00-\u9fff"
_NAME = re.compile(f"[{_CJK}]{{2,4}}")
_LEVEL = re.compile(r"[甲乙丙丁單]級")
_HIDDEN = "○〇●*＊"
_LABELLED = re.compile(f"姓名[:：]?([{_CJK}{re.escape(_HIDDEN)}]{{2,4}})")
_SENTENCE = re.compile(f"茲(?:證明|頒給|頒發)?([{_CJK}]{{2,4}}?)(?:同學|先生|小姐|女士|君)")


_STUDENT_NO = re.compile(r"學號[:：]?([0-9A-Za-z]{8,10})")


def _clean(text):
    """去掉括號註記（例如「王小明（僅為測試資料）」）與空白，簡體讀法轉成繁體再比。"""
    text = re.sub(r"[（(].*?[）)]", "", str(text or ""))
    return re.sub(r"\s", "", traditional_text(re.sub(r"\s", "", text)) or "")


def _center(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _candidates(words):
    """找出「應該是持證人姓名」的字。words：[(整理過的字, 位置)]。"""
    found = []
    for text, box in words:
        labelled = _LABELLED.search(text) or _SENTENCE.search(text)
        if labelled:
            found.append(labelled.group(1))
        elif re.fullmatch(r"姓名[:：]?", text):
            # 標籤和姓名被讀成兩塊：取同一列右邊最近的一塊
            height = box[3] - box[1]
            right = [(other[0], value) for value, other in words
                     if other[0] >= box[2] - height * .3 and abs(_center(other)[1] - _center(box)[1]) < height * .7]
            if right:
                value = min(right)[1]
                if re.fullmatch(f"[{_CJK}{re.escape(_HIDDEN)}]{{2,4}}", value):
                    found.append(value)
        elif _LEVEL.fullmatch(text) and any("技術士" in value or "術士證" in value for value, _ in words):
            # 技術士證沒有「姓名」兩個字：姓名印在照片下方、「丙級」的正上方
            height = box[3] - box[1]
            above = [(box[1] - other[3], value) for value, other in words
                     if _NAME.fullmatch(value) and "級" not in value
                     and other[0] < box[2] and other[2] > box[0]
                     and _center(other)[1] < _center(box)[1] and box[1] - other[3] < height * 1.5]
            if above:
                found.append(min(above)[1])
    return found


def _one_edit(first, second):
    """兩個名字只差一個字（換一個、多一個或少一個）。"""
    if len(first) == len(second):
        return sum(a != b for a, b in zip(first, second)) == 1
    short, long = sorted((first, second), key=len)
    return len(long) - len(short) == 1 and any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def compare_page(words, expected_name):
    """比對一頁；words 是本機辨識的字塊（text、bbox）。回傳 match／similar／mismatch／unreadable。"""
    name = _clean(expected_name)
    cleaned = [(_clean(word.get("text")), word.get("bbox") or [0, 0, 0, 0]) for word in words or []]
    cleaned = [(text, box) for text, box in cleaned if text]
    if len(name) < 2 or not cleaned:
        return "unreadable"
    if any(text == name or (len(name) >= 3 and name in text) for text, _ in cleaned):
        return "match"
    candidates = [value for value in _candidates(cleaned) if not any(mark in value for mark in _HIDDEN)]
    if not candidates:
        return "unreadable"
    if name in candidates:
        return "match"
    if len(name) >= 3 and any(_one_edit(value, name) for value in candidates):
        return "similar"
    return "mismatch"


def compare_transcript(words, student):
    """比成績單表頭：學號差兩碼以上、或姓名不一致，就是不符；學號一樣但姓名對不上時只提醒（電腦常讀錯字）。"""
    profile = student.student_profile
    own = _clean((profile.student_no if profile else None) or student.username).upper()
    name = compare_page(words, student.display_name)
    numbers = [m.group(1).upper() for m in (_STUDENT_NO.search(_clean(w.get("text"))) for w in words or []) if m]
    if not own.isdigit():
        numbers = [n for n in numbers if n == own]  # 帳號沒有數字學號（例如示範帳號）時不拿學號判斷不符，只看姓名
    else:
        numbers = [n for n in numbers if n.isdigit()]  # 讀出英文字母就是沒讀清楚（例如 5 讀成 S），不拿來判斷不符
    if not numbers:
        return name
    if any(n == own or len(own) >= 8 and n.startswith(own) for n in numbers):  # 學號後面可能黏到「114學年度」
        return "similar" if name == "mismatch" else "match"
    if any(_one_edit(n, own) for n in numbers):  # 讀錯、多讀或少讀一碼
        return "mismatch" if name == "mismatch" else "similar"
    return "mismatch"


# 功能 S-31｜共用程式
def seal_identity(result, student):
    """辨識完成、存檔前：比對表頭的姓名學號，只留下比對結果，讀到的姓名學號丟掉。"""
    result = dict(result or {})
    pages = result.pop("identity_words", None) or []
    if result.get("document_type") == "transcript" and pages:
        found = [compare_transcript(words, student) for words in pages]
        result["name_check"] = next((key for key in ("mismatch", "similar", "match") if key in found), "unreadable")
    return hide_identity(result) if result.get("document_type") == "transcript" else result


_NAME_TEXT = re.compile(f"(姓\\s*名\\s*[:：]?\\s*)[{_CJK}](?:\\s*[{_CJK}]){{1,3}}")
_NUMBER_TEXT = re.compile(r"(學\s*號\s*[:：]?\s*)[0-9A-Za-z]{6,12}")


# 功能 S-31｜共用程式
def hide_identity(result):
    """找不到表格框線的成績單會留整頁文字：把「姓名」「學號」後面的內容遮掉再存。"""
    names = set()

    def hide(text):
        text = _NUMBER_TEXT.sub(r"\1（已遮蔽）", _NAME_TEXT.sub(r"\1（已遮蔽）", str(text or "")))
        for value in names:
            text = text.replace(value, "（已遮蔽）")
        return text
    pages = []
    for page in result.get("ocr_evidence") or []:
        words = [(_clean(w.get("text")), w.get("bbox") or [0, 0, 0, 0]) for w in page.get("words") or []] if isinstance(page, dict) else []
        # 標籤和內容被讀成兩塊：同一列右邊最近的那一塊也要遮
        names.update(value for value in _candidates(words) if len(value) >= 2)
        for text, box in words:
            if re.fullmatch(r"學號[:：]?", text):
                right = [(o[0], v) for v, o in words if o[0] >= box[2] - 3 and abs(_center(o)[1] - _center(box)[1]) < (box[3] - box[1]) * .7]
                if right and re.fullmatch(r"[0-9A-Za-z]{6,12}", min(right)[1]):
                    names.add(min(right)[1])
    for page in result.get("ocr_evidence") or []:
        if isinstance(page, dict):
            page = {key: hide(value) if key in ("text", "raw_text") else value for key, value in page.items()}
            if page.get("words"):
                page["words"] = [{**w, "text": hide(w.get("text"))} for w in page["words"]]
        pages.append(page)
    if pages:
        result["ocr_evidence"] = pages
    if isinstance(result.get("raw_text"), str):
        result["raw_text"] = hide(result["raw_text"])
    return result


# 讀寫的資料表：證照成果、課程與成績紀錄
# 功能 S-31、T-10｜共用程式
def waiting_document_ids(student_id):
    """這位學生還在等導師確認姓名的文件編號。"""
    from app.extensions import db
    from app.models import CredentialRecord, LearningCourseRecord
    return {row[0] for model in (CredentialRecord, LearningCourseRecord)
            for row in db.session.query(model.source_document_id).filter_by(student_id=student_id, confirmation_status=AWAITING)}


def _transcript_text(text):
    return text.replace("（英文證照、照片不清楚或姓名被遮住時會這樣）", "（照片不清楚或表頭沒拍到時會這樣）").replace(
        "證照上的姓名和帳號姓名", "成績單上的姓名或學號和帳號").replace("證照", "成績單")


# 功能 S-31｜共用程式
def waiting_message(document):
    text = "證照上的姓名和帳號姓名不一樣，要等導師看過原圖確認，才會算進準備度和畢業門檻。"
    return _transcript_text(text) if document.document_type == "transcript" else text


# 功能 S-31、T-10｜共用程式
def check_document(document, student):
    """回傳 {"status", "label", "message", "tone", "waiting"}；不是證照或成績單、還沒辨識或示範文字時回傳 None。
    waiting：真的有紀錄在等導師，導師頁的按鈕看這個（帳號姓名後來改對，比對會變一致，但紀錄還在等）。"""
    checked = _check(document, student)
    if checked:
        checked["waiting"] = document.status == "confirmed" and document.id in waiting_document_ids(document.owner_id)
    return checked


def _check(document, student):
    extraction = document.extraction
    if document.document_type == "transcript":
        status = ((extraction.result_json or {}).get("name_check")
                  if extraction and document.status in ("extracted", "confirmed") else None)
        if status not in MESSAGES:
            return None  # 2026-12-24 以前辨識的成績單沒有比過，重新辨識才會有
        if status == "mismatch" and extraction.result_json.get(VERIFIED_KEY):
            status = "verified"
        label = {"mismatch": "姓名或學號不一致", "match": "姓名學號一致"}.get(status, SHORT_LABELS[status])
        return {"status": status, "label": label, "message": _transcript_text(MESSAGES[status]), "tone": TONES[status]}
    if document.document_type != "credential" or extraction is None or extraction.provider in ("fake", "demo"):
        return None
    pages = (extraction.result_json or {}).get("ocr_evidence") or []
    if extraction.provider == "manual":
        status, unread = "manual", 0
    elif document.status not in ("extracted", "confirmed"):
        return None
    else:
        results = [compare_page(page.get("words"), student.display_name) for page in pages]
        # 多頁時有一頁不一致就提醒；其他頁讀不到（例如證照背面）另外說明
        status = next((key for key in ("mismatch", "similar", "match") if key in results), "unreadable")
        unread = results.count("unreadable") if status != "unreadable" else 0
    if status == "mismatch" and (extraction.result_json or {}).get(VERIFIED_KEY):
        status = "verified"
    message = MESSAGES[status] + (f"另外有 {unread} 頁讀不到姓名，請看原圖。" if unread else "")
    return {"status": status, "label": SHORT_LABELS[status], "message": message, "tone": TONES[status]}


# 功能 S-31｜共用程式
def confirmation_status(document, student):
    """學生確認證照或成績單時要存的狀態：不一致先等導師，其他照舊直接確認。"""
    checked = _check(document, student)
    return AWAITING if checked and checked["status"] == "mismatch" else "confirmed"


# 讀寫的資料表：證照成果、課程與成績紀錄
# 功能 T-10｜共用程式
def awaiting_count(students):
    """這些學生裡，還有幾份證照或成績單等導師確認姓名。回傳（份數, 第一位學生的編號）。"""
    from app.models import CredentialRecord, LearningCourseRecord, SourceDocument
    ids = [student.id for student in students]
    waiting = {}
    for model in (CredentialRecord, LearningCourseRecord) if ids else ():
        # 學生又按「重新辨識」、還沒再確認的先不催導師，等學生確認完再看
        for row in (model.query.join(SourceDocument, SourceDocument.id == model.source_document_id)
                    .filter(model.student_id.in_(ids), model.confirmation_status == AWAITING, SourceDocument.status == "confirmed")):
            waiting[row.source_document_id] = row.student_id
    return len(waiting), (waiting[min(waiting)] if waiting else None)


# 讀寫的資料表：證照成果、課程與成績紀錄、文件辨識結果
# 功能 T-10｜共用程式
def verify_by_teacher(document, teacher):
    """導師看過原圖，確認是本人的：這份文件的證照、成績改成已確認。回傳（改了幾筆, 被取代的舊成績），不在這裡 commit。"""
    from app.extensions import db
    from app.models import CredentialRecord, LearningCourseRecord
    from app.services.graduation_check_service import course_term_key
    rows = CredentialRecord.query.filter_by(source_document_id=document.id, confirmation_status=AWAITING).all()
    for row in rows:
        row.confirmation_status = "confirmed"
    courses = LearningCourseRecord.query.filter_by(source_document_id=document.id, confirmation_status=AWAITING).all()
    profile = document.owner.student_profile
    year = profile.admission_year if profile else None
    own, replaced = {}, []
    if courses:
        for course in LearningCourseRecord.query.filter_by(student_id=document.owner_id, confirmation_status="confirmed"):
            own.setdefault(course_term_key(course, year), course)
    for course in courses:
        key = course_term_key(course, year)
        old = own.get(key) if key is not None else None
        if old is None:
            course.confirmation_status = "confirmed"
            if key is not None:
                own[key] = course  # 同一份裡重複的同一門課，後面的更新前一筆，不會變兩筆
            continue
        # 同一學期同一門課已經有了：和學生自己重傳成績單一樣，更新原本那一筆，不多一筆；舊分數留在操作紀錄
        if old.score != course.score:
            replaced.append({"course": old.course_name, "old_score": float(old.score) if old.score is not None else None,
                             "old_document_id": old.source_document_id})
        for field in ("source_document_id", "school_year", "semester", "grade_level", "course_name",
                      "normalized_course_name", "credits", "score", "status_mark", "makeup_season", "course_mark"):
            setattr(old, field, getattr(course, field))
        db.session.delete(course)
    if rows or courses:
        document.extraction.result_json = {**(document.extraction.result_json or {}), VERIFIED_KEY: teacher.id}
    return len(rows) + len(courses), replaced
