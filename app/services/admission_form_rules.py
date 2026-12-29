"""指定表件 Agent 的第二層核對：回簡章原文確認「規定在哪一頁、印了幾頁、是不是一定要用、哪一系真的要交」。

2026-12-28 逐本對簡章核對 324 筆表件，發現 Agent 常犯同樣幾種錯，所以寫成規則，之後換學年度重查也不會再犯：
1. 規定頁記成目錄，或記成空白表自己那一頁 → 找真的寫到這張表（或它的附表編號）的規定頁，優先找該系那一頁。
2. 空白表有兩三頁，只記到第一頁 → 後面沒有新標題的書寫頁一起算。
3. 簡章寫「僅供參考、格式不拘」→ 表名後面標明，學生才不會以為非用不可。
4. 規定要親手寫 → 表名後面標明，不能拿系統打好的字去交。
5. 內文只寫「附表 7」沒寫表名，整張漏掉 → 把那幾頁列出來再問一次 AI。
只看原文、不用 AI；看不出來就維持原本的結果，不猜。
「哪一系其實不用交」沒有做成規則：拿核對過的 324 筆試過，誤刪的比抓對的多，仍由管理員核准時看。
"""
import re
import unicodedata

REFERENCE = "（參考格式，可以自己排版）"
HANDWRITTEN = "（要親手寫，不能用電腦打）"
_REFERENCE = re.compile(r"僅供參考|參考格式|格式不拘|格式不限|自訂格式|格式自訂|(?:可|得)(?:另行|自行)(?:自備|繕打|製作|設計|排版)|(?:可|得)使?用?自製|參考範例|參閱附.{1,4}範例")
_HANDWRITTEN = re.compile(r"(?:須|需|應|請|限|務必)(?:由?考生)?(?:本人)?(?:以)?(?:親筆|親自|親手)(?:手寫|書寫|撰寫|填寫)|(?:不得|不可|請勿)(?:以|用|使用)?(?:電腦)?(?:打字|繕打)")
# 對「還沒去掉空白」的原文找：「附件1 115學年度」是附件 1、「附錄四 二技部」是附錄四，去掉空白就會黏在一起
_HEADING = re.compile(r"^[-\s\d]{0,8}[【\[(〈<]?\s*附\s*([表件錄])\s*[(]?([一二三四五六七八九十]+|\d{1,2})(?!\d|\s*學年)")
_APPENDIX = re.compile(r"附\s*([表件錄])\s*[(（]?([一二三四五六七八九十]+|\d{1,2})(?!\d)")
_NEXT_LABEL = re.compile(r"附[表件錄][(\[【]?[一二三四五六七八九十\d]|[。；;]")
_DIGITS = "零一二三四五六七八九"
_ASKS = re.compile(r"審查|繳交|應繳|檢附|上傳|填寫|填繳|備審")
_WRITING = re.compile(r"書面(?:審查|資料)|自傳|履歷|讀書計[畫劃]|學習計[畫劃]|審查資料|工作表現|備審")


def plain(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def clean_name(text):
    """表名裡看不見的控制字元換成連字號（12-28 實測：義守 29 筆表名中間有一個 0x02）。"""
    text = unicodedata.normalize("NFKC", str(text or ""))
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\ufeff]+", lambda m: " " if m.group().isspace() else "-", text)).strip(" -")


def _number(text):
    """「七」「十二」「7」→ 整數。"""
    if text.isdigit():
        return int(text)
    left, ten, right = text.partition("十")
    if not ten:
        return _DIGITS.find(text) if len(text) == 1 else 0
    return (_DIGITS.find(left) if left else 1) * 10 + (_DIGITS.find(right) if right else 0)


