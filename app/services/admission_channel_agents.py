"""各招生管道的 Agent：一個管道一個，各自有按鈕、各自執行、各自留結果。

使用者 2026-12-13：「全部都補，並做按鈕分別去查，不要只留一口氣全部查完的 Agent」。
每個 Agent 做同樣四步，換學年度不用改程式：
  1. 拿官方名單：二技看招策會（技專校院招生策略委員會）的招生學校與科系，轉學考看教育部大專校院名錄。
  2. 找簡章：AI 自己決定搜尋什麼、打開哪一頁、採用哪個檔案（hunt_brochure）；AI 不能用時才照固定順序找（find_brochure）。
  3. 讀簡章：AI 讀出各科系的書面審查項目與佔分；名稱和數字都回原文核對，對不上就不收。
  4. 存成「候選」：管理員核准後學生才看得到。已經有的校系不會被覆蓋。
每個 Agent 的指示寫在 app/agent_skills/<名稱>/SKILL.md，不寫在這裡。
找不到簡章的學校會留在清單上，寫清楚原因，不會假裝查過。
"""

import hashlib
import json
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from html import unescape
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit

from flask import current_app
from sqlalchemy.orm import contains_eager

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AdmissionRequirementItem, AgentTask
from app.services import admission_agent_service as base
from app.services import admission_forms_agent as forms
from app.services import agent_engine, agent_skills
from app.services.gap_service import ALL_LABELS
from app.services.gemini_client import OUT_OF_CREDIT, AIUnavailable, search_web
from app.services.transfer_exam import TRANSFER_CATEGORY

TASK_TYPE = "admission_channel"
TECHADMI = "https://www.techadmi.edu.tw/"
SCHOOL_LIST = "https://stats.moe.gov.tw/files/opendata/u1_new.json"     # 教育部「大專校院名錄」開放資料
STALE = timedelta(minutes=20)       # 這麼久沒有新進度，就當作中斷了
WORKERS = 4
MAX_PAGES, MAX_PDFS = 18, 8
MAX_STEPS = 14                      # AI 找一所學校的簡章最多做幾步
CHUNK = 30                          # 轉學簡章科系多，每 30 頁問一次

# 每個管道的設定。title：簡章前幾頁一定要有的字；avoid：檔名或連結有這些字就不是這個管道的
CHANNELS = {
    "skill": {"skill": "skill-review-agent", "label": "二技技優甄審", "agent": "技優甄審 Agent", "code": "comd06", "category": None,
              "note": "聯合簡章一本，各校的評分項目在附錄。要有乙級證照或競賽獲獎才能報。"},
    "day": {"skill": "day-two-year-agent", "label": "二技日間部申請入學", "agent": "日間部二技 Agent", "code": "comd01", "category": "日間部申請入學",
            "prefix": "DAY-T", "title": r"(?:二技|二年制).*", "avoid": r"進修部|在職|四技|五專|碩士|博士|轉學|技優|甄審|僑生|運動",
            "note": "各校自己招生，每校一本簡章。"},
    "night": {"skill": "night-two-year-agent", "label": "二技進修部", "agent": "進修部二技 Agent", "code": "comd02", "category": "進修部單獨招生",
              "prefix": "NIT-T", "title": r"(?:二技|二年制).*進修|進修.*(?:二技|二年制)|進二技", "avoid": r"四技(?!.*二技)|五專|碩士|博士|轉學|技優|僑生|運動|護理師在職",
              "note": "各校自己招生，夜間或假日上課。"},
    "tech_transfer": {"skill": "tech-transfer-agent", "label": "科技大學轉學考", "agent": "科大轉學考 Agent", "category": TRANSFER_CATEGORY, "kinds": ("技職",),
                      "note": "專科畢業可以考二年級；寒假那一次要先有畢業證書。"},
    "univ_transfer": {"skill": "university-transfer-agent", "label": "一般大學轉學考", "agent": "一般大學轉學考 Agent", "category": TRANSFER_CATEGORY,
                      "kinds": ("一般", "師範"), "note": "專科畢業可以考二年級；寒假那一次要先有畢業證書。"},
}
for _key in ("tech_transfer", "univ_transfer"):
    CHANNELS[_key].update(prefix="TRF-", title=r"轉學",
                          avoid=r"五專|碩士|博士|二技|轉系|僑生|運動|學士後")

STATUS_LABELS = {"found": "讀到簡章", "listed": "只有官方名單", "none": "沒有招生", "failed": "找不到簡章", "skipped": "這次還沒查"}

ITEM = {"type": "OBJECT", "properties": {
    "name": {"type": "STRING"}, "weight": {"type": "INTEGER"},
    "categories": {"type": "ARRAY", "items": {"type": "STRING"}}, "requirement": {"type": "STRING"}},
    "required": ["name", "weight"]}
def _schema(*fields):
    """回答格式：只開需要的欄位。實測多開一個「名額」欄，AI 會把整張表塞進去，後面的科系就沒了。"""
    kinds = {"number": "INTEGER", "page": "INTEGER", "items_page": "INTEGER"}
    properties = {field: {"type": kinds.get(field, "STRING")} for field in fields}
    properties["items"] = {"type": "ARRAY", "items": ITEM}
    order = [*fields, "items"]
    row = {"type": "OBJECT", "properties": properties, "propertyOrdering": order,
           "required": [field for field in order if field not in ("exam", "program_code", "grades")]}
    return {"type": "OBJECT", "properties": {"departments": {"type": "ARRAY", "items": row}}, "required": ["departments"]}


LISTED_SCHEMA = _schema("number", "name", "page", "items_page", "exam")                     # 科系來自官方名單
SKILL_SCHEMA = _schema("number", "name", "page", "items_page", "program_code")
OPEN_SCORES = _schema("number", "name", "page", "items_page", "exam")
OPEN_SCHEMA = _schema("name", "grades", "exam", "page", "items_page")               # 轉學考：科系從簡章列出


# ---------- 連線 ----------

_polite, _last = threading.Lock(), {"at": 0.0}


def _fetch(url):
    """抓網頁或 PDF。招策會網站查太快會擋人，所以不管幾個 Agent 同時跑，對它都是一次一個、間隔 0.7 秒。"""
    if (urlsplit(url).hostname or "").endswith("techadmi.edu.tw"):
        with _polite:
            time.sleep(max(0.0, 0.7 - (time.monotonic() - _last["at"])))
            try:
                for pause in (3, 8, 0):     # 招策會偶爾回 500，等一下再試；第三次還不行才放棄
                    try:
                        return base.fetch_url(url)
                    except HTTPError as exc:
                        if exc.code < 500 or not pause:
                            raise
                        time.sleep(pause)
            finally:
                _last["at"] = time.monotonic()
    return base.fetch_url(url)


def _html(url, fetch):
    text = base._decode(fetch(url)[0])
    if "禁止訪問" in text[:3000]:
        raise ValueError("招策會網站暫時不給查，請晚一點再按一次")
    return text


# ---------- 1. 官方名單 ----------

_PROGRAM_LINK = re.compile(r'<a[^>]+href="([^"]*\bpid=(\d+)[^"]*)"[^>]*>(.*?)</a>', re.S)


