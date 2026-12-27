"""各校系的招生連結：學校招生網站、二技技優的聯合招生入口，以及 Agent 擷取時記下的簡章網址。

學校招生網址放在 app/content/admission_school_links.csv（只收各校官方網域，附確認日期）。
找不到學校時不自己猜網址，只列出確定的連結。
"""

import csv
from functools import lru_cache
from pathlib import Path

SCHOOL_LINKS_FILE = Path(__file__).resolve().parents[1] / "content" / "admission_school_links.csv"

# 各校「二技」「轉學考」招生專頁（2026-12-17 使用者：點進去不要只到首頁，還要自己找）。
# 從各校招生首頁的選單找出來、逐一打開確認過；學校改版後在這個檔換網址。
CHANNEL_LINKS_FILE = SCHOOL_LINKS_FILE.with_name("admission_channel_links.csv")

# 技專校院招生委員會聯合會：二技技優保送、技優甄審共用的入口
JOINT_SKILL_ENTRY = "https://www.jctv.ntut.edu.tw/enter/"


# 讀寫的資料表：學校
# 功能 C-06、S-36、S-45、S-48、S-49、S-50、S-53｜共用程式
def load_school_links(path=None):
    """回傳 {學校名稱: 招生網址}。2026-11-13 起以資料庫的學校名錄為準（管理員可改），名錄還沒資料時才讀 CSV。"""
    from flask import has_app_context
    if path is None and has_app_context():  # 沒有 app（例如單純讀檔的測試）就直接讀 CSV
        try:
            from app.models import School
            stored = {school.name: school.admission_url for school in School.query.all() if school.admission_url}
        except Exception:  # 舊資料庫還沒有 schools 表；查詢失敗要 rollback，後面的查詢才能繼續
            from app.extensions import db
            db.session.rollback()
            stored = {}
        if stored:
            return stored
    path = path or SCHOOL_LINKS_FILE
    if not Path(path).is_file():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return {row["學校"].strip(): row["招生網址"].strip() for row in csv.DictReader(handle)}


@lru_cache(maxsize=1)
def _channel_pages():
    with open(CHANNEL_LINKS_FILE, encoding="utf-8-sig", newline="") as handle:
        pages = {}
        for row in csv.DictReader(handle):
            if not row["網址"].startswith(("https://", "http://")):  # 有一列記的是「首頁打不開」，不是網址，不能做成連結
                continue
            pages.setdefault(row["學校"].strip(), []).append(
                {"kind": row["管道"], "label": row["頁面名稱"], "url": row["網址"]})
        return pages


def channel_pages(school_name, kinds=("技優", "進修部", "二技", "轉學")):
    """這所學校的招生專頁 [{kind, label, url}]，照 kinds 的順序；沒有收錄就是空的。"""
    from app.services.school_directory import canonical_name
    pages = _channel_pages().get(canonical_name(school_name), [])
    return sorted((page for page in pages if page["kind"] in kinds), key=lambda page: kinds.index(page["kind"]))


def _kinds(program):
    """這個志願該連哪一種專頁；管道不同的不連，免得點到別的招生。"""
    code = program.program_code or ""
    if code.isdigit():
        return ("技優", "二技")
    if code.startswith("TRF") or "轉學" in (program.admission_category or ""):
        return ("轉學",)
    return ("進修部", "二技") if "進修" in (program.admission_category or "") or code.startswith("NIGHT") else ("二技",)


# 讀寫的資料表：學校
# 功能 C-06、S-36、S-45、S-48、S-49、S-50、S-53｜共用程式
def admission_links(program, school_links=None):
    """回傳 [{label, url}]：簡章原始來源（有的話）→ 學校招生網站 → 二技技優聯合招生入口。"""
    school_links = load_school_links() if school_links is None else school_links
    links = []
    if program.source_url:
        # 知道這個系在簡章第幾頁就直接開到那一頁
        from app.services.prospectus_scoring import official_scoring
        source = official_scoring(program)
        page = source.get("page") if source.get("pdf_url") == program.source_url and not source.get("link_is_page") else None
        links.append({"label": f"簡章第 {page} 頁（PDF）" if page else "簡章原始來源",
                      "url": f"{program.source_url}#page={page}" if page and "#" not in program.source_url else program.source_url})
    page = next(iter(channel_pages(program.school_name, _kinds(program))), None)
    if page:
        links.append({"label": f"{program.school_name}：{page['label']}", "url": page["url"]})
    # 簡章有時寫法人全名（例如「嘉藥學校財團法人嘉南藥理大學」），名錄寫一般校名；兩邊都去掉法人前綴再比對（2026-12-02）
    from app.services.school_directory import canonical_name
    by_plain_name = {canonical_name(name): url for name, url in school_links.items()}
    site = by_plain_name.get(canonical_name(program.school_name))
    if site:
        links.append({"label": f"{program.school_name}招生網站首頁", "url": site})
    if program.program_code.isdigit():  # 6 位數志願代碼＝二技技優甄審
        links.append({"label": "二技技優甄審報名入口（技專校院招生委員會聯合會）", "url": JOINT_SKILL_ENTRY})
    return links
