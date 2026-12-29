"""用本機免費 AI（Ollama）找各校指定表件。

本機的模型小，整本簡章讀不完，所以分工改成：程式先把「像是備審要交的表」的地方都掃出來，
AI 只看那幾小段，判斷是不是考生備審要交的表、必不必繳。結果一樣交給 admission_forms_agent.check_form 回原文核對。
掃不到這類表的簡章就不問 AI。只找「備審要交的表」，報名用的切結書、複查表這裡不找。
"""
import re
import unicodedata

from app.services import admission_forms_agent as forms

_WORDS = re.compile(r"自傳|讀書計[畫劃]|學習計[畫劃]|個人資料表|基本資料表|審查資料|資料表|摘要表|審查表|經歷表|貢獻度表|檢核表|推薦[函書信]|推薦證明書|備審|書面資料$")
_NOT_FORM = re.compile(r"成績計算|評分標準|流程|日程|一覽|注意事項|說明$|封面|信封|(?<!審查資料)黏貼|報名表|申請資料表|(?<!資料黏)貼表|新生|[□※]|無誤|無者免貼|著作權|學歷|作業方式|領回|申請表|匯款|修課|意願|報到|學籍|列印|保險|自動產出|^[一二三四五六七八九十\d]+[、.]")
_NUMBER = re.compile(r"(?:附\s?[表件錄]|表件)\s*[(（]?[一二三四五六七八九十\d]+[)）]?(?:-\d+)?")
_LINK = re.compile(r"下載|網站|網頁|官網|格式")
_FREE = re.compile(r"格式(?:不限|不拘|自訂)")
_LEAD = re.compile(r"^.*(?:招生委員會|單獨招生|申請入學|轉學考試|轉學考|轉學招生|轉學生招生|入學招生|招生考試|招生|學年度|大學|學院)(?=.{2,})")
_VERB = re.compile(r"^.*?(?:繳交|填繳|填寫|浮貼於|黏貼於|檢附|下載|上傳|包括|包含|提供|附上|並附|及|或|之|的|份|請教師)(?=.{4,})")
_OPTIONAL = re.compile(r"選繳|選交|無則免|無者免|視需要|得免|自由|可另行|非必")
_LIKELY = re.compile(r"備審|書面.{0,2}審查|個人資料表|自我推薦|貢獻度表|自傳|讀書計[畫劃]|學習計[畫劃]")
MEANS = {"備審要交的表": forms.PORTFOLIO, "報名或行政用的表": forms.ADMIN, "不是要填的表": None}
SCHEMA = {"type": "OBJECT", "properties": {"answers": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
    "number": {"type": "INTEGER"}, "kind": {"type": "STRING", "enum": list(MEANS)}, "required": {"type": "BOOLEAN"}},
    "required": ["number", "kind", "required"]}}}, "required": ["answers"]}