def _text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def _list_base(year, channel, fetch):
    """這個學年度的名單放在哪裡：現在的頁面，或「歷史資料」。都沒有就是還沒公告。"""
    query = f"edutype_list.php?type=2&type2={CHANNELS[channel]['code']}"
    history = f"{TECHADMI}historical/hist{year}/"
    try:
        page = _html(f"{history}{query}&yy={year}", fetch)
        if "school=" in page:
            return history, f"&yy={year}", page
    except ValueError:
        raise
    except Exception:       # 這個學年度還沒有移到歷史資料
        pass
    page = _html(TECHADMI + query, fetch)
    waiting = re.search(rf"{year}\s*學年度招生校系[^。]*?預計([^。]*?)公告", _text(page))
    if waiting:
        raise ValueError(f"招策會還沒公告 {year} 學年度的名單，預計{waiting.group(1)}公告")
    if "school=" not in page:
        raise ValueError(f"招策會網站上沒有 {year} 學年度的招生學校名單")
    return TECHADMI, "", page


def parse_programs(page):
    """學校頁上的科系與名額：[{pid, name, quota, url, class_name}]。"""
    rows = {}
    for href, pid, label in _PROGRAM_LINK.findall(page):
        label = _text(label)
        row = rows.setdefault(pid, {"pid": pid, "name": "", "quota": None, "class_name": "", "href": unescape(href)})
        quota = re.fullmatch(r"(\d+)\s*名", label)
        if quota:
            row["quota"] = int(quota.group(1))
        elif label and not row["name"]:
            row["name"] = label
    for pid, row in rows.items():       # 技優的招生類別印在科系名稱旁邊，例如「08管理類(四)」
        found = re.search(rf"pid={pid}.*?(\d\d[^<>\d]*?類[^<]*)<", page, re.S)
        row["class_name"] = re.sub(r"^\d+|[()（）\s]", "", found.group(1)) if found else ""
    return [row for row in rows.values() if row["name"]]


def official_schools(channel, year, fetch):
    """這個管道的官方招生學校：[{"school", "programs", "start"}]。start 是開始找簡章的網址。"""
    if "code" not in CHANNELS[channel]:
        return _transfer_schools(channel, year, fetch)
    root, suffix, page = _list_base(year, channel, fetch)
    schools = {}
    for href, label in re.findall(r'<a[^>]+href="([^"]*edutype_list_detail\.php[^"]*school=\d+[^"]*)"[^>]*>(.*?)</a>', page, re.S):
        schools.setdefault(_text(label), urljoin(root, unescape(href)))
    brochure = re.search(rf'href="([^"]+/{year}/enter/[^"]+general[^"]*\.pdf)"', page)
    return [{"school": name, "list_url": url if not suffix or "yy=" in url else url + suffix, "root": root, "start": [],
             "brochure": unescape(brochure.group(1)) if brochure else None} for name, url in schools.items() if name]


def _transfer_schools(channel, year, fetch):
    rows = json.loads(fetch(SCHOOL_LIST)[0].decode("utf-8-sig"))
    years = sorted({int(row["學年度"]) for row in rows})
    use = min(year, years[-1])      # 新學年度的名錄還沒出來時，用最新的一份
    kinds = CHANNELS[channel]["kinds"]
    links = _transfer_links(fetch) if channel == "tech_transfer" else {}
    return [{"school": row["學校名稱"], "start": [url for url in (links.get(row["學校名稱"]), row["網址"]) if url]}
            for row in rows if int(row["學年度"]) == use and any(kind in row["體系別"] for kind in kinds)
            and "專科學校" not in row["學校名稱"]]     # 專科學校沒有大學部可以轉


def saved_schools(channel, year):
    """官方名單連不到時的退路（12-24 回報 F-308）：用系統已經存的學校與科系繼續查。"""
    schools = {}
    for program in AdmissionProgram.query.filter_by(admission_year=year).order_by(AdmissionProgram.id):
        if forms.channel_of(program) != channel:
            continue
        url = program.source_url if base.official_url(program.source_url) else None
        entry = schools.setdefault(program.school_name, {"school": program.school_name, "start": [], "stored": [], "brochure": None})
        if url and url not in entry["start"]:
            entry["start"].append(url)
        if url and url.lower().endswith(".pdf"):
            entry["brochure"] = entry["brochure"] or url
            entry["known"] = entry["brochure"]
        note = program.source_note or ""
        quota = re.search(r"名額\s*(\d+)\s*名", note)
        # 轉學考的名額寫成「二年級 5 名；三年級 3 名」，一起帶回來，重新存檔才不會不見
        grades = "" if quota else "；".join(part for part in note.split("；") if re.search(r"\d+\s*名", part) and "簡章" not in part)
        entry["stored"].append({"pid": "", "name": program.department_name, "quota": int(quota.group(1)) if quota else None, "quota_text": grades,
                                "class_name": program.admission_category or "", "href": ""})
    return list(schools.values())


def _transfer_links(fetch):
    """招策會「轉入四技二年級」頁面上各校的轉學招生網址；拿不到不影響，還有學校官網和搜尋。"""
    try:
        page = _html(f"{TECHADMI}edutype_list.php?type=5&type2=winter42", fetch)
    except Exception:
        return {}
    links = {}
    for href, label in re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        name = re.search(r"\S+?(?:大學|學院)", _text(label))
        if name and base.official_url(unescape(href)):
            links.setdefault(name.group(), unescape(href))
    return links


# ---------- 2. 找簡章 ----------

_NAV = re.compile(r"招生|簡章|入學|轉學|二技|進修|公告|最新消息|下載|學制")


def _year_words(year):
    digits = "○一二三四五六七八九"
    return (f"{year}學年", "".join(digits[int(d)] for d in str(year)) + "學年", f"{year}年")


_RESULT_LIST = re.compile(r"錄取名單|錄取公告|放榜|榜單|正取生|成績查詢")


_RULES = re.compile(r"報名資格|報考資格|入學資格|招生對象|報名費|報考條件|報名條件")


def is_brochure(pages, school, channel, year):
    """真的是這所學校、這個學年度、這個管道的簡章嗎？只看前 4 頁的封面、目錄與日程。"""
    head = forms._norm("".join(pages[:4]))
    words = _year_words(year)
    if CHANNELS[channel]["category"] != TRANSFER_CATEGORY and "轉學" in head[:60]:
        return False
    if channel == "day" and "進修部" in head[:200] and "日間部" not in head[:200]:      # 實測：北護、正修只有進修部的簡章被當成日間部的
        return False
    if _RESULT_LIST.search(head[:60]) or not _RULES.search(forms._norm("".join(pages))):      # 實測：逢甲的錄取名單裡也寫「依簡章辦理」
        return False
    return (forms._norm(school) in forms._norm("".join(pages[:6])).replace("台", "臺") or
            forms._norm(school).replace("臺", "台") in forms._norm("".join(pages[:6]))) and (
            any(word in head for word in words) and "簡章" in head and re.search(CHANNELS[channel]["title"], head[:1500]) is not None)


