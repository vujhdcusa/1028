"""科上文件知識庫：搜尋 app/content/knowledge/*.md，給資管科小助手引用。

做法很簡單（不需要額外套件）：
1. 每份 Markdown 依「## 小標題」切成段落。
2. 把問題切成「兩個字一組」（例如「畢業門檻」→ 畢業、業門、門檻），看每段出現幾組。
3. 分數最高的幾段交給 AI，AI 只能依這些段落回答，並標出來源。

規定改了：管理員到「規則與年度資料」頁改，或重新執行 scripts/build_knowledge.py。
"""

import re
from functools import lru_cache
from pathlib import Path

from app.services import upkeep_files

KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "content" / "knowledge"

# 學生常用的說法 → 文件裡的寫法（可以自己加）
SYNONYMS = {"重修": "重補修", "補修": "重補修", "畢業條件": "畢業門檻", "幾張證照": "專業證照", "四技": "二技",
            "統測": "二技", "備審": "備審資料", "報告書": "專題成果報告書", "轉系": "轉科"}


def _bigrams(text):
    text = re.sub(r"[\s\W_]+", "", text.lower())
    return {text[i:i + 2] for i in range(len(text) - 1)} | ({text} if len(text) == 1 else set())


SCHOOL_DOCS_PREFIX = "school/Documents/"


# 功能 C-06｜共用程式
def source_url(meta):
    """學生點得到的原檔連結：有學校網址用學校網址；科辦給的 PDF（school/Documents/）沒有公開網址，
    就連到系統裡的原檔（/school-docs/檔名，要登入才看得到）。2026-11-17 使用者要求有依據的內容都要附原檔連結。"""
    url = (meta.get("url") or "").strip()
    source = (meta.get("source") or "").strip()
    if not url and source.startswith(SCHOOL_DOCS_PREFIX):
        from urllib.parse import quote
        url = "/school-docs/" + quote(source[len(SCHOOL_DOCS_PREFIX):])
    return url


# 功能 C-25｜共用程式
def school_doc_files(folder=KNOWLEDGE_DIR):
    """知識庫引用到的科辦原檔檔名（只有這些可以從 /school-docs/ 打開）。"""
    names = set()
    for path in Path(folder).glob("*.md"):
        raw = _raw(path, folder)
        if raw.startswith("---"):
            source = dict(re.findall(r"^(source): ?(.*)$", raw.split("---", 2)[1], re.M)).get("source", "").strip()
            if source.startswith(SCHOOL_DOCS_PREFIX):
                names.add(source[len(SCHOOL_DOCS_PREFIX):])
    return names


def _raw(path, folder=KNOWLEDGE_DIR):
    """一份文件的內容；管理員在「規則與年度資料」頁改過就用那一版。"""
    return upkeep_files.text("doc", path.stem) if folder == KNOWLEDGE_DIR else path.read_text(encoding="utf-8")


def _chunks(folder=KNOWLEDGE_DIR):
    paths = sorted(Path(folder).glob("*.md"))
    if folder == KNOWLEDGE_DIR:             # 加分表每年一份：只讀現在用的那一學年度
        from app.services import technical_bonus
        year = technical_bonus.load()["source"]["school_year"]
        bonus = [path for path in paths if path.stem.startswith("technical-bonus-")]
        if any(path.stem.endswith(f"-{year}") for path in bonus):
            paths = [path for path in paths if path not in bonus or path.stem.endswith(f"-{year}")]
    return _split(tuple((path.stem, _raw(path, folder)) for path in paths))


@lru_cache(maxsize=2)      # 內容一樣就不重切；改了文件，內容不同就會重切
def _split(documents):
    chunks = []
    for stem, raw in documents:
        meta = dict(re.findall(r"^(title|url|source): ?(.*)$", raw.split("---", 2)[1], re.M)) if raw.startswith("---") else {}
        body = raw.split("---", 2)[2] if raw.startswith("---") else raw
        title = meta.get("title") or stem
        for section in re.split(r"\n(?=## )", body):
            heading = section.strip().splitlines()[0].lstrip("#").strip() if section.strip() else ""
            text = section.strip()
            if len(text) < 20:
                continue
            chunks.append({"doc": stem, "title": title, "heading": heading, "text": text[:2500],
                           "url": source_url(meta), "grams": _bigrams(text),
                           "title_grams": _bigrams(title + heading)})
    return chunks


QUESTION_GRAMS = {"怎麼", "要怎", "麼辦", "麼做", "如何", "什麼", "麼是", "是什", "哪些", "請問", "可以", "需要", "我要",
                  "要做", "做什", "麼樣", "怎樣", "嗎嗎", "一下", "我想", "想要", "應該", "要如"}


# 功能 C-06｜共用程式
def search(query, limit=4):
    """回傳最相關的段落：[{title, heading, text, url}]。找不到就回傳空串列。"""
    for word, replacement in SYNONYMS.items():
        if word in query:
            query += replacement
    query_grams = _bigrams(query)
    # 11-27 走查：問句用字（怎麼、要怎、如何…）不算關鍵字，不然「轉科要怎麼辦？」會被實習文件的「怎麼填」標題搶走
    topic_grams = query_grams - QUESTION_GRAMS
    query_grams = topic_grams or query_grams
    if not query_grams:
        return []
    scored = []
    for chunk in _chunks():
        # 標題、小標題命中的分數加倍：問「轉科」時，轉科公告應該排在最前面
        score = len(query_grams & chunk["grams"]) + 2 * len(query_grams & chunk["title_grams"])
        if score:
            scored.append((score, chunk))
    scored.sort(key=lambda pair: -pair[0])
    best = scored[0][0] if scored else 0
    return [{k: chunk[k] for k in ("title", "heading", "text", "url")}
            for score, chunk in scored[:limit] if score >= max(2, best // 2)]


# 功能 C-06｜共用程式
def documents():
    """知識庫有哪些文件（給小助手的開場說明用）。"""
    seen = {}
    for chunk in _chunks():
        seen.setdefault(chunk["doc"], chunk["title"])
    return list(seen.values())
