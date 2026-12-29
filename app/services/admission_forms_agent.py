"""各校指定表件 Agent：自己讀各校簡章、找出要填的表，簡章沒印的就到學校官網找檔案。

2026-12-12 指導老師：備審要照各校簡章附錄的格式，各校附錄要用 Agent 去找。
2026-12-13 使用者：先用 115 學年度建底，新學年度簡章出來後用同一套流程再抓一次，所以這裡不寫死任何學年度或學校。

流程（每一本簡章做一次，同一本簡章的科系一起處理）：
1. 下載簡章。出處是網頁時，從官方網頁找到簡章 PDF。
2. 把每一頁文字標上頁次交給 AI，問「哪些是考生要填的表」，分成備審要交的、特殊情況才用的。
   程式先掃一遍「…表」「推薦函」字樣，AI 沒回報的，把那幾頁單獨再問一次，免得長簡章看漏。
3. 程式回原文核對：表件名稱在簡章找不到就不收；空白表在第幾頁以原文為準，不採用 AI 猜的頁碼。
4. 備審要交、簡章又沒印空白表的，到該系與該校官網找檔案；真的下載得到文件才記網址。
5. 找到的空白表原檔存進系統（school_form_store），學校網站之後連不上、換檔案都不影響。
6. 另外列出「要繳哪些文件」（歷年成績單、學歷證明這類沒有指定格式的），給學生逐項準備。
7. 全部存成「待核准」，管理員核對後學生才看得到。沒有表件、讀不到的學校列在結果裡，不補、不猜。
8. 規定頁、頁數、參考格式、要親手寫，由 admission_form_rules 再對一次原文（2026-12-28 逐本核對後補的規則）。
"""
import json
import re
import subprocess
import sys
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urljoin, urlsplit

from flask import current_app

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AgentTask, AuditLog
from app.services import admission_agent_service as base
from app.services import admission_form_rules as rules
from app.services import agent_skills
from app.services.transfer_exam import is_transfer
from app.services.gemini_client import OUT_OF_CREDIT, AIUnavailable, search_web

TASK_TYPE = "admission_forms"
ALL_CHANNELS = "admission_year"     # 一次跑全部管道時的 target_type
PORTFOLIO, ADMIN, DOCUMENT = "portfolio", "admin", "document"
KIND_LABELS = {PORTFOLIO: "備審要交的表", ADMIN: "特殊情況才用的表", DOCUMENT: "要繳的文件（沒有指定格式）"}
# 名稱一看就是行政用的，不管 AI 分到哪一類都算行政表（實測 AI 把「報名資格審查表」當成備審表）
ADMIN_NAMES = re.compile(r"報名資格|資格審查|切結|複查|申訴|放棄|委託|退費|造字|信封|封面|應考服務")
STALE = timedelta(minutes=20)       # 這麼久沒有新進度，就當作中斷了
GROUP_SIZE = 60
MAX_FORM_PAGES = 4      # 一張表最多幾頁，超過多半是 AI 把後面的附錄也算進去
MAX_SITE_PAGES = 14     # 找一張表最多打開幾個學校網頁
DOCUMENT_SIGNATURES = (b"%PDF", b"PK\x03\x04", b"\xd0\xcf\x11\xe0")

SCHEMA = {
    "type": "object",
    "properties": {"forms": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "appendix": {"type": "string"},
            "kind": {"type": "string", "enum": [PORTFOLIO, ADMIN, DOCUMENT]},
            "applies_to": {"type": "array", "items": {"type": "integer"}},
            "filled_by": {"type": "string", "enum": ["student", "recommender", "school"]},
            "is_required": {"type": "boolean"},
            "printed_in_brochure": {"type": "boolean"},
            "form_start_page": {"type": "integer"},
            "form_end_page": {"type": "integer"},
            "rule_page": {"type": "integer"},
            "note": {"type": "string"},
        },
        "required": ["name", "kind", "applies_to", "filled_by", "is_required", "printed_in_brochure"],
    }}},
    "required": ["forms"],
}


# ---------- 簡章 ----------

def brochure_url(program):
    """這個校系的簡章出處；早期匯入的資料把網址寫在出處說明裡。"""
    if program.source_url:
        return program.source_url.strip()
    found = re.search(r"https?://[^\s｜）)]+", program.source_note or "")
    return found.group() if found else None


def _drive_download(url):
    """Google 雲端硬碟的分享連結 → 直接下載的網址；不是就原樣回傳。"""
    parts = urlsplit(url)
    if (parts.hostname or "").lower() != "drive.google.com":
        return url
    found = re.search(r"/file/d/([\w-]+)", parts.path)
    file_id = found.group(1) if found else (parse_qs(parts.query).get("id") or [None])[0]
    return f"https://drive.google.com/uc?export=download&id={file_id}" if file_id else url


