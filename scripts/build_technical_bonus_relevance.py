"""從 116 技優簡章附錄二抽出「招生類別與相關職類(類科)對照表」（12-02 使用者要求）。

用法：
    D:\\democase\\ai\\.venv\\Scripts\\python.exe scripts\\build_technical_bonus_relevance.py

讀 instance/prospectus_pdfs/116enter_general.pdf 印的第 27～37 頁（PDF 第 35～45 頁），用 PyMuPDF 的表格偵測
把每個招生類別的 5 欄拆開，逐格寫成 app/content/technical_bonus_relevance_116.json。
只做機械式的切行與接行，不判斷、不推測；接不起來或看不懂的行寫進 doubts，讓人核對。

一列的欄位：
- category_code、category_name（原文，例如「管理類（四）」）、category_key（去括號，例如「管理類四」，對系統的招生類別用）
- qualification：certificate（乙級(含)以上技術士證）、exam_general（專技普考）、exam_senior（專技高考）、
  intl_competition（國際技能競賽等欄職類）、intl_subject（國際科技展覽學科）、national_competition（全國技能競賽欄職類）、
  regional_competition（分區技能競賽採計職類）、exhibition（展覽、競賽名稱）
- item_code、item_name：原文的代碼與名稱（名稱照原文，跨行的直接接起來）
- relevance：原文用語。技術士證與普考是「高度相關／中度相關／低度相關」；列在【高度相關】前的甲級專屬職類是「限甲級」；
  高考與競賽欄原文沒有分相關度，寫「未分相關度」
- printed_page、pdf_page：這一格所在的頁（印的頁碼＋8＝PDF 頁序）
"""

import hashlib
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# 用法：python scripts/build_technical_bonus_relevance.py [學年度] [簡章.pdf]；沒寫就是 116
YEAR = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 116
PDF_PATH = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(rf"D:\democase\ai\instance\prospectus_pdfs\{YEAR}enter_general.pdf")
OUT_PATH = PROJECT_ROOT / "app" / "content" / f"technical_bonus_relevance_{YEAR}.json"
FIRST_PDF_PAGE, LAST_PDF_PAGE = 35, 45
PAGE_OFFSET = 8

LEVEL_MARK = re.compile(r"^【(高度|中度|低度)相關】$")
CERT_LINE = re.compile(r"^(\d{5})\s*(.+)$")
NUMBERED = re.compile(r"^(\d{2})\s*(\S.*)$")
SUBJECT = re.compile(r"^[^\d/()（）]{1,7}科$")
NAME_ENDINGS = ("賽", "會", "展", ")", "）")
EXHIBITION_STARTS = ("全國", "臺灣", "電腦鼠", "數位訊號", "智慧機器人", "RFID")


def category_key(name):
    """「管理類（四）」→「管理類四」；系統裡的招生類別是這種寫法。"""
    return re.sub(r"[（）()\s]", "", name)


def nfc(text):
    """PDF 裡有些字是 CJK 相容字（例如「數」U+F969、「冷」U+F92E），看起來一樣但比對會失敗；NFC 轉回一般字，括號全半形不動。"""
    return unicodedata.normalize("NFC", text or "")


def read_rows(doc):
    """[(pdf_page, 類別欄原文, [第1欄…第6欄])]，跳過表頭 5 列。"""
    rows = []
    for index in range(FIRST_PDF_PAGE - 1, LAST_PDF_PAGE):
        table = doc[index].find_tables().tables[0]
        for row in table.extract()[5:]:
            rows.append((index + 1, nfc(row[0]), [nfc(cell) for cell in row[1:]]))
    return rows


def parse_category(label):
    lines = [line.strip() for line in label.splitlines() if line.strip()]
    code = lines[0]
    rest = [line for line in lines[1:] if line not in ("(續)", "（續）")]
    return code, "".join(rest), any(line in ("(續)", "（續）") for line in lines)


class Collector:
    def __init__(self):
        self.rows = []
        self.doubts = []

    def add(self, category, qualification, code, name, relevance, pdf_page):
        self.rows.append({"category_code": category[0], "category_name": category[1],
                          "category_key": category_key(category[1]), "qualification": qualification,
                          "item_code": code, "item_name": name, "relevance": relevance,
                          "printed_page": pdf_page - PAGE_OFFSET, "pdf_page": pdf_page})

    def extend_last(self, category, qualification, text, pdf_page):
        for row in reversed(self.rows):
            if row["category_code"] == category[0] and row["qualification"] == qualification:
                row["item_name"] += text
                if row["pdf_page"] != pdf_page:
                    row.setdefault("continued_on_pdf_page", pdf_page)
                return
        self.doubts.append({"category": category[1], "pdf_page": pdf_page, "text": text,
                            "why": f"{qualification} 欄接不到上一項"})


