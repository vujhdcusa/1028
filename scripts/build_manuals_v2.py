"""產生五本「系統使用手冊」v2.0（2026-12-01）：學生、導師、科主任、科助、系統管理員。

和 v1.0（scripts/build_manuals.py）的差別：
1. 新增「伍、各選單操作說明」：左側選單每一項一張畫面（滑鼠操作動畫的最後一格）、這頁的重點，
   以及系統內「操作說明（動畫）」的位置。Word／PDF 不能播動畫，動畫要在系統裡看。
2. 「肆、工作程序」保留 v1.0 的文字步驟；舊截圖是 11-26 的畫面，已和現在不同，改看伍的新畫面。
3. 導師、科主任、科助多一節「Excel 欄位說明」（和系統的 Excel 欄位說明頁同一份文字）。
4. 新增系統管理員版。

用法：python scripts/build_manuals_v2.py
畫面來源：docs/05_交接與專案管理/操作手冊/選單關鍵畫面/（由 scripts/record_menu_guide.py 錄製）
目錄與圖目次是 Word 欄位，產生後用 Word 開啟並「更新功能變數」才有頁碼。
"""
import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import build_manuals as v1  # noqa: E402
from app.services import excel_guide  # noqa: E402

OUT = ROOT / "docs" / "05_交接與專案管理" / "操作手冊"
FRAMES = OUT / "選單關鍵畫面"
MANIFEST = ROOT / "app" / "static" / "guide" / "manifest.json"
VERSION = "2.0"
DATE_ROC = "115 年 12 月 1 日"
DATE_SHORT = "115/12/01"
DATE_FILE = "2026-12-01"
CN = "壹貳參肆伍陸"
SUB = v1.SUB

ADMIN = {
    "title": "系統管理員版",
    "who": "系統管理員",
    "purpose": "本手冊說明系統管理員如何管理帳號與角色、課程與升學資料、AI 與 Agent 設定、系統設定，以及在系統維護時暫停送出、查詢功能對應的程式。",
    "goal": "讓接手的管理員能維持系統正常運作：帳號與班級正確、修業科目表與校系資料是最新版、AI 設定安全，有問題時能快速找到原因與對應程式。",
    "scope": "本手冊涵蓋管理員端「系統總覽、AI 與 Agent、帳號與角色、課程與升學、資料與紀錄、系統設定」各選單。學生的歷程資料不提供刪除，所有操作都會留下操作紀錄。",
    "duties": [
        ("系統管理員", "建立與維護帳號、指定導師班級；更新修業科目表與升學校系；設定 AI、OCR、檔案存放與功能開關；檢查資安與操作紀錄；系統維護時切換維護中。"),
        ("科主任", "設定科助與導師的權限、核准表單上架。"),
        ("導師、科助、學生", "依各自權限使用系統；遇到問題回報管理員。"),
    ],
    "flow": "管理員從管理員登入頁登入 → 系統總覽查看待處理事項 → 依需要到帳號、課程、AI 或系統設定處理 → 操作紀錄、登入紀錄核對 → 需要停機時到系統維護切換維護中，處理完再切回。",
    "trouble": [
        "管理員登入要通過第二步驗證；忘記密碼請由另一位管理員協助，或在伺服器上依維修手冊重設。",
        "閒置 15 分鐘會自動登出，請重新登入。",
        "老師說「這頁要改」：到「系統設定 > 系統維護」貼上那一頁的網址，按「找程式」，就會列出對應的程式檔與行號。",
        "要暫停所有人的送出動作：到「系統維護」切換成維護中，所有人會看到紅色提示，處理完再按一次恢復。",
        "AI 沒有回應：到「AI 設定」按「檢查連線（不花額度）」，必要時把順序換成另一家。",
    ],
    "functions": [
        ("系統總覽", "今天要處理的事，以及帳號、AI、資安的狀態。"),
        ("AI 與 Agent", "AI 總覽、AI 設定（廠商與順序）、AI 模型設定、小助手、升學管道與簡章 Agent、資管科最新活動 Agent、AI 執行紀錄與額度。"),
        ("帳號與角色", "帳號管理、導師班級、Google 登入設定、批次新增學生。"),
        ("課程與升學", "修業科目表、課程規則、二技升學校系、升學學校與地圖。"),
        ("資料與紀錄", "年級總覽、表單下載、操作紀錄、登入紀錄、行事曆。"),
        ("系統設定", "一般設定、OCR 辨識設定、檔案存放設定、資安檢查、功能開關、系統維護（維護中開關、貼網址找程式、功能總覽）。"),
    ],
    "steps": [
        ("登入系統", [(None, None, "開啟系統網址的「/admin/login」管理員登入頁，輸入帳號密碼後，再輸入第二步驗證碼。")]),
        ("新學年開學前", [(None, None, "到「批次新增學生」上傳名單（系統先預覽、標出有問題的列，確認後才建立）；"
                                         "到「帳號管理」新增老師與科辦帳號；到「導師班級」指定導師負責的班級，班級名稱要和學生資料一字不差。")]),
        ("更新修業科目表與校系", [(None, None, "到「修業科目表」按「檢查網站更新」，系統抓到新版後是「待確認」，按確認後畢業門檻才改用新版；"
                                              "二技校系由「升學管道與簡章 Agent」擷取後，經人工確認才發布。")]),
        ("系統維護", [(None, None, "到「系統設定 > 系統維護」：上方按鈕切換「維護中」；中間貼網址找程式；下方是全部功能總覽與編號。")]),
    ],
}

