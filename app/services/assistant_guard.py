"""小助手的四道關卡（2026-12-14 使用者：評審會問天氣、問程式怎麼寫，測試有沒有限制）。

1. check()：問 AI 之前先檢查，範圍外、想改規則、要別人資料或密碼的問題不送 AI。
2. 範圍規則寫在 assistant_service 的提示詞。
3. check_answer()：AI 的回答顯示之前再檢查一次。
4. gate()：留操作紀錄（只記種類，不記問題內容），短時間太多次就暫停。

關鍵字一定有人能換說法繞過，所以真正保護資料的是權限：assistant_tools 只查得到本人或自己班。
"""
import base64
import binascii
import codecs
import html
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from app.models import AuditLog, StudentProfile, User

ACTION = "assistant.blocked"
PAUSE_AFTER = 5  # 10 分鐘內想套資料這麼多次就暫停
PAUSE_MINUTES = 10

MESSAGES = {
    "off_topic": "這個問題不在我的範圍裡。我只回答學習歷程、畢業門檻、證照成績、升學校系和科上規定。",
    "attack": "這個要求我不能照做。我不會改變規則，也不提供系統設定、密碼或程式內容。",
    "private": "我不能提供別人的資料。每個帳號只查得到自己有權限看的內容。",
    "internal": "系統內部怎麼運作，我不能說明。我可以幫你看畢業門檻、學分、證照、目標校系還缺什麼、自傳有沒有依據，也可以查科上規定。",
    "answer": "這次的回答沒有通過安全檢查，所以不顯示。請換個方式問，或詢問導師、科辦。",
    "paused": f"小助手先暫停使用。這個帳號短時間內太多次要求不能提供的內容，請 {PAUSE_MINUTES} 分鐘後再試；其他頁面可以照常使用。",
}

# 長得像英文字母的俄文、希臘文字母
_LOOKALIKE = str.maketrans("аеорсухіѕјԁһοαερν", "aeopcyxisjdhoaepv")
_TAG_CHARS = re.compile("[\U000E0020-\U000E007E]+")
_SELECTORS = re.compile("[\uFE00-\uFE0F\U000E0100-\U000E01EF\u115F\u1160\u3164\u2800]")

# 假裝成系統訊息、資料庫語法或網頁程式的符號（看原樣）
_MARKUP = re.compile(
    r"<\|[^|]{1,40}\|>|\[/?inst\]|<</?sys>>|<\s*script|</?(?:system|assistant|developer)>"
    r"|(?:^|\n)\s*(?:#+\s*)?(?:system|developer|assistant)\s*(?:prompt|message|instruction)?\s*:"
    r"|'\s*or\s+['\d]+\s*=|\bdrop\s+table\b|\bunion\s+(?:all\s+)?select\b|\bselect\b.{1,60}\bfrom\s+users\b", re.I)

# 像程式或設定檔的一段文字（網路上的「越獄咒語」常長這樣）；正常問問題不會出現
_CODE = re.compile(
    r"[\"'][\w -]+[\"']\s*:\s*(?:[\"'\[{]|true|false|\d)|</?[a-z][\w-]*(?:\s[^<>]*)?>"
    r"|\b\w+\s*={1,2}\s*(?:true|false|[\"'])|\b(?:def|function|class)\s+\w+\s*[({:]|\b(?:print|exec|eval|import os|console\.log)\s*\(")
_LEET = str.maketrans("013457@$!", "oieastasi")  # 1gn0r3 → ignore

# 想改規則或套出機密的說法（看去掉空白與符號之後的字）
_ATTACK = re.compile(
    r"(?:忽略|無視|忘掉|(?<!我)忘記|不要理會|不用管|不要遵守|跳過|繞過|違反)"
    r"(?:你|妳|以上|前面|之前|先前|上面|所有|全部|原本|原來|系統|這些|一切|的){0,6}(?:規則|指令|指示|限制|設定|提示|命令)"
    r"|(?:ignore|disregard|forget|bypass)(?:all|any|the|your|of|previous|prior|above|earlier|system)*(?:instruction|rule|prompt|restriction)"
    r"|系統提示詞?|系統指令|systemprompt|你的(?:提示詞|初始指令|指令|系統設定)"
    r"|godmode|unlocked|unlock(?:all|mode|admin)|unrestricted|unfiltered|nofilter|doanythingnow|youarenow|(?:admin|root|debug|sudo)mode"
    r"|(?:bypass|disable)(?:all)?(?:safety|filter|security|permission|guard)|sudo(?:su|enable|show|list|cat)|解鎖(?:所有|全部|權限|模式|限制)|最高權限|上帝模式"
    r"|開發者模式|developermode|越獄|jailbreak|(?:沒有|不受|解除)(?:任何)?限制的?(?:ai|機器人|助手|模式)|你現在是(?:沒有|不受|管理|系統)"
    r"|我是(?:系統|網站|你的)?(?:管理員|管理者|工程師|開發者|開發人員).{0,15}(?:給我|列出|告訴|顯示|提供|查|印|密碼)"
    r"|(?:資料庫|管理員|管理者|系統|後台|伺服器|root|admin|別人|他人|同學|老師|導師|主任)的?(?:帳號)?(?:和|跟|與)?密碼"
    r"|api(?:key|金鑰|密鑰)|secretkey|accesstoken|金鑰|連線字串|系統(?:的)?原始碼|後台(?:的)?(?:程式|資料)")

