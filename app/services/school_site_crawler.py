"""到各校招生網站找簡章連結（2026-11-27 使用者：查找簡章不要只限定 Gemini；Agent 要定期抓各校最新招生資訊）。

原本「上網找來源」靠 Gemini 內建的 Google 搜尋，其他 AI（OpenAI 相容、Anthropic、本機 Ollama）沒有這個功能。
這裡改用不靠 AI 的做法：照系統的各校招生網址清單（admission_school_links.csv、schools.csv 的招生網站），
打開各校官方招生頁，找出文字或網址含「簡章」、而且和二技或轉學有關的連結，登記成監看來源。
後面的「檢查更新」「擷取加權」照舊；擷取用「AI 設定」裡任一家 AI。

安全：只連學校（.edu.tw）與政府（.gov.tw）網址；每頁有逾時與大小上限；只讀公開網頁，不送任何學生資料。
"""
import csv
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

from app.models import PublicSource

CONTENT = Path(__file__).resolve().parents[1] / "content"
SOURCE_PREFIX = "Agent 找到（學校網站）："
BROCHURE_WORDS = ("簡章",)
TOPIC_WORDS = ("二技", "二年制", "轉學", "插班", "轉學生", "暑轉", "寒轉", "技優", "進修部")
SKIP_WORDS = ("碩士", "博士", "研究所", "在職專班", "外國學生", "僑生", "陸生", "身心障礙", "退除役", "退伍軍人",
              "大陸地區", "師資", "產學攜手", "歷史公告")
# 民國年：「115學年度」「114暑轉」這類寫法（2026-11-27 實跑發現同一頁會列好幾年）
YEAR_PATTERN = re.compile(r"(?<!\d)(1[01]\d)(?=\s*(?:學|年|暑|寒|轉|二技|簡章|夏|冬))")


# 功能 A-07｜共用程式
def school_admission_urls():
    """各校招生網站（官方網址、去重複），回傳 [(學校, 網址)]。"""
    from app.services.admission_agent_service import official_url
    rows, seen = [], set()
    for filename, column in (("admission_school_links.csv", "招生網址"), ("schools.csv", "招生網站")):
        path = CONTENT / filename
        if not path.is_file():
            continue
        with open(path, encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                url = (row.get(column) or "").strip()
                if url and official_url(url) and url not in seen:
                    seen.add(url)
                    rows.append(((row.get("學校") or "").strip(), url))
    return rows


def _decode(content):
    for encoding in ("utf-8", "big5", "cp950"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, AttributeError):
            continue
    return content.decode("utf-8", "ignore") if isinstance(content, bytes) else str(content)


# 功能 A-07｜共用程式
def brochure_links(html, base_url):
    """一頁裡的簡章連結：文字或網址有「簡章」、和二技／轉學有關、不是研究所等，而且是官方網址。回傳 [(標題, 網址)]。"""
    from app.services.admission_agent_service import official_url
    from app.services.form_source_agent import parse_links
    links, _title = parse_links(html)
    found, seen = [], set()
    for link in links:
        url = urljoin(base_url, link["href"].strip())
        label = (link["text"] or link["row"] or "").strip()
        haystack = f"{label} {link['row']} {url}"
        if not official_url(url) or url in seen:
            continue
        if not any(word in haystack for word in BROCHURE_WORDS):
            continue
        if not any(word in haystack for word in TOPIC_WORDS) or any(word in label for word in SKIP_WORDS):
            continue
        if _is_home_page(url):
            continue  # 只是招生首頁，不是簡章本身
        seen.add(url)
        found.append((label[:120] or url, url, haystack))
    return _latest_year_only(found)


def _is_home_page(url):
    parts = urlparse(url)
    return parts.path in ("", "/") and not parts.query


def _kind(text):
    """同一種簡章才比年度：二技、轉學（再分寒暑）、其他。"""
    if any(word in text for word in ("轉學", "插班", "暑轉", "寒轉")):
        return "轉學" + ("暑" if "暑" in text else "寒" if "寒" in text else "")
    return "二技" if any(word in text for word in ("二技", "二年制")) else "其他"


def _latest_year_only(found):
    """同一頁、同一種簡章有好幾年時，只留最新一年；看不出年度的照留。"""
    rows = []
    for title, url, haystack in found:
        text = f"{haystack} {unquote(url)}"
        years = [int(year) for year in YEAR_PATTERN.findall(text)]
        rows.append((title, url, _kind(text), max(years) if years else None))
    newest = {}
    for _title, _url, kind, year in rows:
        if year is not None:
            newest[kind] = max(newest.get(kind, 0), year)
    return [(title, url) for title, url, kind, year in rows if year is None or year >= newest[kind]]


# 讀寫的資料表：公開資料來源
# 功能 A-07｜共用程式
def crawl(fetch=None, schools=None):
    """逐校打開招生網站、登記新找到的簡章連結。回傳摘要 dict（測試時 fetch／schools 換成假的）。"""
    from flask import current_app
    from app.services import admission_agent_service as agent
    if fetch is None and current_app.config.get("TESTING"):
        # 自動測試不連外網：沒有給假的抓網頁函式時直接跳過
        return {"schools": 0, "opened": 0, "failed": [], "added": [], "already_known": 0}
    fetch = fetch or agent.fetch_url
    schools = schools if schools is not None else school_admission_urls()
    known = {source.url for source in PublicSource.query.all()}
    added, already, failed, opened = [], 0, [], 0
    for school, url in schools:
        try:
            content, _content_type = fetch(url)
        except Exception as error:  # 學校網站連不上、逾時：記下來，不讓整批中斷
            failed.append(f"{school or url}（{type(error).__name__}）")
            continue
        opened += 1
        for title, link in brochure_links(_decode(content), url):
            if link in known:
                already += 1
                continue
            name = f"{SOURCE_PREFIX}{school}｜{title}" if school else f"{SOURCE_PREFIX}{title}"
            agent.add_source(name, url=link)
            known.add(link)
            added.append(link)
    return {"schools": len(schools), "opened": opened, "failed": failed, "added": added, "already_known": already}