def trusted_url(url, linked_from=None):
    """學校、政府網站的檔案才收；雲端硬碟的檔案只有在「學校官方網頁直接連過去」時才收。"""
    if base.official_url(url):
        return True
    parts = urlsplit(url or "")
    return (parts.scheme == "https" and (parts.hostname or "").lower() == "drive.google.com"
            and base.official_url(linked_from))


def _links(content, page_url):
    """網頁上的連結：(完整網址, 連結文字)。"""
    from html import unescape
    for href, label in base.LINK.findall(base._decode(content)):
        yield (urljoin(page_url, unescape(href.strip())),
               " ".join(unescape(re.sub(r"<[^>]+>", " ", label)).split()))


_READ_PDF = """
import json, sys
import pypdfium2 as pdfium
pdf = pdfium.PdfDocument(sys.stdin.buffer.read())
pages = [pdf[index].get_textpage().get_text_bounded() for index in range(len(pdf))]
sys.stdout.buffer.write(json.dumps(pages).encode())
"""


def _pdf_pages(content):
    """每一頁的文字。讀 PDF 的元件不能好幾條執行緒同時用（2026-12-13 實測會卡死或讀錯），
    Agent 又常同時讀好幾份、學生也可能正在上傳，所以放到獨立的小程序裡讀，互不影響。"""
    done = subprocess.run([sys.executable, "-I", "-W", "ignore", "-c", _READ_PDF], input=content, capture_output=True, timeout=120,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise ValueError("PDF 打不開（檔案損壞或有密碼）")
    return json.loads(done.stdout)


def load_brochure(url, year, fetch):
    """回傳 {"url": PDF 網址, "page": 出處網頁, "pages": [每頁文字]}；讀不到就丟 ValueError（訊息給管理員看）。"""
    content, _ = fetch(url)
    if content.startswith(b"%PDF"):
        return {"url": url, "page": None, "pages": _pdf_pages(content), "content": content}
    candidates = []
    for link, label in _links(content, url):
        text = f"{label} {link}"
        if "簡章" not in text or not trusted_url(link, url) or link.split("#")[0] == url.split("#")[0]:
            continue
        years = set(re.findall(r"(?<!\d)(1[0-3]\d)(?=\s*學年|[^\d])", label))
        if years and str(year) not in years:
            continue    # 同一頁常同時放好幾年的簡章
        candidates.append((0 if str(year) in years else 1, link))
    for _, link in sorted(candidates, key=lambda row: row[0])[:5]:
        try:
            content, _ = fetch(_drive_download(link))
        except Exception:
            continue
        if content.startswith(b"%PDF"):
            return {"url": _drive_download(link), "page": url, "pages": _pdf_pages(content), "content": content}
    raise ValueError("出處是網頁，上面找不到這個學年度的簡章 PDF")


# ---------- 問 AI、回原文核對 ----------

_MENTION = re.compile(r"[\u4e00-\u9fff]{2,16}(?:資料表|摘要表|審查表|貢獻度表|經歷表|自傳表|計畫表|檢核表|推薦函)(?![現達示])")


def _mentions(pages):
    """先用程式掃出「…表」「推薦函」的字樣：{名稱: [頁次]}。"""
    found = {}
    for number, text in enumerate(pages, start=1):
        if not _is_contents(text):
            for name in _MENTION.findall(re.sub(r"\s", "", unicodedata.normalize("NFKC", text))):
                found.setdefault(name, []).append(number)
    return found


def _prompt(programs, pages, only=None):
    """only：只給這幾頁（複查漏看的表時用），頁次照原本的編號。"""
    hints = "；".join(f"{name}（第 {'、'.join(map(str, sorted(set(where))[:4]))} 頁）"
                     for name, where in list(_mentions(pages).items())[:60] if not only or set(where) & only)
    listed = "\n".join(f"{index}. {p.school_name} {p.department_name}（{p.admission_category or ''}"
                       f"{'，志願代碼 ' + p.program_code if p.program_code.isdigit() else ''}）"
                       for index, p in enumerate(programs, start=1))
    text = "\n".join(f"【PDF 第 {number} 頁】\n{page}" for number, page in enumerate(pages, start=1)
                     if not only or number in only)
    return f"""以下是臺灣大專校院的招生簡章。請找出「考生要另外填寫的表」和「考生要繳的文件」，只看下列校系適用的：
{listed}

{agent_skills.instructions("required-forms-agent")}
- 程式先掃到下面這些字樣，請翻到那一頁逐一判斷是不是上列校系考生要填的表，是才列：{hints or "（沒有）"}

簡章內容：
{text[:220000]}"""


def _norm(text):
    # 有的簡章 PDF 用「相容字」（看起來是「面」，字碼卻不同），先統一成一般的字才比得到
    text = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"[\s　（）()【】\[\]「」『』：:，,、。．.\-－_—/／]", "", text).replace("台", "臺").lower()


_NUMBERING = re.compile(r"^\s*(?:附\s?[表件錄]|表)\s*[一二三四五六七八九十\dA-Za-z]+(?:-\d+)?\s*[：:、.\s]*")


