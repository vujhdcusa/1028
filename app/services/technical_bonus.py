"""二技技優甄審「優待加分」（12-02 使用者要求）。

資料：app/content/technical_bonus_116.json，逐字整理自 116 學年度二技技優保送及甄審入學招生簡章
印的第 11～12 頁（PDF 第 19～20 頁）的加分標準表與備註 1～9，每一格都和 PDF 原文比對過
（方法見 docs/05_交接與專案管理/走查_2026-12-02夜/修正紀錄_優待加分頁.md）。

這裡只做兩件事：
1. matches(user)：拿學生已確認的證照、競賽，標出加分表裡「可能」適用的列。不算確定的加分。
2. answer(message)：小助手問到證照、競賽加分時，系統直接照簡章原文回答，附出處頁碼與 /student/technical-bonus。
"""

import json
import re
from functools import lru_cache

from app.services import upkeep_files

PAGE_URL = "/student/technical-bonus"
GUIDE_URL = "/student/twotech-guide"
DISCREPANCY_ANCHOR = GUIDE_URL + "#discrepancies"


# 讀出技優加分的整理資料
# 功能 C-06、S-55、S-56、S-57、S-72、S-74｜共用程式
def load():
    """管理員上傳過新年度的檔就用那一份，沒有就用程式附的。"""
    return _parsed(upkeep_files.text("data", "technical-bonus"))


@lru_cache(maxsize=2)
def _parsed(content):
    return json.loads(content)


# 連到技優簡章 PDF 某一頁的網址
# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def pdf_link(pdf_page):
    return f"{load()['source']['pdf_url']}#page={pdf_page}"


def table_pages():
    """加分標準表印在簡章第幾頁（頁碼每年不同，從資料讀）。"""
    return "～".join(map(str, load()["source"]["table_printed_pages"]))


def relevance_pages():
    return "～".join(map(str, load()["relevance_table"]["printed_pages"]))


def notes_page():
    return load()["notes_printed_page"]


def review_note():
    return f"實際加幾 % 要看你報名的招生類別和證照職類相關程度（簡章第 {relevance_pages()} 頁對照表），以學校審查為準。"


# 技優簡章來源的說明文字
# 功能 C-06、S-72｜共用程式
def source_label():
    src = load()["source"]
    first, last = src["table_printed_pages"]
    return f"{src['school_year']} 學年度技優保送及甄審簡章 第 {first}～{last} 頁"


# 功能 S-72｜共用程式
def row_groups():
    """把同一組（原表合併儲存格）的列放在一起，給頁面畫表格用。"""
    groups = []
    for row in load()["rows"]:
        if groups and groups[-1]["group"] == row["group"] and groups[-1]["names"] == row["names"]:
            groups[-1]["rows"].append(row)
        else:
            groups.append({"group": row["group"], "names": row["names"], "organizers": row["organizers"],
                           "kind": row["kind"], "rows": [row]})
    return groups


# 功能 C-06、S-72、S-74｜共用程式
def discrepancies():
    """簡章前後不一致的地方（12-02 使用者要求：學生看得到、小助手也要知道）。之後發現新的，直接加進 JSON 的 discrepancies。"""
    return load().get("discrepancies", [])


# 功能 S-72｜共用程式
def discrepancy_by_row():
    """{加分表列 id: [不一致項目]}：優待加分頁在那一列旁邊直接顯示提醒。"""
    result = {}
    for item in discrepancies():
        for row_id in item.get("row_ids", []):
            result.setdefault(row_id, []).append(item)
    return result


# 功能 C-06｜共用程式
def committee_contact_text():
    c = load()["committee_contact"]
    return f"{c['name']}，{c['phone']}，{c['fax']}，網址 {c['website']}（簡章第 {c['printed_page']} 頁）"


# 功能 C-06｜共用程式
def discrepancy_lines(item):
    a, b = item["a"], item["b"]
    return [f"注意：{item['item']}在簡章裡有兩種寫法——",
            f"・第 {a['printed_page']} 頁加分標準表寫「{a['text']}」（{pdf_link(a['pdf_page'])}）",
            f"・第 {b['printed_page']} 頁認可競賽表寫「{b['text']}」（{pdf_link(b['pdf_page'])}）",
            f"{item['advice']}聯絡：{committee_contact_text()}。說明：{DISCREPANCY_ANCHOR}"]


# ---------- 對照我的資料 ----------