def parse_numbered(collector, category, cell, pdf_page, qualification, state):
    """國際（第1欄）與全國（第4欄）：01、02… 編號列，跨行接起來；學科（…科）另列。"""
    for raw in cell.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = NUMBERED.match(line)
        if match:
            collector.add(category, qualification, match.group(1), match.group(2).strip(), "未分相關度", pdf_page)
            state["last"] = qualification
        elif qualification == "intl_competition" and SUBJECT.match(line):
            collector.add(category, "intl_subject", "", line, "未分相關度", pdf_page)
            state["last"] = "intl_subject"
        else:
            collector.extend_last(category, state.get("last", qualification), line, pdf_page)


def parse_column5(collector, category, cell, pdf_page, state):
    """第 5 欄：分區技能競賽採計職類（編號）＋展覽、競賽名稱（不編號，換行要接）。"""
    for raw in cell.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("全國技能競賽分區"):
            state["mode"], state["header"] = "regional", True
            continue
        if state.get("header"):
            if "：" in line:
                state["header"] = False
            continue
        if line.startswith("展覽、競賽名稱"):
            state["mode"], state["prev"] = "exhibition", ""
            continue
        if state.get("mode") == "regional":
            match = NUMBERED.match(line)
            if match:
                collector.add(category, "regional_competition", match.group(1), match.group(2).strip(), "未分相關度", pdf_page)
                continue
            if line.startswith(EXHIBITION_STARTS):
                state["mode"], state["prev"] = "exhibition", ""
            else:
                collector.extend_last(category, "regional_competition", line, pdf_page)
                continue
        if state.get("mode") == "exhibition":
            # 上一行要是一個名稱的結尾（…賽、…會、…展、括號）才算新的一項；「…/」「…單晶片」這種是還沒寫完
            starts_new = line.startswith(EXHIBITION_STARTS) and (not state.get("prev") or state["prev"].endswith(NAME_ENDINGS))
            if starts_new:
                collector.add(category, "exhibition", "", line, "未分相關度", pdf_page)
            else:
                collector.extend_last(category, "exhibition", line, pdf_page)
            state["prev"] = line
            continue
        collector.doubts.append({"category": category[1], "pdf_page": pdf_page, "text": line, "why": "第 5 欄不知道屬於哪一段"})


def parse_column6(collector, category, cell, pdf_page, state):
    """第 6 欄：乙級(含)以上技術士證、專技普考、專技高考；【X度相關】標記決定之後各列的相關程度。"""
    for raw in cell.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("乙級(含)以上技術士證"):
            state.update(section="certificate", relevance="限甲級")
            continue
        if line.startswith("(甲級技術士證無區分"):
            state["jia_note"] = line
            continue
        if line == "專門職業及技術人員":
            state["section"] = "exam_header"
            continue
        if line.startswith("普通考試及格證書"):
            state.update(section="exam_general", relevance=None)
            continue
        if line.startswith("高等考試及格證書"):
            state.update(section="exam_senior", relevance="未分相關度")
            continue
        level = LEVEL_MARK.match(line)
        if level:
            state["relevance"] = f"{level.group(1)}相關"
            continue
        section = state.get("section")
        if section == "certificate":
            match = CERT_LINE.match(line)
            if match:
                name = match.group(2).strip()
                relevance = state["relevance"]
                collector.add(category, "certificate", match.group(1), name, relevance, pdf_page)
                continue
        elif section in ("exam_general", "exam_senior"):
            match = NUMBERED.match(line)
            if match and state.get("relevance"):
                collector.add(category, section, match.group(1), match.group(2).strip(), state["relevance"], pdf_page)
                continue
        collector.doubts.append({"category": category[1], "pdf_page": pdf_page, "text": line, "why": f"第 6 欄（{section}）看不懂"})