EXCEL_FOR = {"teacher": [excel_guide.TEACHER], "chief": [excel_guide.MEETING], "staff": [excel_guide.MEETING],
             "admin": [], "student": []}


def rows_for(role):
    rows = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return [row for row in rows if row["role"] == role and not row.get("error")]


def numbered(doc, items):
    for i, text in enumerate(items, 1):
        v1.para(doc, f"{i}. {text}", indent=0.85, after=2)


def excel_section(doc, guides):
    for guide in guides:
        v1.para(doc, guide["title"], bold=True, after=2)
        v1.para(doc, f"從哪裡下載：{guide['where']}", indent=0.85, after=2)
        v1.para(doc, f"包含誰：{guide['who']}", indent=0.85, after=6)
        for sheet in guide["sheets"]:
            if not sheet["columns"]:
                continue
            v1.para(doc, f"工作表「{sheet['name']}」：{sheet['note']}", indent=0.85, after=2)
            v1.table(doc, ["欄位", "意思與算法"], [list(col) for col in sheet["columns"]], [4.0, 12.6])
            v1.para(doc, after=4)
        if guide["key"] == "meeting":
            v1.para(doc, "計算規則：", indent=0.85, after=2)
            for line in excel_guide.rules():
                v1.para(doc, "◆" + line, after=2)
    v1.para(doc, "系統裡也有同樣的說明：在「匯出 Excel」旁點「Excel 裡有什麼？」，還可以先用自己的資料預覽前 5 列。", indent=0.85)