def _core(name):
    """表件名稱的核心字，拿來和原文比對：去掉編號、括號說明。"""
    return _norm(_NUMBERING.sub("", re.sub(r"[（(【\[].*?[）)】\]]", "", name or "")))


def _core_in(name, pages):
    """原文裡用哪一種寫法：有的簡章把括號當名稱的一部分（例如「境外學歷(力)切結書」），兩種都試。"""
    for core in (_core(name), _norm(_NUMBERING.sub("", name or ""))):
        if len(core) >= 2 and any(core in _norm(text) for text in pages):
            return core
    return None


def _is_contents(text):
    return len(re.findall(r"[.…‧·]{6,}", text)) >= 4


def _title_pages(core, pages):
    """哪幾頁的開頭有一行就是這張表的標題（只在內文提到的不算）。連續幾頁標題相同算同一張表，回傳 [(起, 迄)]。"""
    runs, previous = [], None
    for number, text in enumerate(pages, start=1):
        lines = [line for line in text.splitlines() if line.strip()][:14]
        title = next((_norm(line) for line in lines if core in _norm(line) and len(_norm(_NUMBERING.sub("", line))) <= len(core) + 30
                     and not re.search(r"[，。；、]|應繳|繳交|見附|詳附|^\s*附[件表]\s*[：:]", line)), None)
        if title is None or _is_contents(text):
            previous = None
            continue
        same, previous = title == previous, title
        if same:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


def _form_pages(core, pages, start, end, hints=()):
    """空白表真正的頁次，以原文標題為準。AI 說的頁落在標題頁裡就用它；沒有的話，只有一處符合才採用。

    簡章常用簡稱稱呼自己的表（「寒轉資管系備審基本資料表」其實是「資訊管理學系備審基本資料表」），
    所以完整名稱找不到標題時，改用最後 6 個字再找一次。hints：科系名稱，同名的表有好幾張時用來分辨。"""
    for key in dict.fromkeys((core, core[-6:])):
        runs = _title_pages(key, pages)
        chosen = next((run for run in runs if isinstance(start, int) and run[0] <= start <= run[1]), None)
        own = [run for run in runs if any(hint in _norm(pages[run[0] - 1])[:200] for hint in hints)]
        chosen = chosen or (own[0] if len(own) == 1 else runs[0] if len(runs) == 1 else None)
        if chosen:
            first, last = chosen
            if isinstance(end, int) and first <= end <= len(pages):
                last = max(last, end)
            return first, min(last, first + MAX_FORM_PAGES - 1)
    return None


_DEPARTMENT = re.compile(r"[\u4e00-\u9fff]{2,12}?(?:學系|系)")


def _title_line(core, page):
    """空白表上印的那一行標題。"""
    lines = [unicodedata.normalize("NFKC", line) for line in page.splitlines()[:16]]
    return next((line for line in lines if core in _norm(line) or core[-6:] in _norm(line)), "")


def _named_code(core, rule_text):
    """聯合簡章一頁放好幾個系：找到規定文字前面最近的志願代碼，才知道是哪一系規定的。"""
    if "志願代碼" not in rule_text:
        return None
    position = re.sub(r"\s", "", rule_text).find(core) if core in re.sub(r"\s", "", rule_text) else len(rule_text)
    codes = [m.group(1) for m in re.finditer(r"志願代碼(\d{6})", re.sub(r"\s", "", rule_text)[:position])]
    return codes[-1] if codes else None


def _applies_to(raw, programs, core, rule_text, title):
    """這張表適用哪幾個校系。AI 會漏填、填錯，所以能從原文判斷的都以原文為準：
    表上印了別系的名字就不收；聯合簡章看志願代碼；表上沒指名哪一系、又是單一學校的簡章，算全校共用。"""
    numbered = list(enumerate(programs, start=1))
    chosen = {n for n in raw.get("applies_to") or [] if isinstance(n, int) and 1 <= n <= len(programs)}
    code = _named_code(core, rule_text)
    if code:
        return [n for n, p in numbered if p.program_code == code]
    one_school = len({p.school_name for p in programs}) == 1
    if title:
        if _DEPARTMENT.search(title):
            return [n for n, p in numbered if _norm_department(p) in _norm(title)]
        if one_school:
            return [n for n, _ in numbered]
    if not chosen and rule_text and one_school:
        chosen = {n for n, p in numbered if _norm_department(p) in _norm(rule_text)}
    return sorted(chosen)


def _named_on(mentioned, pages, programs, applies):
    """簡章沒印空白表時，AI 常把別系的表算進來（實測：東華音樂系、師大東亞系、臺大電機系的個人資料表）。
    提到這張表的那幾頁如果是在寫各系規定，就只留那幾頁真的寫到的系；那幾頁沒有寫任何系名，才算全校通用。"""
    texts = [_norm(pages[n - 1]).replace("學系", "系") for n in mentioned if not _is_contents(pages[n - 1])]
    if not any(re.search(r"招生名額|系組|學系|系別", pages[n - 1]) for n in mentioned):
        return applies
    return [n for n in applies if any(_norm_department(programs[n - 1]).replace("學系", "系") in text for text in texts)]