def build():
    import pymupdf

    doc = pymupdf.open(PDF_PATH)
    collector = Collector()
    categories, states = [], {}
    for pdf_page, label, cells in read_rows(doc):
        if not label.strip() and categories:     # 115 的簡章跨頁時沒有再印類別名稱：接續上一頁的類別
            label = f"{categories[-1]['code']}\n{categories[-1]['name']}\n(續)"
        code, name, continued = parse_category(label)
        category = (code, name)
        if not continued:
            categories.append({"code": code, "name": name, "key": category_key(name), "pdf_pages": [pdf_page],
                               "printed_pages": [pdf_page - PAGE_OFFSET]})
            states[code] = {"c1": {}, "c4": {}, "c5": {}, "c6": {}}
        elif categories[-1]["code"] == code and pdf_page not in categories[-1]["pdf_pages"]:
            categories[-1]["pdf_pages"].append(pdf_page)
            categories[-1]["printed_pages"].append(pdf_page - PAGE_OFFSET)
        state = states[code]
        parse_numbered(collector, category, cells[0], pdf_page, "intl_competition", state["c1"])
        parse_numbered(collector, category, cells[3], pdf_page, "national_competition", state["c4"])
        parse_column5(collector, category, cells[4], pdf_page, state["c5"])
        parse_column6(collector, category, cells[5], pdf_page, state["c6"])
    for index, row in enumerate(collector.rows, 1):
        row["id"] = index
    # 附錄二的展覽、競賽名稱和第 12～14 頁(七)認可表寫法不同的，照附錄二原文保留，記成疑義讓人核對
    bonus = json.loads((PROJECT_ROOT / "app" / "content" / f"technical_bonus_{YEAR}.json").read_text(encoding="utf-8"))
    squash = lambda text: re.sub(r"[\s（）()]", "", text)
    known = {squash(item["name"]): item for item in bonus["recognized_competitions"]["items"]}
    seen = set()
    for row in collector.rows:
        if row["qualification"] == "exhibition" and squash(row["item_name"]) not in known and row["item_name"] not in seen:
            seen.add(row["item_name"])
            pages = sorted({r["pdf_page"] for r in collector.rows if r["item_name"] == row["item_name"]})
            collector.doubts.append({"category": "（多個類別）", "pdf_page": pages[0], "text": row["item_name"],
                                     "why": f"附錄二寫法和第 12～14 頁(七)認可表不同（出現在 PDF 第 {'、'.join(map(str, pages))} 頁），照附錄二原文保留"})
    return {
        "source": {
            "title": f"{YEAR} 學年度二技技優保送及甄審入學招生簡章",
            "table_title": "附錄二、二技技優保送及甄審招生類別與相關職類(類科)對照表",
            "school_year": YEAR,
            "pdf_url": f"https://www.jctv.ntut.edu.tw/downloads/{YEAR}/enter/{YEAR}enter_general.pdf",
            "pdf_sha256": hashlib.sha256(PDF_PATH.read_bytes()).hexdigest(),
            "printed_pages": [FIRST_PDF_PAGE - PAGE_OFFSET, LAST_PDF_PAGE - PAGE_OFFSET],
            "pdf_pages": [FIRST_PDF_PAGE, LAST_PDF_PAGE],
            "page_note": "印的頁碼＋8＝PDF 頁序。",
            "table_note": ("註：本表未列之技術士證之職類、專技高(普)考類科，其是否適用及適合其所報名之類別(類科)，"
                           f"悉由「{YEAR}學年度科技校院二年制技優入學聯合招生委員會」審議，考生不得異議。"),
            "extracted_on": date.today().isoformat(),
            "extracted_by": "scripts/build_technical_bonus_relevance.py（PyMuPDF 表格偵測＋逐行切分，不用 AI）",
        },
        "qualification_labels": {
            "certificate": "乙級(含)以上技術士證",
            "exam_general": "專門職業及技術人員普通考試及格證書",
            "exam_senior": "專門職業及技術人員高等考試及格證書",
            "intl_competition": "國際技能競賽／亞洲技能競賽(青年組)／國際展能節職業技能競賽 職類",
            "intl_subject": "國際科技展覽 學科",
            "national_competition": "全國技能競賽／全國身心障礙者技能競賽 職類",
            "regional_competition": "全國技能競賽分區(北、中、南)技能競賽 採計職類",
            "exhibition": "中央各級機關或直轄市政府主辦之全國性各項技藝技能競賽／展覽、競賽名稱",
        },
        "categories": categories,
        "rows": collector.rows,
        "doubts": collector.doubts,
    }


def main():
    data = build()
    OUT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    counts = {}
    for row in data["rows"]:
        counts[row["qualification"]] = counts.get(row["qualification"], 0) + 1
    print(f"類別 {len(data['categories'])} 個、對照列 {len(data['rows'])} 列：{counts}")
    print(f"疑義 {len(data['doubts'])} 筆")
    for doubt in data["doubts"]:
        print("  ", doubt)


if __name__ == "__main__":
    sys.exit(main())