def _squash(text):
    return re.sub(r"[\s（）()　]", "", text or "")


# 競賽名稱關鍵字 → 加分表的列組（只用來標「可能適用」，不判定名次）
COMPETITION_RULES = (
    (("國際技能競賽",), "intl", "國際技能競賽"),
    (("展能節",), "intl", "國際展能節職業技能競賽"),
    (("國際科技展覽", "國際科展"), "intl", "國際科技展覽"),
    (("亞洲技能競賽",), "asia", "亞洲技能競賽(青年組)"),
    (("身心障礙者技能競賽",), "national-youth", "全國身心障礙者技能競賽"),
    (("全國中小學科學展覽", "臺灣國際科學展覽", "台灣國際科學展覽", "科展"), "science", "全國中小學科學展覽會／臺灣國際科學展覽會"),
)


def _competition_match(title):
    text = _squash(title)
    if "全國技能競賽" in text:
        if "分區" in text:
            return None, "全國技能競賽分區賽列在認可表（簡章第 13 頁第 10、11 項），不在這張加分表；看原檔第 13 頁。"
        if "青少年" in text:
            return "national-junior", "全國技能競賽(青少年組)"
        return "national-youth", "全國技能競賽(青年組)（沒寫組別，請確認是青年組還是青少年組）" if "青年" not in text else "全國技能競賽(青年組)"
    for words, group, label in COMPETITION_RULES:
        if any(word in text for word in words):
            return group, label
    for item in load()["recognized_competitions"]["items"]:
        for name in item["name"].split("/"):
            core = _squash(name)
            if len(core) >= 6 and core in text:
                return "gov", f"認可表第 {item['no']} 項「{name}」（適用類別：{item['categories']}）"
    if "全國" in text and any(word in text for word in ("競賽", "技藝", "技能")):
        return "gov", ("中央各級機關或直轄市政府主辦之全國性各項技藝技能競賽"
                       "（要是委員會認可的競賽才算，請看簡章第 12～14 頁認可表）")
    return None, None


def _credential_match(record):
    text = _squash(f"{record.credential_name}{record.level or ''}")
    if "甲級" in text:
        return "cert-a", "甲級技術士證"
    if "乙級" in text:
        return "cert-b", "乙級技術士證(依相關程度)"
    if "高等考試" in text or "專技高考" in text:
        return "exam-senior", "專門職業及技術人員高等考試"
    if "普通考試" in text or "專技普考" in text:
        return "exam-general", "專門職業及技術人員普通考試"
    if "單一級" in text:
        return None, "單一級技術士證只有一般手工電銲、氣銲、氬氣鎢極電銲、半自動電銲 4 個職類算數（簡章第 9 頁備註 3）。"
    if "丙級" in text:
        return None, "加分表只列甲級、乙級技術士證，沒有丙級。"
    return None, None


# 讀寫的資料表：證照成果、學習歷程成果
# 功能 S-72｜共用程式
def matches(user):
    """回傳 [{"kind", "title", "rows": [列], "label", "note"}]：學生已確認的證照、競賽，以及可能適用的加分表列。"""
    from app.models import CredentialRecord, Portfolio

    by_group, by_id = {}, {}
    for row in load()["rows"]:
        by_group.setdefault(row["group"], []).append(row)
        by_id[row["id"]] = row
    result = []
    credentials = (CredentialRecord.query.filter_by(student_id=user.id, confirmation_status="confirmed")
                   .order_by(CredentialRecord.issue_date.is_(None), CredentialRecord.issue_date, CredentialRecord.id).all())
    for record in credentials:
        row_id, label = _credential_match(record)
        result.append({"kind": "證照", "title": record.credential_name,
                       "rows": [by_id[row_id]] if row_id else [], "label": label if row_id else None,
                       "note": None if row_id else (label or "加分表裡沒有對應的列。")})
    competitions = (Portfolio.active().filter_by(student_id=user.id, category="competition", status="confirmed")
                    .order_by(Portfolio.school_year, Portfolio.semester, Portfolio.id).all())
    for item in competitions:
        group, label = _competition_match(f"{item.title} {item.achievement or ''}")
        result.append({"kind": "競賽", "title": item.title, "rows": by_group.get(group, []) if group else [],
                       "label": label if group else None,
                       "note": None if group else (label or "加分表裡沒有對應的列（校內或非政府主辦的競賽通常不在表內）。")})
    return result