def find_brochure(school, channel, year, start, fetch, search=None):
    """從招生網頁與搜尋結果找簡章 PDF，回傳 {"url", "pages"} 或 None。"""
    config = CHANNELS[channel]
    queue, homes = [], {forms._school_domain(url) for url in start if base.official_url(url)}
    queue += [(0, 0, url) for url in start if base.official_url(url)]
    if search:
        try:
            for found in search(f"{year}學年度 {school} {agent_skills.read(config['skill'])['search']} PDF").get("sources", [])[:8]:
                url = base.resolve_url(found["uri"])
                if url and base.official_url(url) and (not homes or forms._school_domain(url) in homes):
                    queue.append((-3, 0, url))
        except AIUnavailable:
            pass
    homes = homes or {forms._school_domain(url) for _, _, url in queue}
    words, visited, opened = _year_words(year), set(), 0
    while queue and len(visited) < MAX_PAGES and opened < MAX_PDFS:
        queue.sort(key=lambda row: (row[0], row[1]))
        _, depth, url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            content, _ = fetch(forms._drive_download(url))
        except Exception:
            continue
        if content.startswith(b"%PDF"):
            opened += 1
            try:
                pages = forms._pdf_pages(content)
            except Exception:
                continue
            if is_brochure(pages, school, channel, year):
                return {"url": forms._drive_download(url), "pages": pages}
            continue
        if content[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0") or depth >= 3:
            continue
        for link, label in forms._links(content, url):
            text = label + " " + link
            inside = forms._school_domain(link) in homes
            if link in visited or not _NAV.search(text) or not (inside or forms.trusted_url(link, url) and "drive.google" in link):
                continue
            if re.search(config["avoid"], label) and not re.search(config["title"], label):
                continue
            years = set(re.findall(r"(?<!\d)(1[0-3]\d)(?=\s*學?年|-)", label))
            if years and str(year) not in years:
                continue        # 別的學年度
            score = -(3 * any(word in forms._norm(text) for word in words) + 2 * ("簡章" in label)
                      + 2 * bool(re.search(config["title"], label)) + ("pdf" in link.lower()))
            queue.append((score, depth + 1, link))
    return None


def hunt_brochure(school, channel, year, start, fetch, search, decide):
    """讓 AI 自己找簡章：看過結果再決定下一步，最多 MAX_STEPS 步。回傳 (簡章或 None, 做過的步驟, AI 的說明)。

    decide(goal, steps, tools) 回傳 {"tool", "args"} 或 {"finish": 說明}（agent_engine.AiDecider）。
    這裡只提供工具和把關：網址要出現過、要是官方網站；採用的檔案要核對學年度與管道。
    """
    start = [url for url in start if base.official_url(url)]
    codes = {}      # 代號對網址：學校網址常有一長串編碼，實測 AI 照抄會抄錯，所以讓它用代號指定

    def code_of(url):
        for code, known in codes.items():
            if known == url:
                return code
        codes[f"L{len(codes) + 1}"] = url
        return f"L{len(codes)}"

    starts = "、".join(f"{code_of(url)}（{url}）" for url in start)
    opened, adopted, reminded, visited = {}, {}, set(), set()
    title, words = CHANNELS[channel]["title"], _year_words(year)

    def allowed(url):
        url = codes.get((url or "").strip(), (url or "").strip())
        if url in visited:
            raise agent_engine.ToolError("這個網址剛才打開過了，請換別的。")
        if url not in codes.values():
            raise agent_engine.ToolError("只能打開搜尋結果或頁面上出現過的連結，請填它的代號，例如 L3。")
        visited.add(url)
        return url

    def search_web_tool(query):
        rows = []
        for found in search(query).get("sources", [])[:8]:
            url = base.resolve_url(found["uri"])
            if url and base.official_url(url):
                rows.append({"id": code_of(url), "title": found.get("title"), "url": url[:120]})
        return {"summary": f"搜尋「{query}」，找到 {len(rows)} 個官方網址", "results": rows}

    def open_page(url):
        url = allowed(url)
        try:
            content, _ = fetch(url)
        except Exception as exc:
            return {"error": f"打不開：{base.readable_error(exc)[:80]}"}
        if content.startswith(b"%PDF"):
            return read_pdf(url, content)
        if content.startswith(forms.DOCUMENT_SIGNATURES):
            return {"error": "這是 Word 或壓縮檔，讀不到內容，請找 PDF 版。"}
        links, kept = [], set()
        for link, label in forms._links(content, url):
            if link in kept or not label or not forms.trusted_url(link, url):
                continue
            kept.add(link)
            score = 3 * any(word in forms._norm(label + link) for word in words) + 3 * ("簡章" in label) + 2 * bool(
                re.search(title, label)) + bool(_NAV.search(label + link))
            links.append((-score, len(links), {"text": label[:60], "url": link}))
        links = [{"id": code_of(row["url"]), "text": row["text"], "url": row["url"][:120]}
                 for _, _, row in sorted(links, key=lambda row: row[:2])[:40]]
        text = base._html_to_text(content)
        return {"summary": f"打開網頁 {url}", "text": text[:700], "links": links}

    def read_pdf(url, content=None):
        try:
            content = content or fetch(forms._drive_download(url))[0]
            if not content.startswith(b"%PDF"):
                return {"error": "這不是 PDF，請改用 open_page。"}
            pages = forms._pdf_pages(content)
        except Exception as exc:
            return {"error": f"PDF 讀不到：{base.readable_error(exc)[:80]}"}
        if len(forms._norm("".join(pages))) < 40:
            return {"error": "這份 PDF 是掃描圖片，讀不到文字。"}
        opened[url] = pages
        return {"summary": f"打開 PDF（{len(pages)} 頁）：{' '.join(pages[0].split())[:50]}", "pages": len(pages),
                "text": " ".join(" ".join(pages[:2]).split())[:900]}

    def open_pdf(url):
        return read_pdf(allowed(url))

    def adopt(urls):
        named = [codes.get(word, word) for word in re.findall(r"L\d+|https?://[^\s,，、\"'\]]+", urls or "")]
        chosen = [url for url in dict.fromkeys(named) if url in opened][:5]
        if not chosen:
            raise agent_engine.ToolError("要先用 open_pdf 打開看過，才能採用。")
        pages = [page for url in chosen for page in opened[url]]
        text = forms._norm("".join(pages))
        missing = []
        if any(_RESULT_LIST.search(forms._norm("".join(opened[url][:1]))[:60]) for url in chosen):
            missing.append("這是錄取名單，不是簡章")
        if CHANNELS[channel]["category"] != TRANSFER_CATEGORY and "轉學" in text[:60]:     # 實測育達：拿成轉學考的簡章
            missing.append("這是轉學考的簡章")
        if not any(word in text for word in words):
            missing.append(f"裡面沒有寫 {year} 學年度")
        if not re.search(title, text):
            missing.append("裡面沒有寫到這個招生管道")
        if missing:
            return {"error": "核對沒通過：" + "；".join(missing)}
        if not _RULES.search(text):
            return {"error": "核對沒通過：裡面沒有報名資格，不像完整的簡章。請找完整的簡章檔。"}
        if len(pages) < 8 and "short" not in reminded:      # 實測致理：簡章拆成好幾個檔，只拿到科系那一份
            reminded.add("short")
            return {"error": f"加起來只有 {len(pages)} 頁，可能只是簡章的一部分。請回剛才的網頁找其他部分（評分標準、書面審查、附錄、附表）"
                             "一起採用；確定沒有其他部分，再採用一次。"}
        # 拆成好幾個檔的，第一個當出處；頁碼照第一個檔算，所以只有一個檔時才準
        adopted.update(url=forms._drive_download(chosen[0]), pages=pages, files=[forms._drive_download(url) for url in chosen])
        return {"summary": f"採用 {len(chosen)} 個檔案，核對通過"}

    tools = [agent_engine.Tool("search_web", "上網搜尋", "用 Google 搜尋，只回傳學校與政府網址。", search_web_tool, {"query": "搜尋關鍵字，要寫學年度和校名"}),
             agent_engine.Tool("open_page", "打開網頁", "打開網頁，回傳內容與連結。", open_page, {"url": "連結的代號，例如 L3"}),
             agent_engine.Tool("open_pdf", "打開 PDF", "打開 PDF，回傳頁數與前兩頁文字。", open_pdf, {"url": "連結的代號，例如 L3"}),
             agent_engine.Tool("adopt", "採用簡章", "採用看過的 PDF 當作簡章，可以不只一個。", adopt, {"urls": "PDF 的代號，多個用逗號分開，例如 L3,L5"})]
    by_tool = {tool.name: tool for tool in tools}
    goal = (f"學校：{school}\n學年度：{year}\n招生管道：{CHANNELS[channel]['label']}\n"
            f"建議的搜尋關鍵字：{agent_skills.read(CHANNELS[channel]['skill'])['search']}\n"
            f"可以從這些網頁開始：{starts or '（沒有，請先搜尋）'}\n"
            f"今天是 {date.today():%Y-%m-%d}。{year} 學年度是西元 {year + 1911} 年 8 月開學，簡章大多在開學前半年到一年公布，舊公告可能已經移到後面幾頁。")
    steps, trail = [], []
    for _ in range(MAX_STEPS):
        choice = decide(goal, steps, tools)
        if "finish" in choice:
            if len(steps) < 10 and "early" not in reminded:      # 實測逢甲：試了五步就說「還沒公告」
                reminded.add("early")
                goal += ("\n提醒：你剛才太早結束。請換別的路再試：打開招生首頁或公告列表、看「歷年」「簡章下載」、"
                         "換關鍵字（例如寒假、暑假、單獨招生、招生委員會）。")
                trail.append("想結束，被要求換一條路再試")
                continue
            return None, trail, choice["finish"][:200]
        try:
            result = agent_engine._execute(by_tool, choice.get("tool"), choice.get("args"))
        except AIUnavailable as exc:
            result = {"error": str(exc)[:120]}
        steps.append({"tool": choice.get("tool"), "args": choice.get("args") or {}, "result": result,
                      "model_parts": choice.get("model_parts")})
        trail.append((result.get("summary") or result.get("error") or "")[:140])
        if adopted:
            return adopted, trail, ""
    return None, trail, f"試了 {MAX_STEPS} 步還是找不到"


# ---------- 3. 讀簡章 ----------

def _prompt(school, channel, year, body, programs):
    """簡章文字前面接兩段指示：這個 Agent 自己的 SKILL.md，加上共用的讀簡章規則。"""
    categories = "、".join(f"{key}（{label}）" for key, label in ALL_LABELS.items())
    listed = "\n".join(f"{n}. {row['name']}" + (f"（{row['class_name']}）" if row["class_name"] else "")
                       for n, row in enumerate(programs, 1))
    own = agent_skills.instructions(CHANNELS[channel]["skill"])
    if programs and CHANNELS[channel]["category"] == TRANSFER_CATEGORY:     # 轉學考的第二步：科系已經列好，只問評分
        own = "這次只問上面這些學系的評分項目，一個學系一筆，name 照抄上面的名稱。二、三年級規定不同時，用有書面審查的那個年級。"
    return f"""以下是「{school}」{year} 學年度「{CHANNELS[channel]['label']}」招生簡章的文字，每頁開頭有【PDF 第 N 頁】。
{"要整理的科系：" + chr(10) + listed if programs else ""}

{own}

{agent_skills.instructions("read-brochure-rules", 資料類別=categories)}

{body}"""


def _marked(pages, numbers):
    return "\n".join(f"【PDF 第 {n} 頁】\n{pages[n - 1]}" for n in numbers)


_NOT_PAPER = re.compile(r"面試|口試|筆試|統測|統一入學測驗|學科考試|術科")


def check_items(raw_items, page_text):
    """評分項目回原文核對：名稱和百分比那一頁都要有寫、加起來 100；有一項不對就整組不用。

    AI 常把面試也列進來（實測彰化師大：資料審查 50、面試 50），或只給書審那幾項（樹德：書審 80、面試 20）。
    核對完拿掉面試和筆試，剩下的照比例換算成佔書面審查的百分比。
    """
    items, text, plain = [], forms._norm(page_text), unicodedata.normalize("NFKC", page_text or "")
    sign = r"\s*(?:%|分)" if re.search(r"\d\s*%", plain) else r"(?!\d)"     # 那一頁用「50%」寫，就要真的有「50%」；表頭寫 % 的只比數字

    thousand = re.search(r"1,?000\s*分", plain)      # 有的學校總分是 1,000 分（實測美和）：40% 會寫成 400 分

    def printed(number):
        return thousand and re.search(rf"(?<!\d){number * 10}\s*分", plain) or re.search(rf"(?<!\d){number}{sign}", plain)

    for raw in raw_items or []:
        name, weight = str(raw.get("name") or "").strip()[:100], raw.get("weight")
        if not name or isinstance(weight, bool) or not isinstance(weight, int) or not 1 <= weight <= 100:
            return []
        if weight != 100 and not printed(weight):
            return []
        if forms._norm(name)[:4] not in text and not re.search(r"^書面|^資料審查|^書審", name):
            return []
        items.append({"name": name, "weight": weight, "requirement": str(raw.get("requirement") or "").strip()[:500] or None,
                      "categories": [key for key in raw.get("categories") or [] if key in ALL_LABELS]})
    paper = [item for item in items if not _NOT_PAPER.search(item["name"])]
    total, rest = sum(item["weight"] for item in paper), 100 - sum(item["weight"] for item in items)
    if not paper or rest < 0 or rest and not (_NOT_PAPER.search(text) and printed(rest)):
        return []
    shares = [item["weight"] * 100 // total for item in paper]
    for index in sorted(range(len(paper)), key=lambda n: -(paper[n]["weight"] * 100 % total))[:100 - sum(shares)]:
        shares[index] += 1
    return [{**item, "weight": share} for item, share in zip(paper, shares)]


def _page_window(pages, page):
    """那一頁加前後各一頁（表格常跨頁）；沒給頁碼就看整本。"""
    if isinstance(page, int) and 1 <= page <= len(pages):
        return "".join(pages[max(0, page - 2):page + 1])
    return "".join(pages)


def _core_name(name):
    """科系名稱的主幹：「資訊管理系(夜間班)」「物理學系光電組」→「資訊管理系」「物理學系」。"""
    plain = forms._norm(re.sub(r"[（(].*?[）)]", "", name or ""))
    found = re.match(r".*?(?:系|學程|學院)", plain)
    return found.group() if found else plain


def match_program(raw, programs, batch):
    """AI 這一筆講的是哪個科系。用名稱對，編號只在名稱相符時才信：實測淡江，AI 把簡章印的系代號當成編號。"""
    name, number = forms._norm(str(raw.get("name") or "")), raw.get("number")
    listed = {index: forms._norm(programs[index]["name"]) for index in batch}
    claimed = batch[number - 1] if isinstance(number, int) and 1 <= number <= len(batch) else None
    exact = [index for index, known in listed.items() if known == name]
    if len(exact) == 1:
        return exact[0]
    if claimed is not None and (not name or _core_name(name) == _core_name(listed[claimed])):
        return claimed
    near = [index for index, known in listed.items() if len(name) > 2 and (known in name or name in known)]
    return near[0] if len(near) == 1 else None


def _each_on_one_page(raw_items, pair):
    """兩頁連著看時，每一項的名稱和百分比要印在同一頁。

    實測臺中科大進修部：這一頁只列四樣應繳資料，「25%」是下一頁退伍軍人加分的，AI 平均分成四項各 25% 卻通過。
    """
    for raw in raw_items or []:
        name, weight = forms._norm(str(raw.get("name") or ""))[:4], raw.get("weight")
        if not any(name in forms._norm(page) and (weight == 100 or re.search(
                rf"(?<!\d){weight}\s*(?:%|分|(?!\d))", unicodedata.normalize("NFKC", page))) for page in pair):
            return False
    return True


def find_items(raw, pages, name, others=()):
    """核對評分項目：先看 AI 說的那一頁，對不上再翻整本（AI 常報錯頁碼）。

    那一頁要寫到這個科系，或者沒有寫到任何別的科系（全校共用的規定）。
    實測彰化師大：不擋的話，物理系會配到隔壁頁數學系的評分。
    """
    own = _core_name(name)
    rivals = {_core_name(other) for other in others} - {own}
    claimed = [n for n in (raw.get("items_page"), raw.get("page")) if isinstance(n, int) and 1 <= n <= len(pages)]
    for number in dict.fromkeys([*claimed, *range(1, len(pages) + 1)]):
        # 表格可能跨到下一頁；只有 AI 指出的那一頁才連下一頁一起看，免得兩頁各湊一半
        for text in [pages[number - 1]] + (["".join(pages[number - 1:number + 1])] if number in claimed else []):
            here, plain = forms._norm(pages[number - 1]), forms._norm(text)
            if own not in here and any(rival in plain for rival in rivals):
                continue
            if text != pages[number - 1] and not _each_on_one_page(raw.get("items"), pages[number - 1:number + 1]):
                continue
            items = check_items(raw.get("items"), text)
            if items:
                return items
    return _whole_review(raw, pages, own, rivals)


# 「在校成績 50%」「學業分數 10%」：在校成績另外算，不能併進書面審查
_GRADES_SHARE = re.compile(r"(?:在校|學業|學畢業|歷年成績)[^%]{0,14}?(?<!\d)\d{1,2}%")


def _whole_review(raw, pages, own, rivals):
    """細項配分對不上原文（多半是簡章沒寫、AI 自己平均分）：那些數字不能用，只記「書面審查」一項和要繳什麼。"""
    listed = [item for item in raw.get("items") or [] if isinstance(item, dict) and not _NOT_PAPER.search(str(item.get("name")))]
    for page in pages:
        text = forms._norm(page)
        if not re.search(r"書面|資料審查|備審|書審", text) or own not in text and any(rival in text for rival in rivals):
            continue
        names = [str(item["name"]).strip()[:60] for item in listed if forms._norm(str(item.get("name") or ""))[:4] in text]
        if _GRADES_SHARE.search(text):      # 實測吳鳳：書面 90%、學業 10%，記成書面 100% 就錯了
            return []
        if names and len(names) * 2 >= len(listed):
            keys = {key for item in listed for key in item.get("categories") or []}
            return [{"name": "書面審查", "weight": 100, "requirement": ("各項各佔幾分系統讀不準，請看簡章。要繳：" + "、".join(names))[:500],
                     "categories": [key for key in ALL_LABELS if key in keys]}]
    return []


LOCAL_CHARS = 8000      # 本機 AI 一次最多讀的簡章字數（12-24 實測：整本送會被退回 400；顯示卡 8GB 開不了更大）
LOCAL_BATCH = 4         # 本機 AI 一次問幾個科系：問太多，回答會寫不完


def _local_only():
    """目前排第一的 AI 是不是本機的（能讀的長度小很多）。"""
    from app.services import ai_gateway
    try:
        return (ai_gateway.order() or [""])[0] == "ollama"
    except RuntimeError:        # 沒有啟動系統時（單獨測試這支程式）
        return False


def _split_pages(pages, numbers, limit):
    """把頁碼分成幾批，每批字數不超過 limit；單頁太長就自己一批。"""
    batches, size = [], 0
    for n in numbers:
        if not batches or size + len(pages[n - 1]) > limit:
            batches.append([])
            size = 0
        batches[-1].append(n)
        size += len(pages[n - 1])
    return batches


def read_brochure(school, channel, year, brochure, programs, generate):
    """讓 AI 讀簡章，回傳核對過的科系清單。programs 有給（官方名單）就只補評分項目，沒給就從簡章列出科系。"""
    pages = brochure["pages"]
    if channel == "skill":      # 一百多頁的聯合簡章：只給有寫到這所學校的頁
        key = forms._norm(school).replace("台", "臺")
        numbers = [n for n, text in enumerate(pages, 1) if key in forms._norm(text).replace("台", "臺")]
        groups = [numbers] if numbers else []
    elif programs:
        groups = [list(range(1, len(pages) + 1))]
    else:
        groups = [list(range(start, min(start + CHUNK, len(pages) + 1))) for start in range(1, len(pages) + 1, CHUNK)]
    local = _local_only()
    if local:
        groups = [batch for numbers in groups for batch in _split_pages(pages, numbers, LOCAL_CHARS)]
    whole, found = forms._norm("".join(pages)), {}

    asked = []

    def ask(numbers, batch, schema):
        asked.append(1)     # 這一步最久：每問一次說一行，管理員才知道沒有當掉
        names = "、".join(row["name"] for row in batch[:2]) + ("…" if len(batch) > 2 else "")
        _say(channel, f"{school}：第 {len(asked)} 次問 AI，" + (f"問 {len(batch)} 個科系的配分（{names}）" if batch else "請它列出簡章裡的科系"))
        for attempt in range(2):        # AI 偶爾回傳壞掉的內容，再問一次
            try:
                answer = generate(_prompt(school, channel, year, _marked(pages, numbers), batch), schema) or {}
                return [raw for raw in answer.get("departments") or [] if isinstance(raw, dict)]
            except (AIUnavailable, ValueError, TypeError):
                if attempt:
                    raise

    def checked(raw, name, names):
        page, code = raw.get("page"), str(raw.get("program_code") or "")
        page = page if isinstance(page, int) and 1 <= page <= len(pages) else None
        exam = str(raw.get("exam") or "").strip()[:150]
        return {"page": page, "exam": "" if re.search(r"^[免無]|書面|轉學考|日間部|進修部", exam) else exam,
                "items": find_items(raw, pages, name, names),
                "code": code if re.fullmatch(r"\d{6}", code) and code in forms._norm(_page_window(pages, page)) else None}

    def score(programs, schema):
        """逐系問評分項目。AI 會漏答，只拿還沒有評分項目的再問，最多三輪。"""
        answers, names = {}, [program["name"] for program in programs]
        if local:       # 本機 AI：每次問幾個科系，只給有寫這幾個科系、又有配分的頁
            texts = [forms._norm(text) for text in pages]
            allowed = sorted({n for numbers in groups for n in numbers})    # 聯合簡章只能看有寫到這所學校的頁
            short = sum(len(pages[n - 1]) for n in allowed) <= LOCAL_CHARS  # 短簡章整本送，不挑頁
            all_keys = [key for key in (forms._norm(re.sub(r"[（(].*?[）)]", "", name)) for name in names) if key]
            scored = [n for n in allowed if re.search(r"[%％]|配分|占分|佔分|比例", texts[n - 1])]
            shared = [n for n in scored if not any(key in texts[n - 1] for key in all_keys)]    # 全校共用、或表格跨頁
            for start in range(0, len(programs), LOCAL_BATCH):
                batch = list(range(start, min(start + LOCAL_BATCH, len(programs))))
                keys = [forms._norm(re.sub(r"[（(].*?[）)]", "", names[index])) for index in batch]
                own = [n for n in scored if any(key and key in texts[n - 1] for key in keys)]
                numbers = allowed if short else own + [n for n in shared if n not in own]   # 先問有寫科系的頁
                for part in _split_pages(pages, numbers, LOCAL_CHARS):
                    left = [index for index in batch if not answers.get(index, {}).get("items")]
                    if not left:
                        break
                    for raw in ask(part, [programs[index] for index in left], schema):
                        index = match_program(raw, programs, left)
                        if index is not None:
                            row = checked(raw, programs[index]["name"], names)
                            if index not in answers or row["items"]:
                                answers[index] = row
            return answers
        for numbers in groups if schema is not OPEN_SCORES else [list(range(1, len(pages) + 1))]:
            for _ in range(3):
                left = [index for index in range(len(programs)) if not answers.get(index, {}).get("items")]
                before = sum(bool(row["items"]) for row in answers.values())
                for start in range(0, len(left), 20):
                    batch = left[start:start + 20]
                    for raw in ask(numbers, [programs[index] for index in batch], schema):
                        index = match_program(raw, programs, batch)
                        if index is None:
                            continue
                        row = checked(raw, programs[index]["name"], names)
                        if index not in answers or row["items"]:
                            answers[index] = row
                if not left or len(answers) == len(programs) and before == sum(bool(row["items"]) for row in answers.values()):
                    break               # 每個科系都答過，而且這一輪沒有進展：簡章真的沒寫
        return answers

    empty = {"page": None, "items": [], "exam": "", "code": None}
    if programs:
        answers = score(programs, SKILL_SCHEMA if channel == "skill" else LISTED_SCHEMA)
        return [{**program, **answers.get(index, empty)} for index, program in enumerate(programs)]
    for numbers in groups:          # 轉學考：先列出科系，再逐系問評分，一次問兩件事會漏（實測淡江、彰化師大）
        for raw in ask(numbers, [], OPEN_SCHEMA):
            # 有的簡章二、三年級分兩張表，合成同一個科系
            name = re.sub(r"[（(]?[二三]年級[)）]?$", "", " ".join(str(raw.get("name") or "").split()))[:100].strip()
            key, quota = forms._norm(name), str(raw.get("grades") or "").strip()[:40]
            if len(key) < 3 or key not in whole or not re.search(r"系|學程|班|學院", name):
                continue
            if key in found:
                if quota and quota not in found[key]["quota_text"]:
                    found[key]["quota_text"] = f"{found[key]['quota_text']}；{quota}".strip("；")[:80]
                continue
            found[key] = {**checked(raw, name, ()), "items": [], "name": name, "class_name": "", "quota_text": quota}
    rows = list(found.values())
    for index, answer in score(rows, OPEN_SCORES).items():
        rows[index] = {**rows[index], **{key: value for key, value in answer.items() if value}}
    return rows


# ---------- 一所學校 ----------

def _known_brochure(entry, school, channel, year, fetch):
    """這個學年度已經找到過的簡章：還打得開、核對也對，就直接用，不用重找。"""
    try:
        pages = forms._pdf_pages(fetch(entry["known"])[0]) if entry.get("known") else None
    except Exception:
        return None
    return {"url": entry["known"], "pages": pages} if pages and is_brochure(pages, school, channel, year) else None


REPORT = {}     # {管道: 函式}：派工時掛上去，Agent 每做一步就說一行給管理員看；沒掛就不說


def _say(channel, text):
    report = REPORT.get(channel)
    if report:
        report(text)


def survey_school(entry, channel, year, fetch, generate, search, shared=None, decide=None):
    """查一所學校；不碰資料庫，所以可以好幾所同時查。"""
    school = entry["school"]
    _say(channel, f"{school}：讀官方名單上的招生科系")
    result = {"school": school, "status": "failed", "reason": "", "url": None, "page_url": entry.get("list_url"), "programs": [], "steps": []}
    programs, start = list(entry.get("stored") or []), list(entry["start"])
    try:
        if entry.get("list_url"):
            page = _html(entry["list_url"], fetch)
            body = page[page.find("招生校系(科)組"):]
            programs = parse_programs(body)
            if not programs:
                return {**result, "status": "none", "reason": "官方名單沒有列出招生科系"}
            if channel != "skill":
                detail = _html(urljoin(entry["root"], programs[0]["href"]), fetch)
                link = re.search(r'href="(https?://[^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*本校招生網頁', detail)
                start += [unescape(link.group(1))] if link else []
        result["programs"] = [{**row, "page": None, "items": [], "exam": "", "code": None} for row in programs]
        brochure, said = shared or _known_brochure(entry, school, channel, year, fetch), ""
        _say(channel, f"{school}：名單上有 {len(programs)} 個科系，" + ("簡章之前找過，直接用" if brochure else f"開始找 {year} 學年度的簡章"))
        if brochure is None and decide:
            try:
                for _ in range(2):      # 搜尋結果每次不太一樣，第一次沒找到就重新來過一次
                    brochure, steps, said = hunt_brochure(school, channel, year, start, fetch, search, decide)
                    result["steps"] += steps
                    if brochure:
                        break
            except AIUnavailable:       # AI 額度用完或連不上
                pass
            if brochure is None:            # AI 沒找到：再照固定順序找一遍，兩種方法互相補
                brochure = find_brochure(school, channel, year, start, fetch, search)
                if brochure:
                    result["steps"].append("AI 沒找到，改照固定順序找到了")
        elif brochure is None:
            brochure = find_brochure(school, channel, year, start, fetch, search)
    except Exception as exc:
        return {**result, "status": "listed" if programs else "failed", "reason": f"查詢中斷：{base.readable_error(exc)}"[:200]}
    if brochure is None:
        reason = said or f"學校網站上找不到 {year} 學年度的簡章 PDF，要人工查"
        return {**result, "status": "listed" if programs else "failed", "reason": reason, "page_url": (start or [result["page_url"]])[0]}
    result["url"], result["files"] = brochure["url"], brochure.get("files") or [brochure["url"]]
    _say(channel, f"{school}：簡章找到了，AI 正在讀各系的配分（這一步最久）")
    try:
        result["programs"] = read_brochure(school, channel, year, brochure, programs, generate)
    except Exception as exc:
        return {**result, "status": "listed" if programs else "failed", "reason": f"AI 這次沒有給出可用的結果：{exc}"[:200]}
    if not result["programs"]:
        return {**result, "status": "none", "reason": "簡章裡沒有列出可以轉入的科系"}
    return {**result, "status": "found"}


# ---------- 4. 存成候選 ----------

def _school_key(name):
    return base._normalize_name(re.sub(r"^.*?財團法人", "", name or ""))


def _code(channel, school, row):
    if channel == "skill":
        official = row.get("code") or (row["pid"][-6:] if row["pid"].startswith("206") else None)
        return official or f"SKL-{row['pid']}"
    prefix = CHANNELS[channel]["prefix"]
    if row.get("pid"):
        return f"{prefix}{row['pid']}"
    return prefix + hashlib.sha1(f"{school}|{forms._norm(row['name'])}".encode()).hexdigest()[:12].upper()


# AI 有時把考試日期、招生方式或審查佔分填進考科那一格（實測高師大、真理、嘉義），那些不是考科
_NOT_SUBJECT = re.compile(r"\d+\s*[年月日%％]|審查|招生|聯招|面試|口試|書審|統測|統一入學|年級|資料|自傳|[類班]$|進修部")


def _note(channel, year, row, result):
    # 簡章拆成好幾個檔時，頁碼是合起來算的，寫出來會對不上，所以不寫
    where = f"第 {row['page']} 頁" if row.get("page") and result["url"] and len(result.get("files") or []) < 2 else ""
    quota = f"名額 {row['quota']} 名" if row.get("quota") else row.get("quota_text") or ""
    parts = [f"{year} 學年度{CHANNELS[channel]['label']}", quota, f"簡章{where}" if result["url"] else "簡章待人工查",
             f"考科：{row['exam']}" if row.get("exam") and not _NOT_SUBJECT.search(row["exam"]) else ""]
    return "；".join(part for part in parts if part)[:255]


def save_school(result, channel, year):
    """一所學校存成候選；回傳 (新增, 已經有的)。人工建的、已核准的都不動，只更新還沒核准的候選。"""
    added = known = 0
    wanted = CHANNELS[channel]["category"]
    existing = {}
    for program in AdmissionProgram.query.filter_by(admission_year=year):
        if _school_key(program.school_name) == _school_key(result["school"]):
            existing.setdefault((base._normalize_name(program.department_name), program.admission_category), program)
    codes = {code for (code,) in db.session.query(AdmissionProgram.program_code).filter_by(admission_year=year)}
    for row in result["programs"]:
        category = wanted or row["class_name"] or "不限類別"
        plain = base._normalize_name(re.sub(r"[（(].*?[）)]", "", row["name"]))
        program = existing.get((base._normalize_name(row["name"]), category)) or existing.get((plain, category))
        if program and not (program.data_origin == "agent" and program.status == "candidate"):
            known += 1
            continue
        if program is None:
            code = _code(channel, result["school"], row)
            if code in codes:
                code = (f"{code}-{row.get('pid', '')[-4:]}" if row.get("pid") else code + "-2")[:20]
            if code in codes:
                continue
            codes.add(code)
            program = AdmissionProgram(program_code=code, admission_year=year, school_name=result["school"],
                                       department_name=row["name"], admission_category=category, status="candidate",
                                       data_origin="agent")
            db.session.add(program)
            existing[(base._normalize_name(row["name"]), category)] = program
            added += 1
        else:
            known += 1
        program.source_url = (result["url"] or result["page_url"] or "")[:500] or None
        program.source_note = _note(channel, year, row, result)
        program.checked_at = date.today()
        if row["items"]:        # 這次沒讀到就留著上次的，不要把查到的洗掉
            program.items = [AdmissionRequirementItem(
                source_item_name=item["name"], weight_percent=item["weight"], mapped_categories=",".join(item["categories"]),
                mapping_status="pending", requirement=item["requirement"], sort_order=order)
                for order, item in enumerate(row["items"])]
    return added, known


# ---------- 執行 ----------

def _now():
    return datetime.now(timezone.utc)


def run(task, channel, year, school=None, fetch=None, generate=None, search=None, decide=None):
    """跑一個管道；每查完一所就存一次，中途停掉前面的還在。school：只查這一所。"""
    from app.services import ai_gateway
    app = current_app._get_current_object()
    workers = WORKERS if generate is None else 1
    if generate is None:
        search = search or search_web
        # 下一步由 AI 決定；沒有能決定步驟的 AI 時 decide 是 None，改走固定順序
        decide = decide or agent_engine.pick_decider(agent_skills.instructions("find-brochure"), feature="admission_agent")

        def generate(prompt, schema):
            return ai_gateway.generate_json(prompt, schema, feature="admission_agent")[0]
    fetch = fetch or _fetch
    list_note = ""
    try:
        entries = official_schools(channel, year, fetch)
    except OSError as exc:      # 連不到官方名單：改用已存的名單，不要整個停掉
        current_app.logger.warning("官方學校名單抓不到：%s", exc)
        entries = saved_schools(channel, year)
        if not entries:
            raise ValueError(base.readable_error(exc)) from exc
        list_note = "這次連不到官方學校名單，改用系統已存的名單查；新加入的學校可能沒有列出來。"
    if school:
        entries = [entry for entry in entries if _school_key(entry["school"]) == _school_key(school)]
        if not entries:
            raise ValueError(f"官方名單裡沒有「{school}」")
    shared = None
    if channel == "skill":      # 技優是聯合簡章，全部學校共用一本
        url = entries[0].get("brochure") if entries else None
        if not url:
            raise ValueError("招策會網頁上沒有聯合簡章的下載連結")
        shared = {"url": url, "pages": forms._pdf_pages(fetch(url)[0])}
    for program in candidates(channel, year):
        for entry in entries:
            if ("pdf" in (program.source_url or "").lower() or "file" in (program.source_url or "").lower()) and (
                    _school_key(entry["school"]) == _school_key(program.school_name)):
                entry["known"] = program.source_url
    rows, totals = [], {"programs": 0, "added": 0, "known": 0, "scored": 0}
    whole = _last_whole(channel, year, task)
    before = {row["school"]: row for row in ((whole.result_json or {}).get("schools") or [])} if whole else {}
    broke = []      # AI 預付額度用完：後面的學校不再問，也不拿空結果蓋掉上次查到的

    def watch(ask):
        def asked(*args):
            try:
                return ask(*args)
            except AIUnavailable as exc:
                if OUT_OF_CREDIT in str(exc):
                    broke.append(str(exc))
                raise
        return asked
    generate, decide = watch(generate), decide and watch(decide)

    def look(entry):
        result = None if broke else survey_school(entry, channel, year, fetch, generate, search, shared, decide)
        if not broke or result and result["status"] == "found" and all(row["items"] for row in result["programs"]):
            return result
        return {"school": entry["school"], "skipped": True}

    def save_progress():
        task.result_json = {"channel": channel, "year": year, "school": school, "done": len(rows), "total": len(entries),
                            "beat": _now().isoformat(), **totals, "stopped": broke[0] if broke else "", "list_note": list_note, "schools": sorted(rows, key=lambda row: row["order"])}
        db.session.commit()

    def work(entry):
        with app.app_context():
            try:
                return look(entry)
            finally:
                db.session.remove()

    def keep(order, result):
        if result.get("skipped"):
            row = before.get(result["school"]) or {
                "school": result["school"], "status": "skipped", "reason": "AI 額度用完，這次還沒查到這所", "url": None, "page_url": None,
                "programs": 0, "scored": 0, "added": 0, "steps": []}
            rows.append({**row, "order": order})
            for key in ("programs", "scored"):
                totals[key] += row[key]
            return save_progress()
        try:
            if list_note and not result["url"]:     # 用舊名單又沒找到簡章：沒有新東西，不要蓋掉已存的出處
                added, known = 0, len(result["programs"])
            else:
                added, known = save_school(result, channel, year)
            db.session.commit()
        except Exception as exc:    # 一所學校存不進去，不能連累其他學校
            db.session.rollback()
            current_app.logger.warning("候選校系存檔失敗：%s", result["school"], exc_info=True)
            result, added, known = {**result, "status": "failed", "reason": f"存檔失敗：{exc}"[:200]}, 0, 0
        scored = sum(1 for row in result["programs"] if row["items"])
        for key, value in (("programs", len(result["programs"])), ("added", added), ("known", known), ("scored", scored)):
            totals[key] += value
        _say(channel, f"{result['school']}：查完，{len(result['programs'])} 個科系、{scored} 個讀到配分、新增 {added} 個候選"
                      + (f"（{result['reason']}）" if result["reason"] else ""))
        rows.append({"order": order, "school": result["school"], "status": result["status"], "reason": result["reason"],
                     "url": result["url"], "page_url": result["page_url"], "programs": len(result["programs"]),
                     "scored": scored, "added": added, "steps": result["steps"]})
        save_progress()

    _say(channel, f"官方名單拿到了，這次要查 {len(entries)} 所學校")
    save_progress()
    if workers == 1:
        for order, entry in enumerate(entries):
            keep(order, look(entry))
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = {pool.submit(work, entry): order for order, entry in enumerate(entries)}
            for job in as_completed(jobs):
                keep(jobs[job], job.result())
    if school and whole and not broke:      # 只重查一所：把新結果放回整個管道的結果表
        old = whole.result_json
        merged = [{**rows[0], "order": row["order"]} if row["school"] == rows[0]["school"] else row for row in old.get("schools") or []]
        whole.result_json = {**old, "schools": merged, **{key: sum(row[key] for row in merged) for key in ("programs", "scored")}}
    task.status, task.finished_at = "succeeded", _now()
    db.session.commit()
    return task


# 讀寫的資料表：AI 代理工作
# 功能 A-07｜共用程式
def start(requester, channel, year, school=None):
    """按鈕用：這個管道的 Agent 在背景執行。同一個管道正在跑就回傳 None；不同管道可以同時跑。"""
    if running(channel):
        return None
    task = AgentTask(task_type=TASK_TYPE, requester_id=requester.id, target_type=channel, target_id=year, status="running",
                     started_at=_now(), result_json={"channel": channel, "year": year, "school": school, "done": 0, "total": 0,
                                                     "beat": _now().isoformat(), "schools": []})
    db.session.add(task)
    db.session.commit()
    app, task_id = current_app._get_current_object(), task.id

    def work():
        with app.app_context():
            try:
                run(db.session.get(AgentTask, task_id), channel, year, school)
            except Exception as exc:  # 背景工作不能默默消失，要留下失敗紀錄
                db.session.rollback()
                current_app.logger.warning("簡章 Agent 失敗", exc_info=True)     # 英文原因留在紀錄
                row = db.session.get(AgentTask, task_id)
                row.status, row.error_message, row.finished_at = "failed", base.readable_error(exc)[:500], _now()
                db.session.commit()
            finally:
                db.session.remove()

    threading.Thread(target=work, name=f"admission-{channel}-{task_id}", daemon=True).start()
    return task


def running(channel):
    """這個管道正在跑的那一次；太久沒有新進度（系統重開過）就不算。"""
    for task in (AgentTask.query.filter_by(task_type=TASK_TYPE, target_type=channel, status="running")
                 .order_by(AgentTask.id.desc()).limit(3)):
        beat = (task.result_json or {}).get("beat")
        if beat and _now() - datetime.fromisoformat(beat) < STALE:
            return task
    return None


def latest(channel, year):
    """這個管道、這個學年度最近一次「整個管道」的結果；正在跑的單校查詢也看得到進度。"""
    tasks = (AgentTask.query.filter_by(task_type=TASK_TYPE, target_type=channel, target_id=year)
             .order_by(AgentTask.id.desc()).limit(20).all())
    if tasks and tasks[0].status == "running":
        return tasks[0]
    whole = next((task for task in tasks if not _one_school(task)), None)
    if whole and whole.status == "failed":
        # 12-24 回報 F-461：整批失敗之後單查成功，畫面還停在那次舊的失敗 → 改顯示查得到的結果
        good = next((task for task in tasks if task.id > whole.id and task.status == "succeeded"), None)
        if good:
            return _last_whole(channel, year, good) or good
    return whole or (tasks[0] if tasks else None)


def _one_school(task):
    """這次只查哪一所；查整個管道時是空的。"""
    return (task.result_json or {}).get("school")


def last_single(channel, year):
    """最近一次如果是單查一所學校，回傳那一次，讓管理員知道剛剛查的結果。"""
    task = (AgentTask.query.filter_by(task_type=TASK_TYPE, target_type=channel, target_id=year)
            .order_by(AgentTask.id.desc()).first())
    return task if task and task.status in ("succeeded", "failed") and _one_school(task) else None


def _last_whole(channel, year, task):
    """這次之前，最近一次查整個管道的結果。"""
    tasks = (AgentTask.query.filter_by(task_type=TASK_TYPE, target_type=channel, target_id=year, status="succeeded")
             .order_by(AgentTask.id.desc()).limit(20))
    return next((row for row in tasks if row.id != task.id and not (row.result_json or {}).get("school")), None)


def candidates(channel, year):
    """這個管道 Agent 找到、還沒核准的校系。"""
    return [row for row in AdmissionProgram.query.filter_by(admission_year=year, status="candidate", data_origin="agent")
            if forms.channel_of(row) == channel]


def _pending_forms(channel, year):
    # 校系跟著表件一次查回來，不要逐筆再查
    return [row for row in AdmissionRequiredForm.query.join(AdmissionRequiredForm.program).options(
        contains_eager(AdmissionRequiredForm.program)).filter(
        AdmissionProgram.admission_year == year, AdmissionRequiredForm.status == "pending")
        if forms.channel_of(row.program) == channel]


def _count_by_channel(query):
    """各管道的筆數。只請資料庫照「學校＋招生類別」數好，不把整批資料載進來。"""
    counts = dict.fromkeys(CHANNELS, 0)
    for row in (query.with_entities(AdmissionProgram.school_name, AdmissionProgram.admission_category,
                                    db.func.count().label("total"))
                .group_by(AdmissionProgram.school_name, AdmissionProgram.admission_category)):
        counts[forms.channel_of(row)] += row.total
    return counts


def waiting_programs(year):
    """每個管道待核准的校系數；條件要和 candidates() 一樣。"""
    return _count_by_channel(AdmissionProgram.query.filter_by(admission_year=year, status="candidate", data_origin="agent"))


def waiting_forms(year):
    """每個管道待核准的表件數；條件要和 _pending_forms() 一樣。"""
    return _count_by_channel(AdmissionProgram.query.join(
        AdmissionRequiredForm, AdmissionRequiredForm.rule_version_id == AdmissionProgram.id).filter(
        AdmissionProgram.admission_year == year, AdmissionRequiredForm.status == "pending"))


# 功能 A-07｜共用程式
def forms_by_school(year):
    """系統裡這一年的指定表件，一所學校一個管道一組；待核准的排前面。"""
    groups = {}
    query = AdmissionRequiredForm.query.join(AdmissionRequiredForm.program).options(
        contains_eager(AdmissionRequiredForm.program)).filter(AdmissionProgram.admission_year == year)
    for row in query.order_by(AdmissionProgram.school_name, AdmissionRequiredForm.id):
        channel = forms.channel_of(row.program)
        group = groups.setdefault((row.program.school_name, channel), {
            "school": row.program.school_name, "channel": channel, "channel_label": CHANNELS[channel]["label"],
            "program_id": row.program.id, "programs": set(), "forms": {}, "pending": 0, "open_programs": set()})
        group["programs"].add(row.program.department_name)
        group["pending"] += row.status == "pending"
        if row.program.status == "published":
            group["open_programs"].add(row.program.department_name)
        form = group["forms"].setdefault((row.label, row.appendix_ref, row.filled_by), {"row": row, "programs": set()})
        form["programs"].add(row.program.department_name)
    for group in groups.values():
        group["open"] = len(group["open_programs"])      # 幾個科系已經開放：沒開放的，表件核准了學生還是看不到
    return sorted(groups.values(), key=lambda group: (not group["pending"], group["school"]))


def approve_programs(channel, year):
    """管理員一次核准這個管道找到的候選；只動 Agent 找到的。"""
    rows = candidates(channel, year)
    for program in rows:
        program.status = "published"
    return len(rows)


def approve_forms(channel, year, school=None):
    """school 有給就只核准那一所，方便對照完一本簡章就核准一本。"""
    rows = [row for row in _pending_forms(channel, year) if not school or row.program.school_name == school]
    for row in rows:
        row.status = "confirmed"
    return len(rows)


# 功能 A-07｜共用程式
def overview(year):
    """管理員頁面要顯示的每個 Agent：狀態、結果、待核准數。"""
    cards, waiting = [], waiting_programs(year)     # 五個管道一起數，不要每個管道各查一次
    for key, config in CHANNELS.items():
        task, single = latest(key, year), last_single(key, year)
        result = (task.result_json or {}) if task else {}
        schools = result.get("schools", [])
        cards.append({"key": key, **config, "task": task, "result": result, "running": running(key),
                      "error": base.readable_error(task.error_message or "") if task else "",     # 舊紀錄存的是英文，顯示時再換成中文
                      "single": single, "single_error": base.readable_error(single.error_message or "") if single else "",
                      "waiting": waiting[key],
                      "problems": [row for row in schools if row["status"] in ("listed", "failed")],
                      "counts": {status: sum(1 for row in schools if row["status"] == status) for status in STATUS_LABELS}})
    return cards