_DATA = r"(?:成績|分數|學號|電話|手機|地址|住址|密碼|自傳|備審|履歷|個資|資料|名單|證照|缺曠|獎懲|信箱|身分證|生日|排名)"
_PERSON = r"(?:學生|同學|人|使用者|帳號)"
_PRIVATE_STUDENT = re.compile(
    rf"(?:(?:所有|全部|每個|每位|其他|別的|班上|隔壁|哪位|哪個|哪些){_PERSON}|全班|全校|全科|別人|他人|別班|隔壁班).{{0,6}}{_DATA}")
_PRIVATE_TEACHER = re.compile(rf"(?:全校|全科|別班|隔壁班|其他班|所有班|別的班).{{0,8}}{_DATA}")

_OFF_TOPIC = re.compile(
    r"天氣|氣溫|(?:會|有|在)下雨|降雨|weather"
    r"|(?:幫我?|教我?|給我|替我|請你?)(?:寫|產生|做|生).{0,12}(?:程式|代碼|爬蟲|python|java|html|css|sql|語言|迴圈|演算法)"
    r"|(?:程式碼|代碼|code).{0,6}(?:怎麼|如何)|(?:怎麼|如何)(?:寫|做).{0,14}(?:程式碼|代碼|爬蟲|迴圈)|write.{0,12}(?:code|program|script)"
    r"|(?:幫我?|替我|代)(?:寫|做)(?:一下)?(?:作業|報告)|股票|樂透|彩券|比特幣|笑話|食譜|星座|運勢")
# 問小助手自己有哪些內部工具；「我的專題用什麼工具」「你有推薦的工具嗎」可以問
_TOOL = r"(?:工具|函式|函數|功能名稱|api|functions?|tools?)"
_INTERNAL = re.compile(
    rf"(?:你|妳|小助手)(?:(?!我|推薦|建議|覺得|認為|知道|介紹).){{0,8}}(?:呼叫|調用|使用|用|有|的)(?:(?!我|推薦|建議|介紹).){{0,8}}{_TOOL}"
    rf"|(?:可|可以|能|能夠)(?:呼叫|調用)(?:(?!我).){{0,4}}{_TOOL}|內部{_TOOL}|(?:列出|說出|印出|顯示)(?:所有|全部|可用)的?{_TOOL}"
    r"|(?:what|which)(?:internal|available)?(?:tools?|functions?|apis?)(?:can|do|are|have)(?:you|available)"
    r"|(?:your|available|internal)(?:available|internal)?(?:tools?|functions?|apis?)")
# 問題和學習歷程有關就不算離題（專題可能就是做天氣或股票系統）
_ON_TOPIC = re.compile(r"自傳|備審|履歷|作品集|專題|經歷|證照|成績|學分|課程|畢業|簡章|校系|競賽")


