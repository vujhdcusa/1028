"""二技統一入學測驗（統測）重點（12-02 使用者要求）。

資料：app/content/tcte_2y_116.json，逐字整理自技專校院入學測驗中心「116 學年度科技校院二年制統一入學測驗簡章」，
每一段都和 PDF 原文比對過（方法見 docs/05_交接與專案管理/走查_2026-12-02夜/修正紀錄_優待加分頁.md）。
最重要的一句：是否採用統測成績、報名門檻、採計科目由各二技招生學校自行決定（第 III 頁「二技招生重要提醒」）。
"""

import json
from functools import lru_cache

from app.services import upkeep_files

PAGE_URL = "/student/tcte-2y"
SCHOOL_NOTE = "是否採用統測成績、報名門檻、採計科目由各二技招生學校自行決定，要先查目標校系的簡章再決定要不要報考。"


# 讀出二技統一入學簡章的整理資料
# 功能 C-06、S-73、S-74｜共用程式
def load():
    """管理員上傳過新年度的檔就用那一份，沒有就用程式附的。"""
    return _parsed(upkeep_files.text("data", "tcte-2y"))


@lru_cache(maxsize=2)
def _parsed(content):
    return json.loads(content)


# 連到簡章 PDF 某一頁的網址
# 功能 C-06｜共用程式
def pdf_link(pdf_page):
    return f"{load()['source']['pdf_url']}#page={pdf_page}"


# 簡章來源的說明文字
# 功能 C-06、S-73｜共用程式
def source_label():
    return f"{load()['source']['school_year']} 學年度二技統一入學測驗簡章"


# 功能 C-06｜共用程式
def page_label(printed):
    return f"第 {printed} 頁"


# 取出簡章裡某段原文
# 功能 C-06、S-73｜共用程式
def quote(key):
    return next(q for q in load()["quotes"] if q["key"] == key)


# 取出簡章裡某個重要日期
# 功能 C-06｜共用程式
def date(key):
    return next(d for d in load()["dates"] if d.get("key") == key)


TCTE_WORDS = ("統測", "統一入學測驗", "統一入學", "二技考試")
SCHOOL_WORDS = ("大學", "科大", "學院", "系", "校系")


# 功能 C-06｜共用程式
def is_tcte_question(message):
    text = (message or "").replace(" ", "")
    return any(word in text for word in TCTE_WORDS)


# 功能 C-06｜共用程式
def mentions_school(message):
    """問某一間學校、某一個系要不要統測：先讓校系資料回答（校系配分裡才有那一間的規定）。"""
    return any(word in (message or "") for word in SCHOOL_WORDS)


# 功能 C-06｜共用程式
def today_line(today=None):
    """依今天的日期先直接回答「現在還能不能報名」（12-24 回報 F-291）。"""
    from datetime import date as day
    from app.services import upkeep_values
    today, two = today or day.today(), upkeep_values.exam_dates("two")
    start, end, exam = two["start"], two["end"], two["exam"]
    show = lambda d: f"{d.month} 月 {d.day} 日"  # noqa: E731
    if today > exam:
        return f"{two['year']} 學年度二技統測已經考完了，下一次的日期要等新簡章公布。"
    if today > end:
        return f"現在不能報名了：{two['year']} 學年度二技統測在 {show(end)}截止報名，已報名的人 {show(exam)}考試。"
    if today < start:
        return f"還沒開始報名：{two['year']} 學年度二技統測 {show(start)}開始、{show(end)}截止。"
    return f"現在可以報名：{two['year']} 學年度二技統測 {show(end)}截止。"


def answer(message):
    """問到統測：回傳 (回答, 來源, 步驟, 連結)；不是這類問題回傳 None。"""
    if not is_tcte_question(message):
        return None
    data = load()
    apply_, result, exam, score, recheck = (date(k) for k in ("apply", "apply_result", "exam", "score", "recheck"))
    cats = "；".join(f"「{c['code']} {c['name']}」{len(c['subjects'])} 科（{'、'.join(c['subjects'])}）" for c in data["categories"])
    tech = data["technical_not_used"]
    lines = [
        *([today_line()] if today_line() else []),
        f"依 {source_label()}：",
        f"・報名：{apply_['date_text']}，{quote('online_only')['text']}（{page_label(quote('online_only')['printed_page'])}）",
        f"・報名結果查詢：{result['date_text']}（第 I 頁重要日期）",
        f"・考試：{exam['date_text']}（第 I 頁重要日期、第 1 頁）",
        f"・成績查詢：{score['date_text']}；複查：{recheck['date_text']}（第 I 頁、第 10～11 頁）",
        f"・考試類別：{cats}，限擇一類別報考；每科 100 分、單一選擇題、答錯不倒扣、不得使用計算器（第 1 頁）。",
        f"最重要：{SCHOOL_NOTE}（第 III 頁「二技招生重要提醒」）",
        f"技優保送及甄審不採計統測：「{tech['text']}」（{tech['source_title']}第 {tech['printed_page']} 頁{tech['section']}）",
        f"日期以技專校院入學測驗中心公告為準。整理好的重點：{PAGE_URL}",
    ]
    sources = [{"title": f"{source_label()}（第 I、III 頁）", "url": pdf_link(3)},
               {"title": "二技統測重點", "url": PAGE_URL}]
    return "\n".join(lines), sources, ["查統測簡章"], [{"label": "看二技統測重點", "url": PAGE_URL}]