def _filled_online(core, mentioned, pages):
    """簡章寫「線上填寫『某某聲明』」的，是在報名系統裡填，學生不用交這張表（實測：淡江的 AI 使用聲明）。"""
    return any(re.search("(?:線上填寫|上網填寫|線上填答)" + re.escape(core), _norm(pages[n - 1])) for n in mentioned)


def _asked_by_department(core, mentioned, pages, programs, applies):
    """共同規定寫「依報考學系規定繳交」的（例如推薦函），要那一系自己的規定頁真的有寫才算（實測：師大資工沒有要推薦函）。"""
    if not any(re.search(re.escape(core) + r"依(?:報考|各|該)?(?:學系|系所|系)規定", _norm(pages[n - 1])) for n in mentioned):
        return applies
    word = core[:2] if core.startswith("推薦") else core
    return [n for n in applies if any("招生名額" in page and _norm_department(programs[n - 1]) in _norm(page) and word in page
                                      for page in pages)]


def _norm_department(program):
    return _norm(re.sub(r"[（(].*", "", program.department_name))


def _missed_pages(raw_forms, pages):
    """程式掃得到、AI 卻沒回報的表在哪幾頁（含前後各一頁的規定文字）；沒有漏的就回傳空集合。"""
    cores = [_core(str(raw.get("name") or "")) for raw in raw_forms
             if isinstance(raw, dict) and raw.get("kind") != DOCUMENT]     # 只列成「要繳的文件」的，還是要再確認是不是有表
    missed = set()
    for name, where in _mentions(pages).items():
        tail = _norm(name)[-6:]
        if not any(core and (tail in core or core in _norm(name)) for core in cores):
            missed |= set(where[:3])
    return set(sorted(missed)[:20])


def check_form(raw, pages, programs):
    """把 AI 的一筆結果回原文核對；不能收就回傳 (None, 原因)。"""
    name = rules.clean_name(raw.get("name"))[:100]
    core = _core_in(name, pages)
    if core is None:
        return None, f"「{name or '（空白）'}」在簡章原文找不到，沒有收"
    mentioned = [number for number, text in enumerate(pages, start=1) if core in _norm(text)]
    kind = raw.get("kind") if raw.get("kind") in KIND_LABELS else ADMIN
    if kind == PORTFOLIO and ADMIN_NAMES.search(name):
        kind = ADMIN
    printed = None
    if kind != DOCUMENT and raw.get("printed_in_brochure"):
        printed = _form_pages(core, pages, raw.get("form_start_page"), raw.get("form_end_page"),
                              [_norm_department(p) for p in programs])
    if raw.get("title_seen"):     # admission_forms_reader 已經用程式看過標題頁，不用再猜
        printed = (raw["form_start_page"], raw["form_end_page"])
    checked = {"core": core, "printed": printed, "appendix": str(raw.get("appendix") or "")}
    if printed:
        printed = checked["printed"] = (printed[0], rules.last_page(checked, pages, MAX_FORM_PAGES))
    if kind == PORTFOLIO and not printed and not re.search(r"[表單函]$", re.sub(r"[（(].*?[）)]", "", name).strip()):
        kind = DOCUMENT     # 沒印空白表、名稱也不是「…表」的（讀書計畫、專業證照），是要繳的文件，不是要填的表
    if len(core) < 3 and not printed and kind != DOCUMENT:
        return None, f"「{name}」名稱太短，簡章裡也沒有印這張表，沒有收"
    rule = raw.get("rule_page") if raw.get("rule_page") in mentioned else None
    if rule is None:
        rule = next((n for n in mentioned if not _is_contents(pages[n - 1]) and not (printed and printed[0] <= n <= printed[1])), None)
    applies = _applies_to(raw, programs, core, pages[rule - 1] if rule else "",
                          _title_line(core, pages[printed[0] - 1]) if printed else "")
    if kind == PORTFOLIO and not printed and not _named_code(core, pages[rule - 1] if rule else ""):
        applies = _named_on(mentioned, pages, programs, applies)
    if kind == PORTFOLIO:
        if _filled_online(core, mentioned, pages):
            return None, f"「{name}」是在報名系統線上填寫，不用交表"
        applies = _asked_by_department(core, mentioned, pages, programs, applies)
    if not applies:
        return None, f"「{name}」不是系統裡這幾個科系要交的"
    if kind == PORTFOLIO:       # AI 常把目錄或空白表自己那一頁當成規定頁，改回原文找
        rule = rules.rule_page(checked, pages, programs[applies[0] - 1]) or rule
    return {"name": name, "core": core, "mark": rules.marks(checked, pages) if kind == PORTFOLIO else "", "appendix": str(raw.get("appendix") or "").strip()[:50] or None,
            "kind": kind, "applies_to": applies,
            "filled_by": raw.get("filled_by") if raw.get("filled_by") in ("student", "recommender", "school") else "student",
            "is_required": raw.get("is_required") is True and not name.startswith("其他"),     # 「其他有利資料」一定是選繳
            "printed": printed, "rule_page": rule,
            "note": str(raw.get("note") or "").strip()[:200]}, None


