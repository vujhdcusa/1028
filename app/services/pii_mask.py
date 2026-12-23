"""辨識結果存進資料庫前遮蔽個資（2026-12-02 使用者決定）。

文字辨識會把整頁讀到的字（raw_text、ocr_evidence）一起存進 document_extractions.result_json，
證照、成績單上的身分證字號、出生日期也會被讀進去。存檔前一律遮成「＊＊＊」，這樣「系統不會留下辨識出的個資」才是真的。
- 身分證字號／居留證號：一個英文字母＋9 碼（第 2 碼是 1、2 或新式居留證的 8、9、A～D）。
- 出生日期：只遮「出生」「生日」這類標籤後面的日期；發證日期、成績學期等其他日期要留著給系統比對，不遮。
上傳的原始檔案本身不會改（畫面上的提醒會說明管理者看得到原檔）。
"""
import re

MASK = "＊＊＊"
NATIONAL_ID = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][12ABCDabcd89]\d{8}(?!\d)")
BIRTH_DATE = re.compile(
    r"((?:出生(?:日期|年月日)?|生日|生\s*日)\s*[:：]?\s*)"
    r"((?:民國|中華民國)?\s*\d{1,4}\s*(?:年|[./\-])\s*\d{1,2}\s*(?:月|[./\-])\s*\d{1,2}\s*日?)"
)


def mask_text(text):
    if not isinstance(text, str) or not text:
        return text
    text = NATIONAL_ID.sub(MASK, text)
    return BIRTH_DATE.sub(lambda match: match.group(1) + MASK, text)


def mask_result(value):
    """把辨識結果裡所有字串都遮一次（深層複製，不改原物件）。只遮固定格式，課名、證照名稱不受影響。"""
    if isinstance(value, dict):
        # identity_words：成績單表頭的姓名學號，只給 certificate_name_check.seal_identity 當場比對，任何情況都不存
        return {key: mask_result(item) for key, item in value.items() if key != "identity_words"}
    if isinstance(value, list):
        return [mask_result(item) for item in value]
    if isinstance(value, str):
        return mask_text(value)
    return value
