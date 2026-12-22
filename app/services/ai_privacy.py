"""小助手與自傳的外送資料規則。原始內容只留在站內。"""

import re
import unicodedata

from app.extensions import db
from app.models import StudentProfile, User
from app.services.deidentify import known_values, redact

_ATTENDANCE = re.compile(
    r"缺[曠旷]|[曠旷]課|出缺勤|缺勤|缺席|缺課|未到課|翹課|請假|遲到|早退|朝會未到|"
    r"(?:[事病公喪產婚]|生理|心理|疫苗)假|應上課\s*1/3\s*總時數|attendance|absence|absent|truancy", re.I,
)
_PRIVATE_FIELDS = {"name", "display_name", "student_name", "student_no", "student_number",
                   "phone", "telephone", "mobile", "address", "home_address", "class_name"}
_NAME = re.compile(r"((?:(?:學生姓名|姓\s*名|全名|聯絡人|名字)\s*[:：]|我叫|我的名字是)\s*)"
                   r"(?!學生代號\d+)"
                   r"(?:[\u3400-\u9fff·．]{1,12}|[a-zA-Z][a-zA-Z'-]*(?: [a-zA-Z][a-zA-Z'-]*){0,3})")
_LABELED_NUMBER = re.compile(r"(學(?:生編)?號\s*[:：]\s*)[A-Za-z0-9０-９][A-Za-z0-9０-９_-]+")
_PHONE = re.compile(r"(?<!\d)(?:"
                    r"(?:[0０]|[+＋][8８][8８][6６][ \-－]?)[9９]\d{2}[ \-－]?\d{3}[ \-－]?\d{3}|"
                    r"(?:[（(]?[0０][2-8２-８]\d?[）)]?|[+＋][8８][8８][6６][ \-－]?[2-8２-８]\d?)"
                    r"[ \-－]?\d{3,4}[ \-－]?\d{3,4})"
                    r"(?:[ \t]*(?:分機|#)[ \t]*\d+)?(?!\d)")
_ADDRESS = re.compile(r"(?:(?:地址|住址|住在|戶籍|通訊地址)\s*[:：]?\s*)?"
                      r"(?:(?:[\u3400-\u9fff]{2,3}[縣市])[\u3400-\u9fff]{1,8}[區鄉鎮市])?"
                      r"[\u3400-\u9fff0-9０-９]{1,18}[路街大道](?:[一二三四五六七八九十\d]+段)?"
                      r"(?:\d+巷)?(?:\d+弄)?\d+(?:[之－-]\d+)?號(?:\d+樓(?:之\d+)?)?")
_LABELED_ADDRESS = re.compile(r"(?:地址|住址|戶籍地|通訊地址)\s*[:：]\s*[^，。、；！？\n]{2,100}")


def has_attendance(text):
    """文字裡有沒有缺曠、請假這類內容。
    12-22 攻擊測試：「缺 曠」中間加空白、夾看不見的字元、用全形字就比對不到；
    所以原文比一次，再把空白與看不見的字元拿掉、全形轉半形後比一次。"""
    text = str(text or "")
    if _ATTENDANCE.search(text):
        return True
    compact = "".join(c for c in unicodedata.normalize("NFKC", text)
                      if not c.isspace() and unicodedata.category(c) not in ("Cf", "Cc"))
    return bool(_ATTENDANCE.search(compact))


def outbound_document(text, known=()):
    """文件轉出的文字（成績單、獎懲單的 OCR 結果）送外部 AI 前逐行處理：
    含缺曠的那幾行整行拿掉，其餘照 outbound_payload 遮蔽電話、地址、姓名、學號。
    12-22 攻擊測試：這條路以前只做基本遮蔽，獎懲單上的缺曠會原樣送出去。"""
    return "\n".join(outbound_payload(line, known) for line in str(text or "").splitlines())


# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 A-07、C-06、S-26、S-53、S-66、S-69、T-18｜共用程式
def known_identities():
    """在本機比對字串中出現的校內姓名與學號，包含未登入及非本班的人。"""
    identities = set()
    for name, number in db.session.query(User.display_name, StudentProfile.student_no).outerjoin(
        StudentProfile, StudentProfile.user_id == User.id
    ):
        identities.update(known_values(display_name=name, student_no=number))
    return sorted(identities, key=lambda pair: (-len(pair[0]), pair))


# 功能 C-06、S-19、S-26、S-53、S-66、S-67、S-69、T-18｜共用程式
def outbound_payload(value, known=()):
    """遮蔽自由文字、略過含缺曠的文字欄位，並移除結構化個資欄位。"""
    if isinstance(value, str):
        if has_attendance(value):
            return "[已省略敏感內容]"
        value = _PHONE.sub("[電話]", value)
        value = _LABELED_ADDRESS.sub("[地址]", value)
        value = _ADDRESS.sub("[地址]", value)
        value = redact(value, known)
        value = _NAME.sub(r"\1[姓名]", value)
        return _LABELED_NUMBER.sub(r"\1[學號]", value)
    if isinstance(value, dict):
        return {key: outbound_payload(item, known) for key, item in value.items()
                if key.casefold() not in _PRIVATE_FIELDS and not has_attendance(key)}
    if isinstance(value, (list, tuple)):
        return [outbound_payload(item, known) for item in value]
    return value