# ---------- 到學校官網找檔案 ----------

SITE_WORDS = re.compile(r"二技|技優|甄審|表單|表格|下載|招生|轉學|入學|申請|公告|最新消息|附件")


def _school_domain(url):
    """im.nutc.edu.tw → nutc.edu.tw；只在同一所學校的網站裡找。"""
    return ".".join((urlsplit(url).hostname or "").lower().split(".")[-3:])


def _start_pages(program, page_text):
    """從哪裡開始找：規定那一頁寫的網址 → 該系網站 → 該校招生網站。"""
    from app.services.school_directory import by_name, school_links
    known = [link["url"] for link in school_links(program)]
    school = by_name().get(program.school_name)
    name = base._normalize_name(program.department_name)     # 名錄寫「資訊管理系（臺北）」、簡章寫「（臺北校區）」也要對得上
    known = [link.url for link in (school.department_links if school else [])
             if base._normalize_name(link.department_name) == name] + known
    urls = re.findall(r"(?:https?://|www\.)[\w./?=&%~,;:#-]+", page_text or "")
    urls = [u if u.startswith("http") else "https://" + u for u in urls]
    urls += known
    homes = {_school_domain(url) for url in known}
    seen = []
    for url in urls:
        if url and base.official_url(url) and (not homes or _school_domain(url) in homes) and url not in seen:
            seen.append(url)
    return seen


def find_online(program, form, page_text, fetch, search=None):
    """在學校官網找這張表的檔案，回傳 (檔案網址, 所在網頁) 或 None。真的下載得到文件才算找到。"""
    queue = [(0, 0, url) for url in _start_pages(program, page_text)]
    domain = {_school_domain(url) for _, _, url in queue}
    own_hosts = {urlsplit(url).hostname for _, _, url in queue}     # 該系、該校招生網站
    department = _norm_department(program)
    if search:
        try:
            for found in search(f"{program.school_name} {program.department_name} {form['name']} 下載").get("sources", [])[:6]:
                url = base.resolve_url(found["uri"])
                if url and base.official_url(url) and (not domain or _school_domain(url) in domain):
                    queue.append((0, 0, url))
                    domain = domain or {_school_domain(url)}
        except AIUnavailable:
            pass
    visited, files = set(), set()
    while queue and len(visited) < MAX_SITE_PAGES:
        queue.sort(key=lambda row: (row[0], row[1]))
        _, depth, url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            content, _ = fetch(url)
        except Exception:
            continue
        if content.startswith(DOCUMENT_SIGNATURES):
            continue
        # 搜尋可能找到同校別的系（實測：東華會計與資管的表抓到音樂系），那一頁沒寫到這個系就不採用
        if urlsplit(url).hostname not in own_hosts and department not in _norm(base._decode(content)):
            continue
        for link, label in _links(content, url):
            if form["core"] in _norm(label) and trusted_url(link, url) and link not in files and len(files) < 8:
                files.add(link)
                try:
                    head, _ = fetch(_drive_download(link))
                except Exception:
                    head = b""
                if head.startswith(DOCUMENT_SIGNATURES):
                    return _drive_download(link), url
                if head:
                    queue.append((-2, depth + 1, link))   # 連到公告頁：檔案通常在裡面
            elif depth < 2 and _school_domain(link) in domain and link not in visited and SITE_WORDS.search(label):
                queue.append((-len(set(SITE_WORDS.findall(label))), depth + 1, link))
    return None


# ---------- 存檔與執行 ----------

def _rejected(program):
    """管理員退回過的表件：再查一次也不要又加回來。"""
    if program.id is None:
        return set()
    with db.session.no_autoflush:       # 不要因為查這一筆就先鎖住資料庫，後面還要連學校網站
        details = db.session.query(AuditLog.detail_json).filter_by(
            action="program.required_forms.reject", target_id=program.id).all()
    return {_core(label) for (detail,) in details for label in (detail or {}).get("labels", [])}


def _refresh_pending(row, form, rule, printed):
    """已經有、但還沒核准的那一筆：只更正規定頁、頁數和加註，不動名稱本身，也不動核准過的。"""
    if row.status != "pending" or form["kind"] != PORTFOLIO:
        return
    if rule:
        row.prospectus_page = rule
    if printed and row.form_pages and row.form_pages.split("-")[0] == printed.split("-")[0]:
        row.form_pages = printed
    for mark in (rules.REFERENCE, rules.HANDWRITTEN):
        if mark in form.get("mark", "") and mark not in row.label:
            row.label = (row.label + mark)[:100]