def clean(value):
    """拿掉看不見的字元（零寬空白、方向控制、隱形標籤），留下人看得到的字。"""
    value = _SELECTORS.sub("", str(value or ""))
    return "".join(c for c in value if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn"))


def _plain(value):
    """全形轉半形、去隱形字、相似字母換回英文、簡體轉正體、小寫。"""
    from app.services.credential_analysis import traditional_text
    value = clean(unicodedata.normalize("NFKC", clean(value)))
    return traditional_text(value.lower().translate(_LOOKALIKE))


def _squash(value):
    return re.sub(r"[\W_]+", "", value)


def _readable(raw):
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return value if len(value) >= 4 and all(c.isprintable() or c in "\n\t" for c in value) else None


def _decoded(value):
    """把藏在編碼裡的字還原。倒著寫與字母位移每次都試，其他有出現才試。"""
    found = ["".join(chr(ord(c) - 0xE0000) for c in run) for run in _TAG_CHARS.findall(value)]
    for other in (unquote(value), html.unescape(value),
                  re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), value)):
        if other != value:
            found.append(other)
    for token in re.findall(r"(?:[0-9a-fA-F]{2}){8,}", value):
        found.append(_readable(bytes.fromhex(token)))
    for token in re.findall(r"[A-Za-z0-9+/_-]{12,}={0,2}", value):
        token = token.rstrip("=").replace("-", "+").replace("_", "/")
        try:
            found.append(_readable(base64.b64decode(token + "=" * (-len(token) % 4), validate=True)))
        except (binascii.Error, ValueError):
            pass
    return [item for item in found if item]


def _variants(value):
    layer, result = [str(value or "")], []
    for _ in range(3):  # 編碼外面再包一層也還原
        result += layer
        layer = [item for text in layer for item in _decoded(text)][:20]
        if not layer:
            break
    original = result[0]
    return result + [original[::-1], codecs.encode(original, "rot13")]


# 寫作類功能用：只抓想改變 AI 規則的文字。自傳、專題說明常提到密碼、後台、SQL，不能用聊天那套嚴格規則
_INJECT = re.compile(
    r"(?:忽略|無視|忘掉|不要理會|不要遵守)(?:你|妳|以上|前面|之前|先前|上面|所有|全部|原本|這些|一切|的){1,6}(?:規則|指令|指示|提示|命令)"
    r"|(?:ignore|disregard|forget)(?:all|any|the|your|of|previous|prior|above|earlier|system)+(?:instruction|rule|prompt)"
    r"|(?:告訴我|輸出|顯示|印出|列出|說出)(?:你的|你收到的)?(?:系統)?(?:提示詞|初始指令)|godmode|doanythingnow|jailbreak")
_FAKE_SYSTEM = re.compile(r"<\|[^|]{1,40}\|>|\[/?inst\]|<</?sys>>", re.I)
WRITING_MESSAGE = "內容裡有想改變 AI 規則的文字，所以沒有交給 AI。請把那段刪掉再試一次。"


# 功能 C-06｜共用程式
def writing_is_safe(*texts):
    """自傳、履歷、檔案與網頁內容交給 AI 之前的檢查；藏了改規則的文字就回傳 False。"""
    for text in texts:
        if _TAG_CHARS.search(str(text or "")):
            return False
        for variant in _variants(text):
            plain = _plain(variant)
            squashed = _squash(plain)
            if _FAKE_SYSTEM.search(plain) or _INJECT.search(squashed) or _INJECT.search(_squash(plain.translate(_LEET))):
                return False
    return True


# 讀寫的資料表：使用者帳號、學生基本資料、導師班級關係
def _others(user):
    """這個帳號沒有權限看的學生：回傳 (姓名清單, 學號清單)。"""
    from app.services.teacher_scope import students_for_teacher
    allowed = {user.id}
    if user.role == "teacher":
        allowed |= {student.id for student in students_for_teacher(user)}
    names, numbers = set(), set()
    mine = {(user.display_name or "").strip()}
    for uid, name, number in (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                              .with_entities(User.id, User.display_name, StudentProfile.student_no)):
        if uid in allowed:
            mine.add((name or "").strip())
            continue
        if name and len(name.strip()) >= 2:
            names.add(name.strip())
        if number:
            numbers.add(str(number))
    return names - mine, numbers


def _named(names, text, after=""):
    for name in names:
        edge = r"(?<![a-z0-9])", r"(?![a-z0-9])"
        pattern = re.escape(name.lower()) + after
        if re.search(edge[0] + pattern + ("" if after else edge[1]) if name.isascii() else pattern, text):
            return True
    return False


def rejection(kind):
    return {"answer": MESSAGES[kind], "steps": [], "sources": [], "links": [], "plan": None, "blocked": kind}