def build(role, m):
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.2)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), v1.KAI)
    normal.font.size = Pt(12)

    for _ in range(5):
        v1.para(doc)
    v1.para(doc, f"「{v1.SYSTEM}」", 22, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.para(doc, "系統使用手冊", 28, True, WD_ALIGN_PARAGRAPH.CENTER, after=24)
    v1.para(doc, m["title"], 20, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.para(doc, f"版本：{VERSION}", 16, False, WD_ALIGN_PARAGRAPH.CENTER, after=120)
    v1.para(doc, v1.UNIT, 16, False, WD_ALIGN_PARAGRAPH.CENTER)
    v1.para(doc, DATE_ROC, 16, False, WD_ALIGN_PARAGRAPH.CENTER)

    body = doc.add_section(WD_SECTION.NEW_PAGE)
    body.header.is_linked_to_previous = False
    body.footer.is_linked_to_previous = False
    sec.different_first_page_header_footer = True
    v1.header_footer(body, m["title"])

    history = [] if role == "admin" else [["1.0", v1.DATE_SHORT, "專題小組", "初版", "無"]]
    history.append([VERSION, DATE_SHORT, "專題小組", "12-01 全站走查與選單操作動畫",
                    "新增「伍、各選單操作說明」（每個選單一張新畫面與重點，對應系統內操作動畫）"
                    + ("" if role in ("student", "admin") else "；新增 Excel 欄位說明")
                    + ("；新增系統管理員版" if role == "admin" else "；工作程序舊截圖改看伍的新畫面")])
    v1.para(doc, "版本更新歷史", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.table(doc, ["版本", "日期", "撰寫人員", "修正依據", "修正說明"], history, [1.6, 2.4, 2.6, 3.4, 6.6])
    v1.para(doc)
    v1.para(doc, "文件審核歷史", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.table(doc, ["版本", "日期", "審核人", "核驗人"], [[VERSION, DATE_SHORT, "", ""]], [2.0, 3.0, 5.8, 5.8])
    v1.page_break(doc)

    v1.para(doc, "目　錄", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.field(v1.para(doc), 'TOC \\o "1-2" \\h \\z \\u')
    v1.page_break(doc)
    v1.para(doc, "圖　目　次", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    v1.field(v1.para(doc), 'TOC \\h \\z \\c "圖"')
    v1.page_break(doc)

    v1.heading(doc, "壹、簡介", 1)
    v1.heading(doc, "一、文件目的", 2)
    v1.para(doc, m["purpose"], indent=0.85)
    v1.heading(doc, "二、文件範圍", 2)
    v1.para(doc, m["scope"], indent=0.85)

    v1.heading(doc, "貳、系統概述", 1)
    v1.heading(doc, "一、系統目標", 2)
    v1.para(doc, m["goal"], indent=0.85)
    v1.heading(doc, "二、系統範圍", 2)
    v1.para(doc, "本系統依使用者分為學生、導師、科主任、科助與系統管理員五種角色，各角色登入後只看得到自己權限內的功能與資料。"
                 "所有確認、送審、修改等動作都會留下操作紀錄；AI 產生的結果只是輔助，必須經人工確認才生效。", indent=0.85)
    v1.heading(doc, "三、系統環境", 2)
    for line in v1.COMMON_ENV:
        v1.para(doc, line, indent=0.85)

    v1.heading(doc, "參、作業概述", 1)
    v1.heading(doc, "一、使用者職責", 2)
    for i, (who, duty) in enumerate(m["duties"]):
        v1.para(doc, f"（{SUB[i]}）{who}：{duty}")
    v1.heading(doc, "二、作業程序", 2)
    v1.para(doc, m["flow"], indent=0.85)
    v1.heading(doc, "三、電腦設備使用規則", 2)
    v1.para(doc, "請勿與他人共用帳號；使用公用電腦時，操作完畢請按右上角帳號選單的「登出」，並關閉瀏覽器。", indent=0.85)
    v1.heading(doc, "四、異常狀況處理", 2)
    for line in m["trouble"]:
        v1.para(doc, "◆" + line)

    v1.heading(doc, "肆、工作說明", 1)
    v1.heading(doc, "一、功能說明", 2)
    v1.para(doc, "目前提供的主要功能如下：", indent=0.85)
    for i, (name, desc) in enumerate(m["functions"]):
        v1.para(doc, f"（{SUB[i]}）{name}", bold=True, after=0)
        v1.para(doc, desc, indent=0.85)
    v1.heading(doc, "二、工作程序", 2)
    v1.para(doc, "以下是常做的工作依序要按哪裡；每一個選單的畫面請看「伍、各選單操作說明」。", indent=0.85)
    for i, (title, figs) in enumerate(m["steps"]):
        v1.para(doc, f"（{SUB[i]}）{title}", bold=True, after=2)
        for _, _, text in figs:
            v1.para(doc, text, indent=0.85, after=4)
    guides = EXCEL_FOR[role]
    if guides:
        v1.heading(doc, "三、Excel 欄位說明", 2)
        excel_section(doc, guides)

    rows = rows_for(role)
    v1.heading(doc, "伍、各選單操作說明", 1)
    v1.para(doc, f"左側選單共 {len(rows)} 項，以下每一項一張畫面：橘色框是這一頁要先看的地方，下面是這頁的重點。"
                 "系統裡每一項都有一段滑鼠操作動畫（滑鼠移到選單、點下去、依序指出重點），"
                 "請在系統右上角帳號選單點「操作說明（動畫）」觀看；在每一頁按「這頁怎麼用」，導覽第一步也會播放這一頁的動畫。"
                 "畫面中的人名與資料都是測試資料。", indent=0.85)
    group, gi, missing = None, 0, []
    for row in rows:
        if row["group"] != group:
            group = row["group"]
            v1.heading(doc, f"{SUB[gi]}、{group}", 2)
            gi += 1
        v1.heading(doc, f"（{row['no']}）{row['label']}", 3)
        image = FRAMES / row["keyframe"]
        if image.exists():
            pic = doc.add_paragraph()
            pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic.paragraph_format.keep_with_next = True
            pic.add_run().add_picture(str(image), width=Cm(15.5))
            v1.caption(doc, row["label"] if row["title"] in (row["label"], "") else f"{row['label']}（{row['title']}）")
        else:
            missing.append(str(image))
        v1.para(doc, f"操作：點左側選單「{group} > {row['label']}」，打開「{row['title']}」。", indent=0.85, after=2)
        if row.get("hints"):
            v1.para(doc, "這頁的重點：", indent=0.85, after=2)
            numbered(doc, row["hints"])
        v1.para(doc, f"操作動畫：系統「操作說明（動畫）」第 {row['no']} 項（網址 /guide#guide-{row['role']}-{row['no']}）。",
                indent=0.85, after=10)

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"系統使用手冊_{m['title']}_v{VERSION}_{DATE_FILE}.docx"
    doc.save(path)
    return path, len(rows), missing


if __name__ == "__main__":
    manuals = dict(v1.MANUALS, admin=ADMIN)
    for role in ("student", "teacher", "chief", "staff", "admin"):
        path, count, missing = build(role, manuals[role])
        print(path.name, f"選單 {count} 項", "缺圖：", missing or "無")