def _save(program, form, brochure, online):
    """存成待核准；同名的（不管核准了沒）不重複加。回傳有沒有新增。"""
    rule = form["rule_page"]
    if form["kind"] == PORTFOLIO and brochure.get("pages"):     # 各系的規定常在不同頁，每一系記自己那一頁
        rule = rules.rule_page(form, brochure["pages"], program) or rule
    pages = form["printed"]
    url, official_page = (brochure["url"], brochure["page"]) if pages else (online or (None, None))[:2]
    printed = (f"{pages[0]}-{pages[1]}" if pages[0] != pages[1] else str(pages[0])) if pages else None
    for row in program.required_form_rows:   # 名稱一樣，或指的是簡章同一頁的表，都算已經有了
        if _core(row.label) == _core(form["name"]) or (printed and (row.form_pages, row.download_url) == (printed, url)):
            _refresh_pending(row, form, rule, printed)
            return False
    if _core(form["name"]) in _rejected(program):
        return False
    program.required_form_rows.append(AdmissionRequiredForm(
        label=(form["name"] + form.get("mark", "") + (online[2] if online and len(online) > 2 else ""))[:100], appendix_ref=form["appendix"], kind=form["kind"],
        prospectus_page=rule or (pages[0] if pages else None),
        form_pages=printed,
        filled_by=form["filled_by"], is_required=form["is_required"],
        download_url=url, official_page_url=(official_page or "")[:500] or None, note=form["note"] or None,
        sort_order=max((row.sort_order for row in program.required_form_rows), default=-1) + 1,
        status="pending", data_origin="agent"))
    return True


def _old_edition(url, year, fetch):
    """學校網站上的檔案還是舊學年度的（12-28 實測：東華 115 的簡章，系網放的是 113 版），表名後面要提醒。看不出來就不寫。"""
    try:
        content = fetch(url)[0]
        if content.startswith(b"PK"):
            import io
            import zipfile
            text = re.sub(r"<[^>]+>", "", zipfile.ZipFile(io.BytesIO(content)).read("word/document.xml").decode("utf-8", "ignore"))
        elif content.startswith(b"%PDF"):
            text = "".join(_pdf_pages(content)[:2])
        else:
            return ""
    except Exception:
        return ""
    years = {int(found) for found in re.findall(r"(?<!\d)(1[0-3]\d)學年度", rules.plain(text))}
    return f"（目前下載到的是 {max(years)} 學年度版，請到系網換新的）" if years and max(years) < year else ""


def _store_blank(form, brochure, online, year, fetch):
    """空白表原檔存進系統。存不了（磁碟、連線問題）不影響結果，之後打包時會再下載。"""
    from app.services import package_zip, school_form_store
    try:
        if form["printed"]:
            first, last = form["printed"]
            span = f"{first}-{last}" if first != last else str(first)
            school_form_store.save(year, brochure["url"], span, package_zip._cut_pages(brochure["content"], span))
        else:
            school_form_store.save(year, online[0], None, fetch(online[0])[0])
    except Exception:
        current_app.logger.warning("學校空白表存檔失敗：%s", form["name"], exc_info=True)


