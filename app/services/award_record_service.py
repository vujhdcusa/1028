"""獎懲記錄：學生從學校系統下載（和成績單一樣），上傳後由 AI 逐列讀出並分類。

規則（寫在這裡，方便報告時說明）：
- 獎勵（嘉獎、小功、大功）：學生確認後才寫進「活動與經歷」，來源標示「學校獎懲記錄」。
- 懲處（警告、小過、大過等）：一律保存在 school_award_records，供備審資料使用，但不進「活動與經歷」。
  懲處不預設勾選，也不會自動放進學生的經歷列表；銷過的懲處照實保存並標示銷過欄原文。
- 已銷過的獎勵：略過，不存（銷過就不算成果）。
- 出席表現（全勤等，app/content/award_rules.json 的 default_off）：預設不勾選，學生想保留才勾。
- 分類先看 app/content/award_rules.json 的關鍵字規則（科上可自己改），比不到才用 AI 的建議，
  兩者都沒有就留空，請學生自己選。
- 「1141學期…」開頭的事由，讀成 114 學年度第 1 學期。
"""

import csv
import io
import json
import re
from difflib import SequenceMatcher
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from app.services import gemini_client
from app.services.journey_service import EXPERIENCE_CATEGORIES, LEARNING_OUTCOME_CATEGORIES

# 學校獎懲不會是實習或學習檔案，交給 AI 分類與讓學生選的類別都排除這兩種
AWARD_CATEGORIES = [key for key in EXPERIENCE_CATEGORIES if key not in LEARNING_OUTCOME_CATEGORIES]

RULES_FILE = Path(__file__).resolve().parents[1] / "content" / "award_rules.json"
MIME_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
BLANK_ROWS = 3  # 沒有 AI 時，確認頁先給幾列空白讓學生手動填

ROW_SCHEMA = {
    "type": "object",
    "properties": {
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "獎懲日期，照原文，例如 2025/12/30"},
                    "name": {"type": "string", "description": "獎懲名稱，例如 嘉獎、小功、警告"},
                    "count": {"type": "integer", "description": "數量"},
                    "reason": {"type": "string", "description": "獎懲事由，完整照抄原文，不要改寫"},
                    "revoked": {"type": "string", "description": "銷過欄位的內容，沒有就空字串"},
                    "category": {"type": "string", "enum": AWARD_CATEGORIES + ["none"],
                                 "description": "activity 活動、competition 競賽、service 服務學習、leadership 幹部經歷、award 獎狀；都不像就填 none"},
                },
                "required": ["date", "name", "count", "reason", "revoked", "category"],
            },
        },
    },
    "required": ["rows"],
}

PROMPT = """下面是一位學生從學校系統下載的「獎懲記錄查詢」，已經用 OCR 轉成文字、個資換成代號。請逐列讀出表格，每一列一筆，不要合併、不要漏列，
事由要完整照抄原文。看不清楚的字就照你看到的寫，不要自己編。
category 依事由判斷：參加比賽或得獎→competition；協助科上、服務、志工→service；班級幹部、小老師→leadership；
其他校內活動→activity；都不像→none。"""


@lru_cache(maxsize=1)
def _rules():
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


# 功能 S-06、S-07｜共用程式
def classify(reason):
    """依設定檔的關鍵字分類；比不到回傳 None。"""
    for rule in _rules()["rules"]:
        if all(word in reason for word in rule["keywords"]):
            return rule["category"]
    return None


# 功能 S-06、S-07｜共用程式
def is_default_off(reason):
    """出席表現類（例如全勤）：匯入時預設不勾選。"""
    return any(all(word in reason for word in rule["keywords"]) for rule in _rules().get("default_off", []))