def _plain(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def _bare(line):
    """去掉頭尾的標點；括號要成對才留，免得「自傳(含履歷)」變成「自傳(含履歷」。"""
    line = line.strip("【】[]〈〉<>:：、.-_ ")
    while line.endswith(")") and line.count(")") > line.count("("):
        line = line[:-1]
    return line.lstrip(")") if line.count("(") == line.count(")") else line.strip("()")


def _title(page):
    """這一頁開頭如果是一張備審用的表，回傳 (表名, 附件編號)。"""
    lines = [_plain(line) for line in page.splitlines() if line.strip()][:14]
    number = next((found.group() for line in lines for found in [_NUMBER.match(line.lstrip("【[(〈<"))] if found), None)
    # 頁首已經寫明是切結書、複查申請表的，後面就算有「書面審查資料」的欄位也不是（實測：開南、東吳）
    if any((forms.ADMIN_NAMES.search(line) or "一覽表" in line) and len(line) <= 45 and not re.search(r"[，。；,;]", line) for line in lines[:5]):
        return None
    for line in lines:
        bare = _bare(_NUMBER.sub("", line))
        if not _WORDS.search(bare) or len(bare) > 45 or re.search(r"[，。；,;]|應繳|繳交|見附|詳附", bare):
            continue
        name = _LEAD.sub("", bare)
        # 沒有附件編號的，要像一張表的名字才算；不然內文的小標題「自傳」也會被當成表
        if _WORDS.search(name) and not _NOT_FORM.search(bare) and not _NOT_FORM.search(name) and not forms.ADMIN_NAMES.search(bare) and (
                number or re.search(r"(?:表|推薦[函書信])(?:[(].*[)])?$", name)):
            return name, number
    return None


def candidates(pages):
    """可能是備審要交的表：[{"name", "appendix", "start", "end", "rule"}]。"""
    found = []
    for number, page in enumerate(pages, start=1):
        title = None if forms._is_contents(page) else _title(page)
        if not title:
            continue
        core = forms._core(title[0])
        if found and number - found[-1]["end"] <= (1 if title[1] else 2) and forms._core(found[-1]["name"]) == core:
            found[-1]["end"] = number       # 同一張表印了兩頁
        elif len(core) >= 2:
            found.append({"name": title[0], "appendix": title[1], "start": number, "end": number})
    cores = [forms._core(row["name"]) for row in found]
    for name, where in forms._mentions(pages).items():       # 簡章只提到、沒有印出來的表
        name = _LEAD.sub("", _VERB.sub("", name)).lstrip("頁")
        core = forms._core(name)
        if (len(core) < 3 or _NOT_FORM.search(name) or forms.ADMIN_NAMES.search(name) or re.match(r"不需|無須|免|\d", name)
                or any(core[-5:] in known or known in core for known in cores)):
            continue
        cores.append(core)
        found.append({"name": name, "appendix": None, "start": None, "end": None})
    whole = _plain("".join(page for page in pages if not forms._is_contents(page)))
    for row in found:
        if not row["appendix"]:
            near = re.search(_NUMBER.pattern + r"[」』】)：:、]{0,2}[「『【(]?" + re.escape(_plain(row["name"])), whole)
            row["appendix"] = _NUMBER.match(near.group()).group() if near else None
        row["rule"], row["quote"] = _rule(row, pages)
        # 沒印空白表的推薦函，多半是老師線上上傳或自己寫信（實測臺大），不是學校指定的表
    found = [row for row in found if row["start"] or not _FREE.search(row["quote"]) and not re.search(r"推薦[函書信]$", row["name"]) or re.search(r"推薦[函書信].{0,12}(?:格式|表格|下載)", row["quote"])]
    return found[:24]


def _rule(row, pages):
    """規定要交這張表的那一段：(頁碼, 前後文字)。提到好幾次時，選寫著「選繳、必繳、繳交」的那一次。"""
    best = (0, None, "")
    found = _WORDS.search(row["name"])
    short = found.group() if row["start"] and found else ""       # 表名「個人自傳」，規定常只寫「自傳（選繳）」
    for number, page in enumerate(pages, start=1):
        if row["start"] and row["start"] <= number <= row["end"] or forms._is_contents(page):
            continue
        text = _plain(page)
        if len(re.findall(r"附[表錄件][一二三四五六七八九十\d]", text)) >= 12:
            continue        # 沒有點線的目錄（實測：高科大）
        for word in filter(None, dict.fromkeys((_plain(row["appendix"]), _plain(row["name"]), short))):
            for spot in re.finditer(re.escape(word) + r"(?![一二三四五六七八九十\d])", text):
                quote = text[max(0, spot.start() - 110):spot.end() + 110]
                near = text[max(0, spot.start() - 45):spot.end() + 45]
                score = 1 + 4 * bool(_OPTIONAL.search(near)) + 3 * bool(re.search(r"必繳|應繳|繳交|上傳|檢附", near)) + 2 * (_plain(row["name"]) in near)
                score += 3 * bool(re.search(r"下載|格式請|格式如", near)) - 4 * bool(_FREE.search(near))
                score -= 3 * bool(re.search(r"申訴|複查|附件一覽|附錄一覽", near))
                if score > best[0]:
                    best = (score, number, quote)
    return best[1], best[2]


def _piece(row, pages):
    """給 AI 看的一小段：規定怎麼寫、表長什麼樣子。"""
    lines = [f"名稱：{row['name']}{'（' + row['appendix'] + '）' if row['appendix'] else ''}"]
    if row["rule"]:
        lines.append(f"規定（第 {row['rule']} 頁）：…{row['quote']}…")
    lines.append(f"印出來的樣子（第 {row['start']} 頁）：{_plain(pages[row['start'] - 1])[:260]}" if row["start"] else "簡章沒有印出這張表")
    return "\n".join(lines)


def read(programs, pages, generate):
    """回傳和整本讀簡章時一樣格式的清單，交給 check_form 核對。"""
    rows, answers = candidates(pages), {}
    for start in range(0, len(rows), 6):
        part = rows[start:start + 6]
        text = "\n\n".join(f"{index}.\n{_piece(row, pages)}" for index, row in enumerate(part, 1))
        said = generate(
            f"下面是{programs[0].school_name}招生簡章裡 {len(part)} 個可能要考生填寫的表。逐一判斷，每個都要回答：\n"
            "- kind：「備審要交的表」＝學校指定格式、考生要填好跟書面審查（備審）資料一起交的，例如自傳表、讀書計畫表、審查資料表、推薦函；"
            "「報名或行政用的表」＝報名、切結、資格審查用的；「不是要填的表」＝只是說明、標準、目錄，或學校說不用交。\n"
            "- required：簡章寫一定要交才填 true，寫選繳、無則免附、視需要就填 false。\n只看下面的文字判斷。\n\n" + text, SCHEMA) or {}
        for answer in said.get("answers") or []:
            if isinstance(answer, dict) and isinstance(answer.get("number"), int) and 1 <= answer["number"] <= len(part):
                answers.setdefault(start + answer["number"] - 1, answer)
    everyone = list(range(1, len(programs) + 1)) if len({program.school_name for program in programs}) == 1 else []
    result = []
    for index, row in enumerate(rows):
        said = answers.get(index) or {}
        sure = MEANS.get(said.get("kind")) == forms.PORTFOLIO
        if not sure and not _LIKELY.search(row["name"]):
            continue
        printed = _plain(pages[row["start"] - 1]) if row["start"] else ""
        crowded = not row["start"] and row["rule"] and sum(
            forms._norm_department(program) in forms._norm(pages[row["rule"] - 1]) for program in programs) >= 3
        result.append({
            "name": row["name"], "appendix": row["appendix"], "kind": forms.PORTFOLIO, "applies_to": everyone,
            "filled_by": "recommender" if re.search(r"推薦[函書信]", row["name"]) else "student",
            "is_required": said.get("required") is True and not _OPTIONAL.search(row["quote"]) and not re.search(r"僅供參考|可另行|可自行", printed),
            "printed_in_brochure": bool(row["start"]), "form_start_page": row["start"], "form_end_page": row["end"], "rule_page": row["rule"], "title_seen": bool(row["start"]),
            # 名稱一看就是備審的表，AI 卻說不是：寧可列出來讓人看，也不要默默漏掉
            "note": ("" if sure else "AI 不確定這是不是備審要交的表，請人工看簡章") or (
                "簡章只提到名稱，沒有印空白表，也沒寫去哪裡下載，請人工確認" if not row["start"] and not _LINK.search(row["quote"]) else "") or (
                "簡章同一頁寫了好幾個系，請確認這一系是不是真的要交" if crowded else "")})
    return result
