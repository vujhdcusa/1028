"""簡章官方配分的來源對照（12-02 使用者決定：選二技時要看到簡章真正的配分、簡章那一頁的截圖與頁碼連結）。

對照檔 app/content/prospectus_scoring.json 由資料代理產生，格式：
    {"<program_code>|<admission_year>": {"school": ..., "department": ..., "pdf_url": ..., "page": 64,
      "printed_page": "第62頁", "image": "img/prospectus/<code>_<year>.webp",
      "confidence": "high", "weights_match": true, "note": "",
      "must_know": ["容易漏掉的規定"]}}        ← 12-21 選填，人工對照 image 那張截圖的原文才寫，畫面會直接顯示
配分數字本身一律從資料庫 admission_rule_items 讀；這個檔只提供「出處」（第幾頁、截圖、和簡章對不對得上）。
檔案不存在、格式壞掉或沒有那個校系，都回傳空 dict，畫面改顯示「截圖整理中」。
"""

import json
from pathlib import Path

SCORING_FILE = Path(__file__).resolve().parent.parent / "content" / "prospectus_scoring.json"

# 快取：路徑＋修改時間＋大小不變就不重讀（資料代理更新檔案後不用重開伺服器）
_cache = {"key": None, "data": {}}


def _load():
    path = Path(SCORING_FILE)
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if _cache["key"] != key:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            data = {}
        _cache["key"], _cache["data"] = key, data if isinstance(data, dict) else {}
    return _cache["data"]


def bundled(key):
    """程式附的、人工核對過的那一筆；沒有就是 None。"""
    entry = _load().get(key)
    return entry if isinstance(entry, dict) else None


def official_scoring(program):
    """回傳這個校系的出處資料（dict）；沒有對照資料時回傳 {}。"""
    if program is None:
        return {}
    key = f"{program.program_code}|{program.admission_year}"
    entry = bundled(key) or {}
    if not entry.get("image"):      # 程式沒附截圖的，用管理員「一鍵更新」做出來的
        from app.services import prospectus_pages
        made = prospectus_pages.scoring(key)
        entry = made if made.get("image") or not entry else entry
    if not entry:
        return {}
    result = dict(entry)
    page = result.get("page")
    result["page"] = page if isinstance(page, int) and page > 0 else None
    pdf_url = (result.get("pdf_url") or "").strip()
    result["pdf_url"] = pdf_url
    result["link"] = f"{pdf_url}#page={result['page']}" if pdf_url and result["page"] else pdf_url
    # 12-02：簡章放在雲端硬碟或附件網址會變的（中國科大、世新、北商），來源連學校公告頁，畫面另寫第幾頁
    link_url = (result.get("link_url") or "").strip()
    if link_url:
        result["link"] = link_url
    result["link_is_page"] = bool(link_url)
    # 12-02 使用者：不能貼舊的。不是 116 學年度的簡章，畫面要寫清楚查證結果（latest_note）
    result["outdated"] = result.get("year_status") not in (None, "latest")
    from app.services import admission_year
    if admission_year.active() == program.admission_year:      # 全站就用這一年：不提醒「請改看新的」
        result["outdated"], result["latest_note"] = False, ""
    result["quota"] = official_quota(program) or entry.get("quota")
    return result


# ── 招生名額（12-02 晚使用者決定：簡章寫的招生名額也要顯示，出處用同一張簡章截圖）──
# 對照檔 app/content/prospectus_quota.json 由 scripts/build_prospectus_quota.py 從簡章 PDF 抄出，格式：
#     {"201001|116": {"quota": 4, "page": 62}}
# 目前只有 116 學年度二技技優甄審的志願有名額；其他管道沒有資料就回傳 None，畫面不顯示。
QUOTA_FILE = Path(__file__).resolve().parent.parent / "content" / "prospectus_quota.json"
_quota_cache = {"key": None, "data": {}}


def _load_quota():
    path = Path(QUOTA_FILE)
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if _quota_cache["key"] != key:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            data = {}
        _quota_cache["key"], _quota_cache["data"] = key, data if isinstance(data, dict) else {}
    return _quota_cache["data"]


def official_quota(program):
    """回傳簡章寫的招生名額（正整數）；沒有資料或格式不對就回傳 None。"""
    if program is None:
        return None
    entry = _load_quota().get(f"{program.program_code}|{program.admission_year}")
    quota = entry.get("quota") if isinstance(entry, dict) else None
    return quota if isinstance(quota, int) and not isinstance(quota, bool) and quota > 0 else None


TECHNICAL_BONUS_KEY = "_technical_bonus"       # 後面接「|學年度」


def technical_bonus(program):
    """技優甄審「競賽、證照優待加分標準表」的出處（12-02 使用者補充）。
    只在招生管道是技優甄審、或評分項目和證照、競賽有關時回傳；對照檔沒有這個鍵就回傳 {}。
    優待加分只給連結說明，不改準備度的算法。"""
    from app.services import admission_year
    years = [int(key.split("|")[1]) for key in _load() if key.startswith(TECHNICAL_BONUS_KEY + "|")]
    entry = _load().get(f"{TECHNICAL_BONUS_KEY}|{admission_year.pick(years)}")
    if program is None or not isinstance(entry, dict):
        return {}
    # 12-02 最終走查（N2）：原本只要評分項目有證照、競賽就顯示，日間申請入學、進修部、插大也出現技優加分；
    # 優待加分只適用技優甄審，改成只看招生管道。
    from app.services.admission_schedule import program_channel
    labels = f"{program.admission_category or ''}{program.source_note or ''}"
    if program_channel(program) == "skill_review" or "技優" in labels:
        return dict(entry)
    return {}