# 功能 S-06、S-07｜共用程式
def parse_semester(reason, date=None):
    """「1141學期…」「111(1)…」「111（1）…」「111-1…」→ (114, 1)。

    12-03 使用者：有幾筆判斷不出來。學期代號不一定在最前面（例如「參加111(1)通識中心…」），所以開頭比不到再往句子裡找；
    事由完全沒寫學期時，用獎懲日期推：8 月到隔年 1 月是上學期、2 月到 7 月是下學期。都讀不到才回傳 (None, None)。
    """
    text = reason or ""
    match = re.match(r"\s*(\d{3})([12])", text)  # 1141學期…
    if not match:
        match = re.match(r"\s*(\d{3})\s*[(（\-－]\s*([12])\s*[)）]?", text)  # 111(1)、111-1
    if not match:
        match = (re.search(r"(?<!\d)(\d{3})\s*[(（]\s*([12])\s*[)）]", text)      # …111(1)…
                 or re.search(r"(?<!\d)(\d{3})([12])學期", text)                 # …1112學期…
                 or re.search(r"(?<!\d)(\d{3})\s*[\-－]\s*([12])(?!\d)", text))  # …111-1…
    if match and 90 <= int(match.group(1)) <= 150:  # 民國學年度的合理範圍；「2021全國競賽」這種西元年不算
        return int(match.group(1)), int(match.group(2))
    day = re.match(r"\s*(\d{4})[/.-](\d{1,2})[/.-]\d{1,2}", date or "")
    if day:
        year, month = int(day.group(1)), int(day.group(2))
        if 1 <= month <= 12 and year > 1911:
            if month >= 8:
                return year - 1911, 1      # 8～12 月：這個學年度的上學期
            if month == 1:
                return year - 1912, 1      # 1 月還在上學期
            return year - 1912, 2          # 2～7 月：下學期
    return None, None


