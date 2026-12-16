"""證照姓名比對（2026-12-17 使用者決定；12-03 評審問「拿別人的證照上傳，系統認得出來嗎」）。

和去識別化不衝突：
- 比對只在我們自己的主機做，用的是本機文字辨識已經讀到的字，不會送到外部 AI。
- 這裡只回傳比對結果（一致／差一個字／不一致／讀不到），不回傳證照上的姓名，也不另外存進資料庫；每次打開頁面當場比。
- 只提醒、不擋（上傳防呆規定第 11 條）：電腦可能讀錯字，最後由學生和導師看原檔確認。
"""
import re

from app.services.credential_analysis import traditional_text

MESSAGES = {
    "match": "證照上的姓名和帳號姓名一致。",
    "similar": "證照上的姓名和帳號姓名差一個字，可能是電腦讀錯字，也可能不是本人的證照，請對照原圖。",
    "mismatch": "證照上的姓名和帳號姓名不一樣，請確認沒有傳到別人的證照。",
    "unreadable": "電腦讀不到證照上的姓名（英文證照、照片不清楚或姓名被遮住時會這樣），請對照原圖確認是本人的證照。",
    "manual": "這份是手動登錄，電腦沒有比對姓名，請對照原圖確認是本人的證照。",
}
SHORT_LABELS = {"match": "姓名一致", "similar": "姓名差一個字", "mismatch": "姓名不一致",
                "unreadable": "讀不到姓名", "manual": "未比對姓名"}
TONES = {"match": "ok", "similar": "warn", "mismatch": "warn", "unreadable": "muted", "manual": "muted"}

_CJK = "\u4e00-\u9fff"
_NAME = re.compile(f"[{_CJK}]{{2,4}}")
_LEVEL = re.compile(r"[甲乙丙丁單]級")
_HIDDEN = "○〇●*＊"
_LABELLED = re.compile(f"姓名[:：]?([{_CJK}{re.escape(_HIDDEN)}]{{2,4}})")
_SENTENCE = re.compile(f"茲(?:證明|頒給|頒發)?([{_CJK}]{{2,4}}?)(?:同學|先生|小姐|女士|君)")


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


# 功能 S-31、T-10｜共用程式
def check_document(document, student):
    """回傳 {"status", "label", "message", "tone"}；不是證照、還沒辨識或示範文字時回傳 None。"""
    extraction = document.extraction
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
    message = MESSAGES[status] + (f"另外有 {unread} 頁讀不到姓名，請看原圖。" if unread else "")
    return {"status": status, "label": SHORT_LABELS[status], "message": message, "tone": TONES[status]}