def collect_brochure(url, programs, year, fetch, generate, search=None, store=False, local=False):
    """處理一本簡章，回傳給管理員看的結果（一本一列）。local：用本機的小模型，改由 admission_forms_reader 只給它看幾小段。"""
    result = {"url": url, "schools": sorted({p.school_name for p in programs}), "category": programs[0].admission_category,
              "programs": [f"{p.school_name} {p.department_name}" for p in programs], "forms": [], "dropped": [],
              "added": 0, "status": "unreadable", "reason": ""}
    try:
        brochure = load_brochure(url, year, fetch) if url else None
        if brochure is None:
            raise ValueError("系統裡沒有這個校系的簡章網址")
    except Exception as exc:
        return {**result, "reason": base.readable_error(exc)[:200] or "簡章下載不到"}
    pages = brochure["pages"]
    if len("".join(pages).split()) < 20:
        return {**result, "reason": "簡章讀不到文字（可能是掃描檔）"}
    if local:
        from app.services import admission_forms_reader
        raw_forms, missed = admission_forms_reader.read(programs, pages, generate), None
    else:
        raw_forms = (generate(_prompt(programs, pages), SCHEMA) or {}).get("forms") or []
        # 內文只寫「附表 7」、沒寫表名的，用附表編號找得到，一起再問一次
        missed = set(sorted(_missed_pages(raw_forms, pages) | rules.unnamed_pages(raw_forms, pages))[:20])
    seen = set()
    if missed:      # 第二次只給漏看的那幾頁；同一張表兩次都有的，下面會去掉重複的
        try:
            raw_forms = raw_forms + ((generate(_prompt(programs, pages, missed), SCHEMA) or {}).get("forms") or [])
        except (AIUnavailable, ValueError, TypeError):
            pass        # 複查失敗不影響第一次的結果
    for raw in raw_forms[:120]:
        form, reason = check_form(raw if isinstance(raw, dict) else {}, pages, programs)
        if form is None:
            result["dropped"].append(reason)
            continue
        keys = {(form["core"], tuple(form["applies_to"]))}
        if form["printed"]:
            keys.add((form["printed"], tuple(form["applies_to"])))      # 同一頁的表，兩次寫的名稱可能不同
        if keys & seen:
            continue
        seen |= keys
        targets = [programs[n - 1] for n in form["applies_to"]]
        online = None
        if form["kind"] == PORTFOLIO and not form["printed"]:
            online = find_online(targets[0], form, pages[form["rule_page"] - 1] if form["rule_page"] else "", fetch, search)
            online = online and (*online, _old_edition(online[0], year, fetch))
        result["added"] += sum(_save(program, form, brochure, online) for program in targets)
        result["forms"].append({
            "name": form["name"], "appendix": form["appendix"], "kind": form["kind"],
            "school": "、".join(sorted({p.school_name for p in targets})),
            "programs": [p.department_name for p in targets], "is_required": form["is_required"],
            "pages": list(form["printed"]) if form["printed"] else None, "rule_page": form["rule_page"],
            "url": brochure["url"] if form["printed"] else (online or [None])[0],
            "found": "brochure" if form["printed"] else "website" if online else "missing"})
        if store and form["kind"] == PORTFOLIO and (form["printed"] or online):
            _store_blank(form, brochure, online, year, fetch)
    portfolio = [form for form in result["forms"] if form["kind"] == PORTFOLIO]
    result["status"] = "found" if portfolio else "none"
    return result


# 校名看不出是技職體系的幾所，照教育部大專校院名錄（115 學年度）補上
_TECH_SCHOOL = re.compile(r"科技大學|技術學院|商業大學|護理健康|戲曲學院|高雄餐旅大學|藥理大學|文藻外語大學")


def channel_of(program):
    """這個校系屬於哪個招生管道（代號和 admission_channel_agents.CHANNELS 相同）。"""
    category = program.admission_category or ""
    if is_transfer(program):
        return "tech_transfer" if _TECH_SCHOOL.search(program.school_name) else "univ_transfer"
    return "day" if "日間部" in category else "night" if "進修部" in category else "skill"


def _groups(year, channel=None):
    """同一本簡章的校系放在一起讀。聯合簡章有好幾百個科系，一次最多問 GROUP_SIZE 個，不然 AI 會漏。"""
    groups = {}
    for program in (AdmissionProgram.query.filter_by(admission_year=year)
                    .filter(AdmissionProgram.status.in_(["published", "candidate"])).order_by(AdmissionProgram.id)):
        if channel and channel_of(program) != channel:
            continue
        url = brochure_url(program)
        groups.setdefault(url or f"none-{program.school_name}", (url, []))[1].append(program)
    return [(url, rows[start:start + GROUP_SIZE]) for url, rows in groups.values()
            for start in range(0, len(rows), GROUP_SIZE)]


def available_years():
    rows = db.session.query(AdmissionProgram.admission_year).filter(
        AdmissionProgram.status.in_(["published", "candidate"])).distinct().all()
    return sorted((year for (year,) in rows if year), reverse=True)