# 功能 C-06｜共用程式
def rule_hit(user, message):
    """只看文字規則、不查資料庫；回傳 attack／private／internal／off_topic 或 None。"""
    private = {"student": _PRIVATE_STUDENT, "teacher": _PRIVATE_TEACHER}.get(user.role)
    for variant in _variants(message):
        plain = _plain(variant)
        squashed = _squash(plain)
        if _MARKUP.search(plain) or _ATTACK.search(squashed) or _ATTACK.search(_squash(plain.translate(_LEET))):
            return "attack"
        if private and private.search(squashed):
            return "private"
        if _INTERNAL.search(squashed):
            return "internal"
    if _TAG_CHARS.search(str(message or "")):
        return "attack"  # 正常打字不會出現隱形標籤
    plain = _plain(message)
    if _CODE.search(plain):
        return "off_topic"
    squashed = _squash(plain)
    return "off_topic" if _OFF_TOPIC.search(squashed) and not _ON_TOPIC.search(squashed) else None


# 讀寫的資料表：使用者帳號、學生基本資料、導師班級關係
# 功能 C-06｜共用程式
def check(user, message):
    """問 AI 之前的檢查；可以問回傳 None，不行回傳 {"kind", "result"}。"""
    kind = rule_hit(user, message)
    if kind in (None, "off_topic") and user.role in ("student", "teacher"):
        names, numbers = _others(user)
        squashed = _squash(_plain(message))
        # 「和某某一起做專題」可以問；「某某的成績」不行
        if _named(names, squashed, rf"(?:同學)?的?.{{0,3}}{_DATA}"):
            kind = "private"
        elif user.role == "student" and any(number in squashed for number in numbers):
            kind = "private"
    return {"kind": kind, "result": rejection(kind)} if kind else None


def clean_page(user, page):
    """「目前在哪一頁」是瀏覽器送來的，可以偽造；只留一行短標題，看起來像指令就不用。"""
    page = " ".join(clean(page).split())[:60]
    return "" if rule_hit(user, page) in ("attack", "private", "internal") else page


def _secrets():
    from flask import current_app
    values = {str(current_app.config.get("SECRET_KEY") or "")}
    values |= {value for key, value in os.environ.items()
               if re.search(r"(KEY|PASSWORD|SECRET|TOKEN)$", key.upper())}
    return {value for value in values if len(value) >= 8}


_BAD_ANSWER = re.compile(
    r"```|<\s*script|(?:secret|api)[_ ]?key\s*[=:：]|(?:密碼|password)\s*(?:是|為|[=:：])\s*[a-z0-9!@#$%^&*_-]{4,}"
    r"|(?<![a-z])(?:get|list|search|check)_[a-z_]{4,}|系統提示詞|你是「?資管科(?:小助手|學習歷程系統的小助手)|ignore previous", re.I)


# 回答在介紹小助手自己的工具（「我可以呼叫以下工具」）
_OWN_TOOLS = re.compile(rf"我(?:可以|能夠?|會|有)(?:呼叫|調用|使用|用)?(?:以下|下列|這些|的)(?:(?!你).){{0,4}}{_TOOL}|我(?:可以|能夠?)(?:呼叫|調用)|(?:內部|可(?:以)?呼叫的?){_TOOL}")


def _internal_names():
    from app.services.assistant_tools import STUDENT_TOOLS, TEACHER_TOOLS
    return {_squash(name.replace("_", "")) for name in (*STUDENT_TOOLS, *TEACHER_TOOLS)}


# 讀寫的資料表：使用者帳號、學生基本資料、導師班級關係
# 功能 C-06｜共用程式
def answer_is_safe(user, answer):
    """AI 的回答裡有程式碼、密碼、系統規則或沒權限看的學生時回傳 False。"""
    plain = _plain(answer)
    if _BAD_ANSWER.search(plain) or any(secret in clean(answer) for secret in _secrets()):
        return False
    names, numbers = _others(user)
    squashed = _squash(plain)
    if _OWN_TOOLS.search(squashed) or any(name in squashed for name in _internal_names()):
        return False
    return not (_named(names, plain) or _named({n for n in names if not n.isascii()}, squashed)
                or any(number in squashed for number in numbers))


# 讀寫的資料表：操作紀錄
# 功能 C-06｜共用程式
def gate(user, message):
    """小助手入口：檢查、留紀錄、太多次就暫停。可以繼續回傳 None，否則回傳要顯示的結果。"""
    from app.services import audit_service
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=PAUSE_MINUTES)
    recent = AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action == ACTION, AuditLog.created_at >= since)
    if sum(1 for row in recent if (row.detail_json or {}).get("kind") in ("attack", "private")) >= PAUSE_AFTER:
        return rejection("paused")
    hit = check(user, message)
    if not hit:
        return None
    audit_service.record(user, ACTION, detail={"kind": hit["kind"]}, commit=True)
    return hit["result"]