def _label_pattern(kind, number):
    """「附表7」「附表七」「附表(七)」都算同一張；後面不能再接數字，免得「附表1」對到「附表12」。"""
    chinese = ("" if number < 10 else ("十" if number < 20 else _DIGITS[number // 10] + "十")) + (_DIGITS[number % 10] if number % 10 else "")
    return re.compile(rf"附{kind}[(\[【]?(?:{number}(?!\d)|{chinese}(?![一二三四五六七八九十]))")


def heading(page):
    """這一頁開頭印的附表編號：("表", 7)；沒有就是 None。"""
    for line in [text for text in (page or "").splitlines() if re.search(r"[^\W\d_]", text)][:4]:
        line = unicodedata.normalize("NFKC", line)
        found = _HEADING.match(line)
        if found and len(plain(line)) <= 60 and not re.search(r"[。；;，,]", line):
            return _label(found)
    return None


def _label(found):
    """比對到的附表編號：("表", 7)；編號看不懂就是 None，不要拿錯的編號去比。"""
    number = _number(found.group(2)) if found else 0
    return (found.group(1), number) if 1 <= number <= 99 else None


def is_contents(page):
    """目錄頁：一排排的點點，或開頭就寫目錄。"""
    return len(re.findall(r"[.…‧·]{6,}", page or "")) >= 4 or bool(re.search(r"目錄|目次", plain(page)[:80]))


def _department(program):
    return plain(re.sub(r"[（(].*", "", program.department_name or "")).replace("學系", "系")


def appendix_of(form, pages):
    printed = form.get("printed")
    if printed:
        found = heading(pages[printed[0] - 1])
        if found:
            return found
    return _label(_APPENDIX.match(unicodedata.normalize("NFKC", form.get("appendix") or "")))


def _parts(core):
    """規定頁常用比較短的說法：「自傳及簡歷表」在規定頁寫「自傳及簡歷」，「個人自傳與學習計畫」只寫「自傳」。"""
    short = re.sub(r"(?:彙整表)?參考格式$|範例$|(?:填寫|彙整|黏貼|審查)?表$", "", core)
    pieces = [re.sub(r"^個人", "", piece) for piece in re.split(r"[及與和、]", short)]
    return [short] + [piece for piece in pieces if len(piece) >= 2 and piece != short]


def rule_page(form, pages, program=None):
    """規定要交這張表的那一頁（PDF 第幾頁）；找不到就回傳 None。有給校系時，優先用那一系自己的規定頁。"""
    from app.services.admission_forms_agent import _norm
    label = appendix_of(form, pages)
    pattern = _label_pattern(*label) if label else None
    printed = form.get("printed") or (0, 0)
    name = _department(program) if program else ""
    parts, best = _parts(form["core"]), None
    for number, page in enumerate(pages, start=1):
        if printed[0] <= number <= printed[1] or is_contents(page) or heading(page):
            continue
        text = plain(page)
        named, labelled = form["core"] in _norm(page), bool(pattern and pattern.search(text))
        own = bool(name) and name in text.replace("學系", "系")
        short = _norm(page)
        loose = parts[0] in short or any(part in short for part in parts[1:]) and (own or "應繳" in text)
        if not (named or labelled or loose and _ASKS.search(text)):
            continue
        score = 4 * labelled + 3 * named + 2 * (parts[0] in short) + 2 * bool(_ASKS.search(text)) + 3 * own
        if name and not own and "招生名額" in text:
            score -= 5          # 這一頁是別系的規定
        if best is None or score > best[0]:
            best = (score, number)
    return best[1] if best else None


def last_page(form, pages, limit):
    """空白表印到第幾頁：下一頁沒有新的附表編號、也沒有別的標題，而且還是要填寫的格子，就算同一張。"""
    from app.services.admission_forms_agent import _norm
    first, last = form["printed"]
    if heading(pages[first - 1]) is None:
        return last
    while last < len(pages) and last - first + 1 < limit:
        following = pages[last]
        text = plain(following)
        same = heading(following) == heading(pages[first - 1]) or bool(re.search(r"[(]續[一二三四五\d]*[)]", text)) and form["core"] in _norm(following)
        titled = any(re.search(r"(?:表|函|書|單)$", line) and len(line) <= 30 and form["core"] not in _norm(line)
                     for line in [plain(line) for line in following.splitlines() if line.strip()][:4])      # 下一頁是別張表
        blank = not titled and heading(following) is None and len(text) < 260 and not re.search(r"附[表件錄]|封面|地圖|位置圖|交通|信封|簡章", text)
        if not (same or blank and text):
            break
        last += 1
    return last


def _around(text, found):
    """附表編號前後各 25 個字；碰到另一張附表的編號、句號或分號就停，不要把隔壁那張的說明算進來。"""
    before = _NEXT_LABEL.split(text[max(0, found.start() - 25):found.start()])[-1]
    return before + found.group() + _NEXT_LABEL.split(text[found.end():found.end() + 25])[0]


def marks(form, pages):
    """表名後面要加註的字：參考格式、要親手寫。只看空白表那幾頁，以及規定頁提到這張表的前後文。"""
    if not form.get("printed"):
        return ""
    first, last = form["printed"]
    texts = [plain("".join(pages[first - 1:last]))]
    label = appendix_of(form, pages)
    if label:
        pattern = _label_pattern(*label)
        for number, page in enumerate(pages, start=1):
            if not (first <= number <= last or is_contents(page)):
                text = plain(page)
                texts += [_around(text, m) for m in pattern.finditer(text)]
            text = plain(page)        # 有的簡章把附表編號寫錯，改看「表名……參閱附表四範例」
            texts += [found.group() for found in re.finditer(re.escape(form["core"][:12]) + r".{0,60}?參閱附.{1,4}範例", text)
                      if not first <= number <= last]
    joined = "｜".join(texts)
    return (REFERENCE if _REFERENCE.search(joined) and "參考格式" not in form["core"] else "") + (HANDWRITTEN if _HANDWRITTEN.search(joined) else "")


def unnamed_pages(raw_forms, pages):
    """內文要求填的附表（自傳、書面資料這類），AI 沒有回報的：回傳那張表和規定所在的頁次。"""
    known = {_label(_APPENDIX.match(unicodedata.normalize("NFKC", str(raw.get("appendix") or "")))) for raw in raw_forms if isinstance(raw, dict)}
    starts = {number for raw in raw_forms if isinstance(raw, dict) for number in [raw.get("form_start_page")]}
    found = set()
    for number, page in enumerate(pages, start=1):
        label = heading(page)
        if not label or label in known or number in starts or is_contents(page):
            continue
        pattern = _label_pattern(*label)
        for other, text in ((n, plain(p)) for n, p in enumerate(pages, start=1) if n != number and not heading(p) and not is_contents(p)):
            if any(_WRITING.search(text[max(0, m.start() - 40):m.end() + 40]) for m in pattern.finditer(text)):
                found |= {number, other}
                break
    return found