# ---------- 小助手直接回答 ----------

BONUS_WORDS = ("加分", "加幾", "加多少", "優待", "加成", "加百分")
SUBJECT_WORDS = ("證照", "技術士", "甲級", "乙級", "丙級", "競賽", "技能", "科展", "科學展覽", "國手", "普考", "高考",
                 "技優", "證書", "檢定", "展覽", "展能節")


# 功能 C-06｜共用程式
def is_bonus_question(message):
    text = (message or "").replace(" ", "").replace("　", "")
    return any(word in text for word in BONUS_WORDS) and any(word in text for word in SUBJECT_WORDS)


def _row_line(row):
    return f"・{'、'.join(row['names'])}｜{row['rank']}：{row['bonus_text'].replace(chr(10), '；')}"


# 功能 C-06｜共用程式
def answer(message):
    """問到證照、競賽加分：回傳 (回答, 來源, 步驟, 連結)；不是這類問題回傳 None。"""
    if not is_bonus_question(message):
        return None
    data = load()
    text = (message or "").replace(" ", "")
    by_id = {row["id"]: row for row in data["rows"]}
    picked = []
    if "甲級" in text:
        picked.append(by_id["cert-a"])
    if "乙級" in text:
        picked.append(by_id["cert-b"])
    if "普考" in text or "普通考試" in text:
        picked.append(by_id["exam-general"])
    if "高考" in text or "高等考試" in text:
        picked.append(by_id["exam-senior"])
    if "青少年" in text:
        picked += [row for row in data["rows"] if row["group"] == "national-junior"]
    elif "全國技能競賽" in text or "技能競賽" in text:
        picked += [row for row in data["rows"] if row["group"] == "national-youth"]
    if "科展" in text or "科學展覽" in text:
        picked += [row for row in data["rows"] if row["group"] == "science"]
    if "國際" in text or "國手" in text or "展能節" in text:
        picked += [row for row in data["rows"] if row["group"] in ("intl", "intl-team")]
    if "亞洲" in text:
        picked += [row for row in data["rows"] if row["group"] == "asia"]
    lines = []
    if "丙級" in text:
        lines.append(f"加分表只列甲級、乙級技術士證，沒有丙級（簡章第 {notes_page()} 頁）。")
    if not picked and not lines:  # 只問「證照可以加分嗎」：列證照與全國技能競賽幾列
        picked = [by_id["cert-a"], by_id["cert-b"]] + [row for row in data["rows"] if row["group"] == "national-youth"]
    head = f"依 {source_label()} 「二技技優甄審入學採計之競賽類別優勝名次及證照等級優待加分標準表」："
    pdf_pages = sorted({row["pdf_page"] for row in picked}) or [data["notes_pdf_page"]]
    body = "\n".join(lines + [f"{_row_line(row)}（第 {row['printed_page']} 頁）" for row in picked])
    picked_ids = {row["id"] for row in picked}
    conflicts = [item for item in discrepancies()
                 if any(word in text for word in item.get("keywords", [])) or picked_ids & set(item.get("row_ids", []))]
    for item in conflicts:
        body += "\n" + "\n".join(discrepancy_lines(item))
    answer_text = (f"{head}\n{body}\n"
                   "優待加分是加在技優「甄審」的甄審實得總分，不是本系統的準備度；"
                   f"同時有 2 種以上，只能選一項加分（第 {notes_page()} 頁備註 2）。\n{review_note()}\n"
                   f"出處：{source_label()}（PDF 檔第 {'、'.join(map(str, pdf_pages))} 頁）；完整表格與備註：{PAGE_URL}")
    sources = [{"title": source_label(), "url": pdf_link(pdf_pages[0])},
               {"title": "證照競賽加分（完整表格）", "url": PAGE_URL}]
    links = [{"label": "看證照競賽加分表", "url": PAGE_URL}]
    for item in conflicts:
        for side in ("a", "b"):
            source = {"title": f"{load()['source']['school_year']} 學年度技優保送及甄審簡章 第 {item[side]['printed_page']} 頁",
                      "url": pdf_link(item[side]["pdf_page"])}
            if source["url"] not in [s["url"] for s in sources]:
                sources.append(source)
        links = [{"label": "看簡章前後不一致的說明", "url": DISCREPANCY_ANCHOR}] + links
    return answer_text, sources, ["查優待加分表"], links[:2]