# 功能 S-06、S-07｜共用程式
def record_key(*parts):
    """同一列獎懲記錄的指紋，用來防止重複匯入（不看學生之後怎麼改事由）。"""
    return sha256("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()


# 讀寫的資料表：系統設定
# 功能 S-06｜共用程式
def extract_rows(file_path, display_name, known=()):
    """請 AI 逐列讀出。回傳 (rows, warnings)；沒有 AI 時 rows 是空的。

    11-11 使用者規則：AI 不能讀圖片。檔案先在本機轉成文字（PDF 文字層，掃描檔或照片走系統 OCR），
    再把學生的姓名、學號等個資換成代號（known），才交給管理員設定的 AI（app/services/ai_gateway.py）。
    """
    from app.services import ai_gateway
    if not ai_gateway.ready("award_classify"):
        from app.services import ai_catalog
        if not ai_catalog.enabled("award_classify"):
            return [], [ai_gateway.DISABLED + "，請對照上方的原始檔，自己把要匯入的列填進下面的表格。"]
        return [], ["尚未接上 AI，請對照上方的原始檔，自己把要匯入的列填進下面的表格。"]
    mime_type = MIME_TYPES.get(Path(display_name).suffix.lower())
    if not mime_type:
        return [], ["這種檔案 AI 讀不了，請改傳 PDF 或照片，或自己填寫下面的表格。"]
    try:
        ai_gateway.require("award_classify")  # G9：管理員在 AI 總覽關閉這項功能就丟 AIUnavailable，呼叫端走替代做法
        result, _provider = ai_gateway.generate_json(PROMPT, ROW_SCHEMA, documents=[file_path], known=known)
    except (gemini_client.AIUnavailable, RuntimeError) as exc:  # RuntimeError：OCR 讀不了這個檔案
        return [], [f"AI 這次沒有讀出來：{exc} 你可以重新上傳，或自己填寫下面的表格。"]
    return result.get("rows") or [], []


# 功能 S-06、S-07｜共用程式
def build_draft(rows, warnings=None):
    """整理成確認頁要用的資料：獎勵給學生勾選，懲處另外保存，已銷過的獎勵略過。"""
    rewards = set(_rules()["rewards"])
    draft, punishments = [], []
    skipped_revoked = skipped_empty = 0
    for row in rows:
        reason = (row.get("reason") or "").strip()
        name = (row.get("name") or "").strip()
        revoked = (row.get("revoked") or "").strip()
        if not reason or not name:
            skipped_empty += 1
            continue
        date = (row.get("date") or "").strip()
        count = row.get("count") or 1
        school_year, semester = parse_semester(reason, date)

        if name not in rewards:
            # 懲處：照實保存（含銷過欄原文），不進活動與經歷
            punishments.append({
                "key": record_key("punishment", date, name, count, reason),
                "date": date, "name": name, "count": count, "reason": reason, "revoked": revoked,
                "school_year": school_year, "semester": semester,
            })
            continue
        if revoked:
            skipped_revoked += 1
            continue

        ai_category = row.get("category")
        category = classify(reason) or (ai_category if ai_category in AWARD_CATEGORIES else "")
        if not category and "award" in AWARD_CATEGORIES:
            # 12-03 使用者：判斷不出來的列原本顯示「請選擇」，看起來像壞掉。頁面本來就說「沒選的先放在獎狀」，
            # 所以直接預選「獎狀」，學生可以改；全勤那類仍然預設不勾選。
            category = "award"
        draft.append({
            "key": record_key("reward", date, name, count, reason),
            "date": date, "name": name, "count": count,
            "reason": reason,
            "category": category,
            "school_year": school_year or "",
            "semester": semester or "",
            "detail": f"{date} {name}{count}次".strip(),
            "include": not is_default_off(reason),
        })

    warnings = list(warnings or [])
    if skipped_revoked:
        warnings.append(f"已略過 {skipped_revoked} 筆已銷過的獎勵，這些不會存進系統。")
    if skipped_empty:
        warnings.append(f"已略過 {skipped_empty} 筆沒有事由或名稱的列。")
    if punishments:
        warnings.append(f"有 {len(punishments)} 筆懲處紀錄會保存供備審資料使用，但不會放進「活動與經歷」。")
    if any(not row["include"] for row in draft):
        warnings.append("出席表現（例如全勤）預設不勾選；如果想保留，請自己勾選。")
    if draft or punishments:
        warnings.append("AI 讀的字可能有錯，請對照原始檔逐列檢查；類別是建議，可以改。")
    return {"rows": draft, "punishments": punishments, "warnings": warnings}


SIMILAR = 0.8   # 事由相似到這個程度，就請學生確認是不是同一筆


def _plain(text):
    """比對用：去空白、標點，簡體讀法轉正體。"""
    from app.services.screenshot_reader import clean
    return re.sub(r"[\W_]+", "", clean(text))


def _record_facts(record):
    """已匯入那一筆的日期、名稱、數量。12-17 以前的獎勵沒有另外存，從當時寫進經歷的「日期 名稱N次」讀回來。"""
    if record.date or record.name:
        return record.date, record.name, record.count
    from app.extensions import db
    from app.models import Portfolio
    portfolio = db.session.get(Portfolio, record.portfolio_id) if record.portfolio_id else None
    match = re.match(r"(\S+) (\D+)(\d+)次$", (portfolio.description or "").strip()) if portfolio else None
    return (match[1], match[2], int(match[3])) if match else (None, None, None)


# 功能 S-07｜共用程式
def find_known(records, item, record_type, from_image):
    """找出已經匯入過的同一筆。回傳 (record, "same"｜"similar") 或 (None, "")。

    貼上的文字是學校原文，指紋相同才算同一筆；截圖可能讀錯一兩個字，
    所以這次或上次是截圖讀的，就改看日期、名稱、數量相同而且事由很像（12-17 使用者決定）。
    """
    for record in records:
        if record.record_type == record_type and record.record_key == item["key"]:
            return record, "same"
    facts = (item.get("date"), item.get("name"), item.get("count"))
    best, best_ratio = None, 0
    for record in records:
        if record.record_type != record_type or not all(facts) or _record_facts(record) != facts:
            continue
        if not from_image and not record_from_image(record):
            continue
        if record_type == "punishment" and re.findall(r"\d", record.reason) != re.findall(r"\d", item["reason"]):
            continue   # 懲處學生不能自己勾，數字不同就當成不同筆，寧可多存也不要漏
        ratio = SequenceMatcher(None, _plain(record.reason), _plain(item["reason"])).ratio()
        if ratio > best_ratio:
            best, best_ratio = record, ratio
    if best is None or best_ratio < SIMILAR:
        return None, ""
    return best, "same" if best_ratio == 1 else "similar"


def record_from_image(record):
    from app.extensions import db
    from app.models import SourceDocument
    document = db.session.get(SourceDocument, record.source_document_id) if record.source_document_id else None
    return bool(document and document.extraction and document.extraction.provider in ("rapidocr", "gemini"))


# 功能 S-07｜共用程式
def mark_known(draft, records, from_image):
    """核對頁用：標出之前匯入過的列，並預設不勾選；學生覺得是不同筆可以自己勾回來。"""
    rows = []
    for row in draft.get("rows") or []:
        record, kind = find_known(records, row, "reward", from_image)
        rows.append({**row, "known": kind, "known_reason": record.reason, "include": False} if record else row)
    punishments = []
    for item in draft.get("punishments") or []:
        record, kind = find_known(records, item, "punishment", from_image)
        update = bool(record and item.get("revoked") and item["revoked"] != record.revoked)
        punishments.append({**item, "known": kind, "will_update": update})
    return rows, punishments


PASTE_HEADER = ["學號", "姓名", "獎懲日期", "獎懲名稱", "數量", "獎懲事由", "銷過"]


# 功能 S-07｜共用程式
def parse_pasted_table(text, student_no):
    """讀取從學校網頁「查歷年獎懲」複製貼上的表格（Tab 分隔、含表頭）；不送 AI，全部在本機處理。

    取自組員 111534107/smart-learning-portfolio-main 7282998。學號要和目前帳號相同，避免貼到別人的資料。
    """
    if not text or len(text) > 200000:
        raise ValueError("請貼上獎懲表格，內容不可超過 20 萬字。")
    try:
        table = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t"))
    except csv.Error as exc:
        raise ValueError("表格格式無法辨識，請連同標題重新複製貼上。") from exc
    table = [row for row in table if any(cell.strip() for cell in row)]
    if not table or len(table) > 1001:
        raise ValueError("請貼上完整表格，每次最多 1000 筆。")
    header = [re.sub(r"\s+", "", cell) for cell in table[0]]
    if header[:len(PASTE_HEADER)] != PASTE_HEADER:
        raise ValueError("無法辨識表格欄位，請從學校系統連同表頭（學號、姓名、獎懲日期…）一起複製。")
    rows = []
    for index, cells in enumerate(table[1:], start=2):
        if len(cells) == 6:
            cells.append("")  # 複製時可能省略最後空白的「銷過」欄
        if len(cells) < len(PASTE_HEADER):
            raise ValueError(f"第 {index} 列欄位不完整，請重新複製整列。")
        number, _, date, name, count, reason, revoked = [cell.strip() for cell in cells[:len(PASTE_HEADER)]]
        if not student_no or number != student_no:
            raise ValueError(f"第 {index} 列學號與目前帳號不一致，請確認複製的是自己的資料。")
        if not date or not name or not reason or (count and not count.isdigit()):
            raise ValueError(f"第 {index} 列內容不完整，請檢查日期、獎懲名稱、數量及事由。")
        rows.append({"date": date, "name": name, "count": int(count) if count else 1,
                     "reason": " ".join(reason.split()), "revoked": revoked})
    if not rows:
        raise ValueError("沒有找到資料列，請連同表頭及獎懲紀錄一起複製。")
    return rows