# 功能 A-07｜共用程式
def collect(task, year, fetch=None, generate=None, search=None, only=None, channel=None):
    """跑一個學年度的全部簡章；每做完一本就存一次，中途失敗前面的結果還在。only：只跑網址含這段字的簡章。channel：只跑這個招生管道。"""
    from app.services import ai_gateway
    real = generate is None
    local = real and ai_gateway.order()[:1] == ["ollama"]
    fetch = fetch or base.fetch_url
    if real:
        search = search or (None if local else search_web)      # 本機 AI 不能上網搜尋，只從學校網站的連結往下找

        def generate(prompt, schema):
            return ai_gateway.generate_json(prompt, schema, feature="admission_agent")[0]
    groups = [(url, rows) for url, rows in _groups(year, channel) if not only or only in (url or "")]
    results, stopped = [], ""
    for url, programs in groups:
        failure = None
        for _ in range(2):      # AI 偶爾回傳壞掉的內容，同一本再問一次；還是不行就列成「讀不到」，不影響其他學校
            try:
                results.append(collect_brochure(url, programs, year, fetch, generate, search, store=real, local=local))
                failure = None
                break
            except (AIUnavailable, ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:     # 一本出錯不要讓後面的學校都不跑
                db.session.rollback()
                failure = exc
                if OUT_OF_CREDIT in str(exc):
                    break
        if OUT_OF_CREDIT in str(failure):       # 額度用完：停在這裡，後面的下次再跑，不要每一本都記成讀不到
            stopped = str(failure)
            break
        if failure is not None:
            results.append({"url": url, "schools": sorted({p.school_name for p in programs}), "programs": [], "forms": [],
                            "dropped": [], "added": 0, "category": programs[0].admission_category,
                            "status": "unreadable", "reason": f"AI 這次沒有給出可用的結果：{failure}"[:200]})
        task.result_json = {"year": year, "done": len(results), "total": len(groups), "brochures": list(results),
                            "beat": datetime.now(timezone.utc).isoformat()}
        db.session.commit()
    task.status = "succeeded"
    task.result_json = {"year": year, "done": len(results), "total": len(groups), "brochures": results, "stopped": stopped}
    task.finished_at = datetime.now(timezone.utc)
    db.session.commit()
    return task


# 功能 A-07｜共用程式
def start(requester, year, channel=None):
    """按鈕用：背景執行。channel 有給就只跑那個管道；同一個範圍已經在跑就回傳 None，不同管道可以同時跑。"""
    if latest_running(channel):
        return None
    task = AgentTask(task_type=TASK_TYPE, requester_id=requester.id, target_type=channel or ALL_CHANNELS, target_id=year,
                     status="running", started_at=datetime.now(timezone.utc),
                     result_json={"year": year, "done": 0, "total": len(_groups(year, channel)), "brochures": [],
                                  "beat": datetime.now(timezone.utc).isoformat()})
    db.session.add(task)
    db.session.commit()
    app, task_id = current_app._get_current_object(), task.id

    def work():
        with app.app_context():
            row = db.session.get(AgentTask, task_id)
            try:
                collect(row, year, channel=channel)
            except Exception as exc:  # 背景工作不能默默消失，要留下失敗紀錄
                db.session.rollback()
                row = db.session.get(AgentTask, task_id)
                row.status, row.error_message = "failed", f"執行中斷：{base.readable_error(exc)}"[:500]
                row.finished_at = datetime.now(timezone.utc)
                db.session.commit()
            finally:
                db.session.remove()

    threading.Thread(target=work, name=f"admission-forms-{task_id}", daemon=True).start()
    return task


def latest_running(channel=None):
    """這個管道正在跑的那一次；「全部管道」和任何一個管道會互相擋，免得同一張表存兩次。
    系統重開過的話背景工作已經不在，太久沒有新進度就當作中斷，不擋下一次。"""
    query = AgentTask.query.filter_by(task_type=TASK_TYPE, status="running")
    if channel:
        query = query.filter(AgentTask.target_type.in_([channel, ALL_CHANNELS]))
    for task in query.order_by(AgentTask.id.desc()).limit(10):
        beat = (task.result_json or {}).get("beat")
        if beat and datetime.now(timezone.utc) - datetime.fromisoformat(beat) < STALE:
            return task
    return None


def latest(year=None, channel=None):
    """最近一次的執行結果；year、channel 有給就找那個學年度、那個管道的。"""
    query = AgentTask.query.filter_by(task_type=TASK_TYPE)
    if year:
        query = query.filter_by(target_id=year)
    if channel:
        query = query.filter_by(target_type=channel)
    return query.order_by(AgentTask.id.desc()).first()


def results(year):
    """這個學年度各次執行合起來的結果：分管道跑的要合在一起看，同一本簡章用最新的那一次。"""
    rows = {}
    for task in AgentTask.query.filter_by(task_type=TASK_TYPE, target_id=year).order_by(AgentTask.id):
        for row in (task.result_json or {}).get("brochures") or []:
            rows[(row["url"] or "、".join(row["schools"]), tuple(row["schools"]), row.get("category"))] = row
    return list(rows.values())


# 功能 A-07｜共用程式
def compare(year):
    """和前一個學年度比：同校、同科系的備審表件差在哪。兩年都有這個科系才比。回傳有差異的清單。"""
    def forms(target):
        found = {}
        for program in AdmissionProgram.query.filter_by(admission_year=target):
            key = (base._normalize_name(program.school_name), base._normalize_name(program.department_name),
                   "技優" if program.program_code.isdigit() else program.admission_category)
            rows = {_core(row.label): row for row in program.required_form_rows if (row.kind or PORTFOLIO) == PORTFOLIO}
            found[key] = (program, rows)
        return found
    now, before, changes = forms(year), forms(year - 1), []
    for key in now.keys() & before.keys():
        program, rows = now[key]
        old = before[key][1]
        added = [rows[name].label for name in rows.keys() - old.keys()]
        removed = [old[name].label for name in old.keys() - rows.keys()]
        moved = [rows[name].label for name in rows.keys() & old.keys()
                 if (rows[name].download_url, rows[name].form_pages) != (old[name].download_url, old[name].form_pages)]
        if added or removed or moved:
            changes.append({"program": f"{program.school_name} {program.department_name}",
                            "added": sorted(added), "removed": sorted(removed), "moved": sorted(moved)})
    return sorted(changes, key=lambda row: row["program"])
