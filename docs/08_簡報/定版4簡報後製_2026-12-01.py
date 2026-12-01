# -*- coding: utf-8 -*-
"""定版4（12-01）：同定版3的主線，系統畫面全部換成 12-01 走查後的新截圖，備忘稿對齊報告書 V5。
12-01 上午：在「備審 A4 與自傳」後補一頁「學生：送導師確認」（截圖 17，底部裁 14px）。

以下是定版3的說明：以「原風格_定版」（雲端同名檔，76 頁）為底，改成 15 分鐘主線。

使用者 11-30 晚上要求（經「專題待完成項目」對話轉達）：
- 簡報是報告書縮減出來的一條學校專題報告主線；15 分鐘，大部分介紹與展示系統。
- 一定要說清楚系統核心與特色，每一項 30 秒內講完；備忘稿標每頁秒數，加總不超過 15 分鐘。
- 照學長姊格式與報告書章節：目錄少、字少、不要口號、不自創樣式。
- 系統展示頁：放完整截圖，不裁切、不畫紅框（學長姊都是一頁一張完整截圖＋一句話）。
- 期中建議合成一頁；「開發動機與目的」30 秒；延畢生只一句帶過；電子證明書不放展示；
  登入、導師完整備審審閱、管理員 AI 設定三頁先放待截圖框；系統畫面這次不換（沿用同一批截圖）。

底稿與截圖都在主資料夾（只讀，不改）：
  D:/democase/ai/docs/08_簡報/資管科智慧學習歷程系統_專題報告簡報_2026-11-30_原風格_定版.pptx
  D:/democase/ai/docs/08_簡報/screens_展示版_2026-11-30/（1920×1200 完整截圖）
用法：python "docs/08_簡報/定版3簡報後製_2026-11-30.py" [底稿路徑] [輸出路徑]
"""
import copy
import importlib.util
import os
import sys

from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = r"D:\democase\ai\docs\08_簡報"
BASE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(MAIN, "資管科智慧學習歷程系統_專題報告簡報_2026-11-30_原風格_定版.pptx")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-12-01_定版4.pptx")
SHOTS = r"D:/democase/ai/.worktrees/p1201-walkthrough-audit/instance/ui-audit/2026-12-01/report-shots"
SHOT_T = r"D:/democase/ai/.worktrees/p1201-teacher-detail-design/instance/report-shots"
SHOT_A = r"D:/democase/ai/.worktrees/p1201-maintenance/instance/report-shots"

# 借用米白版產生程式的畫圖小工具（同一套顏色、字型），不執行它的 build()
spec = importlib.util.spec_from_file_location("gen", os.path.join(HERE, "米白版簡報產生程式_2026-11-30.py"))
g = importlib.util.module_from_spec(spec)
sys.argv = sys.argv[:1]
spec.loader.exec_module(g)

prs = Presentation(BASE)
slides = list(prs.slides)
S = {i + 1: s for i, s in enumerate(slides)}          # 底稿頁碼 → 投影片


def title_of(s):
    for sh in s.shapes:
        if sh.name == "標題" and sh.has_text_frame:
            return sh
    return None


def set_title(s, t):
    sh = title_of(s)
    r = sh.text_frame.paragraphs[0].runs
    r[0].text = t
    for x in r[1:]:
        x.text = ""


def clear_content(s, keep=("頂端玻璃列", "頁碼", "標題")):
    for sh in list(s.shapes):
        if sh.name in keep or sh.name.startswith("頁籤-"):
            continue
        sh._element.getparent().remove(sh._element)


def clone(src):
    """複製一張沒有圖片的投影片（背景、頂端列、頁籤、標題照原樣）。"""
    new = prs.slides.add_slide(src.slide_layout)
    for sh in list(new.shapes):
        sh._element.getparent().remove(sh._element)
    tree = new.shapes._spTree
    for el in src.shapes._spTree:
        if el.tag in (qn("p:nvGrpSpPr"), qn("p:grpSpPr")):
            continue
        tree.append(copy.deepcopy(el))
    return new


def notes(s, who, sec, body):
    s.notes_slide.notes_text_frame.text = f"【{who}｜約 {sec} 秒】\n{body}"


# ---------------------------------------------------------------- 期中建議合成一頁
s3 = S[3]
set_title(s3, "期中建議與改善")
clear_content(s3)
g.text(s3, g.LM + 0.35, 2.32, 4.6, 0.45, "老師的建議", size=22, color=g.MUTED, bold=True)
g.text(s3, g.LM + 5.75, 2.32, 4.6, 0.45, "我們的改法", size=22, color=g.MUTED, bold=True)
rows = [("目標校系和備審分開", "拆成兩頁，可連續加入"), ("新增經歷要有範本", "提供常用範本"),
        ("下載時要看得出在跑", "顯示「正在準備」"), ("老師端要看出是哪位學生", "標出姓名與學號"),
        ("延畢生要有人確認", "標示延畢，主任代確認"), ("審查時要找得到程式", "顯示畫面對應的程式")]
y = 2.85
for a, b in rows:
    g.card(s3, g.LM, y, g.CW, 0.6, shade=False)
    g.text(s3, g.LM + 0.35, y, 4.75, 0.6, a, size=24, anchor="m")
    g.arrow(s3, g.LM + 5.05, y + 0.3, LM5 := g.LM + 5.5, y + 0.3, color=g.ACCENT, w=2.5)
    g.text(s3, g.LM + 5.75, y, 4.5, 0.6, b, size=24, bold=True, color=g.ACCENT, anchor="m")
    chip = g.box(s3, g.LM + g.CW - 1.4, y + 0.1, 1.15, 0.4, fill=g.OK_SOFT, radius=0.2)
    g.text(s3, 0, 0, 0, 0, [[("已完成", {"color": "145C51", "bold": True})]], size=18, align="c", anchor="m", shape=chip)
    y += 0.67
notes(s3, "田心于", 12, "指導老師給的六項建議都改了：目標和備審分開、經歷有範本、下載看得出在跑、"
      "老師端標出姓名學號、延畢生有主任代確認、可以顯示程式位置。\n※ 延畢生只用這一句帶過，報告時不展示。")

# ---------------------------------------------------------------- 開發動機與目的
s5 = S[5]
set_title(s5, "開發動機與目的")
clear_content(s5)


def chain(s, y, label, items, color):
    g.text(s, g.LM, y, 1.3, 0.75, label, size=28, bold=True, color=color, anchor="m")
    x = g.LM + 1.4
    gap = 0.38
    widths = [0.42 + 0.36 * len(t) for t in items]
    for i, (t, w) in enumerate(zip(items, widths)):
        b = g.box(s, x, y, w, 0.75, fill=g.SHEET, line=color, lw=1.5, radius=0.14)
        g.text(s, 0, 0, 0, 0, [[(t, {"bold": True})]], size=26, align="c", anchor="m", shape=b)
        x += w
        if i < len(items) - 1:
            g.arrow(s, x + 0.04, y + 0.375, x + gap - 0.04, y + 0.375, color=color, w=2.5)
            x += gap


chain(s5, 2.75, "動機", ["資料分散", "升學前才翻", "漏件、導師難確認"], g.WARN)
chain(s5, 4.35, "目的", ["選校系", "收資料", "比對缺口", "導師確認", "產出備審"], g.ACCENT)
notes(s5, "田心于", 30,
      "五專五年累積的成績、證照、競賽和實習，散在電腦、雲端、紙本和學校各個網站。"
      "到專五準備二技備審才回頭翻，常常漏件，導師也很難一一確認。"
      "所以我們的目的是：先選目標校系，把五年資料收在同一個地方，系統比對還缺什麼，導師確認後產出完整備審資料。"
      "AI 只幫忙整理和提醒，最後決定還是人。")

# ---------------------------------------------------------------- 系統核心、三個特色、11-30 新增（由底稿第 6 頁複製）
s6 = S[6]
core = clone(s6); set_title(core, "系統核心：從資料到備審的一條主線"); clear_content(core)
g.card(core, g.LM, 2.6, g.CW, 2.3)
g.text(core, g.LM + 0.6, 3.0, g.CW - 1.2, 1.7,
       ["上傳資料、核對確認 → 選目標校系、看準備度", "→ 整理備審與自傳 → 送導師確認 → 下載備審"],
       size=30, bold=True, spacing=1.6)
g.text(core, g.LM, 5.15, g.CW, 0.5, "和系統總流程圖（D-47）一致", size=22, color=g.INK_SOFT)
notes(core, "張馨羽", 30,
      "系統的核心是一條主線：學生上傳成績單和證照，核對確認後才寫入；選好目標校系，系統照簡章算準備度、列出缺件；"
      "接著整理備審和自傳，送導師確認，最後下載完整備審資料。這條線和報告書的系統總流程圖一致。\n"
      "※ 依報告書 V4 第三章與圖 D-47 總流程圖。")

feats = [
    ("系統特色一：Evidence 證據", g.ACCENT, ["確認過的資料有證據編號、保留原始檔", "自傳段落可以引用證據", "導師點段落就看得到依據"],
     "第一個特色是 Evidence。確認過的資料都有證據編號、保留原始檔；自傳段落可以引用，導師點一下就看到依據。"),
    ("系統特色二：送審快照", g.OK, ["送審當下固定自傳、證據與資料", "之後修改另存新版，不改舊快照", "內容變了，導師確認會被擋下"],
     "第二個是送審快照。送出那一刻的內容固定下來，學生再改會另存新版；內容如果變了，導師確認會被擋下。"),
    ("系統特色三：人工確認", g.YEAR[4], ["OCR 在本機辨識，學生對照原圖確認", "AI 只做建議，送出前遮蔽個資", "招生資料更新要管理員核准"],
     "第三個是人工確認。OCR 在本機辨識，學生對照原圖確認才算數；AI 只做建議，送出前先遮蔽個資；招生資料更新要管理員核准。"),
]
feat_slides = []
for t, col, lines, say in feats:
    s = clone(s6); set_title(s, t); clear_content(s)
    g.card(s, g.LM, 2.4, g.CW, 3.0)
    g.box(s, g.LM + 0.5, 2.85, 0.6, 0.6, fill=col, radius=0.08, rot=10)
    g.text(s, g.LM + 1.4, 2.72, g.CW - 1.9, 2.5, lines, size=30, spacing=1.5)
    notes(s, "張馨羽", 20, say + "\n※ 依《系統規格設計書 v2》第 38、44、69、93 行與報告書 V4 第三章。")
    feat_slides.append(s)

new = clone(s6); set_title(new, "11-30 新增"); clear_content(new)
items = [("Google 登入", "只有一個登入頁\n自動判斷身分", g.ACCENT),
         ("AI 即時切換", "切到 Gemini\n不用重開就生效", g.OK),
         ("正式資料庫", "MySQL 最新版\n77 張表中文說明", g.YEAR[4])]
cw = (g.CW - 2 * 0.35) / 3
for i, (k, v, col) in enumerate(items):
    x = g.LM + i * (cw + 0.35)
    g.card(new, x, 2.4, cw, 4.0)
    g.box(new, x + 0.42, 2.8, 0.55, 0.55, fill=col, radius=0.08, rot=10)
    g.text(new, x + 0.42, 3.5, cw - 0.6, 0.75, k, size=30, bold=True, color=col)
    g.text(new, x + 0.42, 4.35, cw - 0.6, 1.8, v, size=26, spacing=1.25)
notes(new, "張馨羽", 30,
      "11-30 新增三項：登入只剩一個頁面，用學校 Google 帳號登入，系統依帳號自動判斷身分；"
      "管理員在 AI 設定頁切到 Gemini，不用重開就生效，報告當天本機 AI 太慢可以這樣切；"
      "正式 MySQL 已遷移到最新版，77 張表都有中文說明。\n"
      "※ 依分支 claude/p1201-google-name、claude/p1201-remaining、claude/p1201-db-comments 開發日誌。")

# ---------------------------------------------------------------- 目錄
s2 = S[2]
toc = {sh.name: sh for sh in s2.shapes}
def set_run(sh, t):
    r = sh.text_frame.paragraphs[0].runs
    r[0].text = t
    for x in r[1:]:
        x.text = ""
set_run(toc["TextBox 21"], "1.2\u3000開發動機與目的")
set_run(toc["TextBox 22"], "1.3\u3000系統核心")
for k, t in ((1, "1.4\u3000系統特色"), (2, "1.5\u300011-30 新增")):
    el = copy.deepcopy(toc["TextBox 22"]._element)
    s2.shapes._spTree.append(el)
    sh = s2.shapes[-1]
    sh.top = toc["TextBox 22"].top + int(Inches(0.575)) * k
    set_run(sh, t)
notes(s2, "田心于", 5, "報告分四個部分，主要時間放在系統展示。")

# ---------------------------------------------------------------- 系統展示：完整截圖、不裁切、不畫框
SHOT = {13: "01_訪客_公開首頁.png", 14: "02_訪客_登入頁.png", 15: "03_學生_五年首頁.png", 16: "04_學生_我的資料總覽.png",
        17: "05_學生_上傳資料.png", 18: "07_學生_確認辨識結果.png", 19: "08_學生_檢定證照.png", 22: "09_學生_實習履歷.png",
        23: "10_學生_畢業門檻積木.png", 24: "11_學生_二技目標校系.png", 26: "12_學生_推薦排序.png",
        27: "13_學生_升學路線比較.png", 29: "14_學生_準備度與缺件.png", 30: "15_學生_各校備審進度.png",
        31: "16_學生_備審A4與自傳.png", 32: "20_導師_工作台.png", 33: "21_導師_學生名單.png", 34: "22_導師_畢業門檻.png",
        36: "23_導師_學生自傳一覽.png", 37: "24_導師_完整備審審閱.png", 38: "25_導師_實習履歷一覽.png", 40: "26_科主任_年級總覽.png",
        41: "27b_科主任_全年級學生分頁.png", 42: "28_科主任_科助權限.png", 43: "29_科助_表單管理.png",
        45: "31_管理者_系統總覽.png", 47: "32_管理者_批次新增學生.png", 48: "33_管理者_升學管道與簡章Agent.png",
        50: "35_管理者_功能開關.png"}
FY, FH = 2.05, 4.82          # 圖放在標題下方，整張 1280×800 畫面（16:10）縮放放進來


def strip_picture(s):
    for sh in list(s.shapes):
        if sh.shape_type == 13 or (sh.name.startswith("Rounded Rectangle") and not sh.has_text_frame) \
                or (sh.name.startswith("Rounded Rectangle") and not sh.text_frame.text.strip()):
            sh._element.getparent().remove(sh._element)


def put_full(s, fname):
    fp = fname if os.path.isabs(fname) else os.path.join(SHOTS, fname)
    W, H = Image.open(fp).size
    h = FH; w = h * W / H
    x = (g.SW - w) / 2
    g.card(s, x - 0.05, FY - 0.05, w + 0.1, h + 0.1, fill="FFFFFF", radius=0.04)
    pic = s.shapes.add_picture(fp, Inches(x), Inches(FY), Inches(w), Inches(h))
    pic.name = "系統畫面 " + os.path.basename(fname)


def put_pending(s, url, why):
    x, w = g.LM + 0.6, g.CW - 1.2
    g.box(s, x, FY, w, FH, fill="E2DED6", line="8A8F98", lw=1.5, radius=0.12, dash=True, name="系統畫面（待截圖）")
    g.text(s, x, FY + 1.5, w, 0.8, "系統畫面（待截圖）", size=36, bold=True, color=g.MUTED, align="c")
    g.text(s, x, FY + 2.35, w, 0.55, url, size=24, color=g.MUTED, align="c")
    g.text(s, x, FY + 2.95, w, 0.55, why, size=24, color=g.MUTED, align="c")


for n, f in SHOT.items():
    strip_picture(S[n]); put_full(S[n], f)

set_title(S[14], "訪客：登入")
set_title(S[17], "學生：上傳資料")
set_title(S[18], "學生：確認辨識結果")
set_title(S[37], "導師：完整備審審閱")


def shot_clone(src, title, path):
    s = clone(src)
    strip_picture(s)
    for sh in list(s.shapes):
        if sh.shape_type == 13:
            sh._element.getparent().remove(sh._element)
    set_title(s, title)
    put_full(s, path)
    return s


# 17 送導師確認區：最下面「產出備審」黑色按鈕被畫面邊緣切一半，只裁掉底部 14px（1280×786），其餘不動。
CROP_DIR = os.path.join(HERE, "截圖裁切_2026-12-01")
os.makedirs(CROP_DIR, exist_ok=True)
REVIEW_SHOT = os.path.join(CROP_DIR, "17_學生_送導師確認區_裁底.png")
_im = Image.open(os.path.join(SHOTS, "17_學生_送導師確認區.png"))
_im.crop((0, 0, _im.width, 786)).save(REVIEW_SHOT)
review = shot_clone(S[31], "學生：送導師確認", REVIEW_SHOT)

ai = shot_clone(S[49], "管理者：AI 設定", os.path.join(SHOTS, "34_管理者_AI設定.png"))
mnt = shot_clone(S[49], "管理者：系統維護", os.path.join(SHOT_A, "A1_系統維護_1280.png"))
ext = [shot_clone(S[36], "附錄｜導師：學生個人頁", os.path.join(SHOT_T, "T1_導師學生個人頁.png")),
       shot_clone(S[36], "附錄｜導師：自傳審閱", os.path.join(SHOT_T, "T2_導師自傳審閱.png")),
       shot_clone(S[16], "附錄｜學生：匯入獎懲確認", os.path.join(SHOTS, "19_學生_匯入獎懲確認頁.png"))]
notes(ext[0], "附錄", 0, "【畫面】導師看單一學生的個人頁。\n※ 15 分鐘版不講，被問到再開。")
notes(ext[1], "附錄", 0, "【畫面】導師審閱學生自傳，上方標出正在看哪位學生。\n※ 15 分鐘版不講，被問到再開。")
notes(ext[2], "附錄", 0, "【畫面】匯入獎懲確認頁（學號、姓名已遮蔽，獎懲為假資料）。學生確認一次，就把獎懲建成經歷。\n※ 15 分鐘版不講，被問到再開。")

D = "林承諺操作、張馨羽講"
SAY = {
    13: (20, "【畫面】公開首頁。\n【講】不用登入就看得到資管科的最新活動。"),
    14: (22, "【畫面】登入頁。\n【講】登入只有一頁，系統依帳號自動判斷是學生、老師還是管理員；學生用學校 Google 帳號登入，登入前先看到個資告知。"),
    15: (24, "【畫面】五年首頁。\n【講】首頁告訴學生現在幾年級、累積了幾筆資料；五年的資料像紙一樣攤在桌上，點一張就打開。"),
    16: (20, "【畫面】我的資料總覽。\n【講】資料依成績、成果、實習分類；匯入獎懲確認一次，就一起建成經歷。"),
    17: (22, "【畫面】上傳資料。\n【講】學校沒有電子成績單，學生到行政大樓 2 樓教務處前的學生繳費機列印紙本，拍照或掃描成 PDF 上傳。"),
    18: (22, "【畫面】確認辨識結果（學號、姓名已遮蔽，成績單是假檔）。\n【講】在本機辨識，左邊原圖、右邊結果，學生對照確認才寫入。"),
    19: (20, "【畫面】檢定證照。\n【講】證照要學生確認過，才算進畢業門檻。"),
    22: (20, "【畫面】實習履歷。\n【講】左邊是學校格式，確認過的資料可以直接帶入，下載 Word。"),
    23: (24, "【畫面】畢業門檻。\n【講】六塊積木：三張證照、必修、選修、總學分，缺什麼一眼看到。"),
    24: (20, "【畫面】二技目標校系。\n【講】先選目標，系統才知道要幫你準備什麼。"),
    26: (20, "【畫面】推薦排序。\n【講】照自己的資料排序，可以連續加入目標。"),
    27: (20, "【畫面】升學路線比較。\n【講】二技、插大、四技的資格和考法放在一起比。"),
    29: (24, "【畫面】準備度與缺件。\n【講】準備度是基本分 20 分起，依簡章配分往上加；這是準備程度，不是錄取機率。"),
    30: (20, "【畫面】各校備審進度。\n【講】每一所學校分四步，看得到走到哪裡。"),
    31: (20, "【畫面】備審 A4 與自傳。\n【講】直接在 A4 紙面上改自傳，備審長什麼樣子就在紙上改。"),
    32: (20, "【畫面】導師工作台。\n【講】導師一進來就知道今天有幾件要處理。"),
    33: (20, "【畫面】學生名單。\n【講】只看得到自己負責班級的學生。"),
    34: (20, "【畫面】導師畢業門檻。\n【講】全班誰有缺口，可以優先提醒。"),
    36: (20, "【畫面】學生自傳。\n【講】清單看得出誰在等確認，按「看完整備審」進審閱頁。"),
    37: (24, "【畫面】完整備審審閱。\n【講】導師直接看學生完整的備審資料，可以留言、確認或退回；上方標出正在看哪位學生。\n※ 組員 111534107 做的；完整備審有 12 種版型（autobiography_layouts.py）。"),
    38: (20, "【畫面】導師看實習履歷。\n【講】實習履歷導師只能查看，不能改。"),
    40: (20, "【畫面】年級總覽。\n【講】各年級一列，只計算學生確認過的資料。"),
    41: (20, "【畫面】全年級學生。\n【講】科主任全年級唯讀查看，可以篩年級和班級。"),
    42: (20, "【畫面】科助權限。\n【講】導師和科助能看什麼，由科主任在「班級與權限」開關；系統管理員只在帳號管理設定職稱。"),
    43: (24, "【畫面】表單管理。\n【講】科助從學校網站更新表單，科主任核准才上架；學生和老師從同一個地方下載。"),
    45: (20, "【畫面】系統總覽。\n【講】管理員首頁列出今天要處理的事。"),
    47: (20, "【畫面】批次新增學生。\n【講】上傳名單先預覽，確認後才建立帳號。"),
    48: (20, "【畫面】升學管道與簡章 Agent。\n【講】定期巡查招生資料，管理員核准才生效。"),
    50: (20, "【畫面】功能開關。\n【講】功能可以關閉，資料不會刪除。"),
}
for n, (sec, body) in SAY.items():
    notes(S[n], D, sec, body)
notes(review, D, 18, "【畫面】送導師確認（各校備審進度頁右上的「導師確認」）。\n【講】自傳寫好按送導師，送出的那一版就固定下來；"
      "寫好、送導師、導師回覆、確認四步，看得到走到哪。\n※ 截圖是測試站假資料：已送出第 1 版、等導師回覆；最下面裁掉 14px（按鈕被切一半）。")
notes(ai, D, 20, "【畫面】AI 設定。\n【講】管理員選要用哪家 AI，切到 Gemini 不用重開就生效；報告當天本機 AI 太慢就這樣切。\n"
      "※ 截圖是測試站，沒放金鑰，所以畫面寫「目前 AI 功能沒有作用」；正式展示站有設定。被問到就這樣說明。")
notes(mnt, D, 20, "【畫面】系統維護。\n【講】管理員可以切換「維護中」；功能總覽列出系統有哪些功能，找程式可以現場查到畫面對應的程式。\n"
      "※ 依報告書 V5 系統維護一節。")

# 底稿其他頁的秒數
notes(S[7], "張馨羽", 12, "系統總流程：管理員先準備帳號和規則；學生登入、上傳資料核對確認，選目標校系看準備度；選好目標後整理備審，送導師確認或下載。")
for n, (who, say) in {8: ("張馨羽", "學生：上傳確認、選目標、整理備審、下載。"), 9: ("張馨羽", "班導師：看學生、審閱備審。"),
                      10: ("張馨羽", "科主任：核准、指派、看全年級。"), 11: ("張馨羽", "科助：處理後送主任核准。"),
                      12: ("張馨羽", "管理者：帳號、資料與設定。")}.items():
    notes(S[n], who, 5, say)
notes(S[1], "田心于", 6, "各位老師好，我們的題目是「資管科智慧學習歷程系統」，指導老師是李栢松老師。")
notes(S[51], "田心于", 8, "這是我們三個人的分工。")
notes(S[52], "田心于", 15, "12-01 全站走查：171 頁、按鈕實際點過 108 種，錯誤 0。"
      "還沒做到的是套用各校指定格式和正式環境驗收。以上報告，敬請指導。\n※ 依報告書 V5 全站走查結果。")

# ---------------------------------------------------------------- 附錄「功能需求與目前狀態」照報告書 V4 詳細版第五章（表 5-2）
s55 = S[55]
set_title(s55, "功能需求與目前狀態")
clear_content(s55)
stats = [("29", "完成", g.OK, g.OK_SOFT), ("6", "部分完成", g.WARN, g.WARN_SOFT), ("1", "未完成", g.DANGER, g.DANGER_SOFT)]
cw = 2.45
for i, (num, lab, col, soft) in enumerate(stats):
    x = g.LM + i * (cw + 0.3)
    g.card(s55, x, 2.4, cw, 2.75, fill=soft, line=col)
    g.text(s55, x, 2.6, cw, 1.4, num, size=80, bold=True, color=col, align="c", anchor="m")
    g.text(s55, x, 4.1, cw, 0.6, lab, size=28, bold=True, color=g.INK, align="c")
x = g.LM + 3 * (cw + 0.3) + 0.1
w = g.CW - (x - g.LM)
g.card(s55, x, 2.4, w, 2.75)
g.text(s55, x + 0.35, 2.6, w - 0.6, 0.5, "完成度", size=24, color=g.MUTED, bold=True)
g.text(s55, x + 0.35, 3.15, w - 0.6, 0.9, "待重算", size=48, bold=True, color=g.ACCENT)
g.text(s55, x + 0.35, 4.15, w - 0.6, 0.9, "部分完成算一半", size=24, color=g.INK_SOFT)
g.text(s55, g.LM, 5.45, g.CW, 1.0, ["共 36 項。未完成：套用各校指定備審格式。", "正式 MySQL、學校伺服器屬環境驗收，另外列。"],
       size=24, color=g.INK_SOFT)
notes(s55, "附錄", 0, "功能需求共 36 項：完成 29、部分完成 6、未完成 1（套用各校指定備審格式）。"
      "部分完成多半卡在學校帳號或政策：Google 登入實機、表單自動更新、失敗改人工、通知信、Google 雲端、保存期限。"
      "完成度待重算，不沿用 11-29 的 89%。\n"
      "※ 依報告書 V4 詳細版第五章（表 5-2）。")

# ---------------------------------------------------------------- 排順序；拿掉的展示頁移到附錄
main_order = ([S[1], S[2], S[3], S[5], core] + feat_slides + [new] + [S[n] for n in range(7, 13)]
              + [S[13], S[14], S[15], S[16], S[17], S[18], S[19], S[22], S[23], S[24], S[26], S[27], S[29], S[30], S[31], review,
                 S[32], S[33], S[34], S[36], S[37], S[38], S[40], S[41], S[42], S[43], S[45], S[47], S[48], ai, S[50], mnt,
                 S[51], S[52]])
moved = [S[n] for n in (20, 21, 25, 28, 35, 39, 44, 46, 49)]          # 從正文拿掉的展示頁
for s in moved:
    t = title_of(s).text_frame.text
    set_title(s, "附錄｜" + t)
    body = s.notes_slide.notes_text_frame.text.split("\n", 1)
    notes(s, "附錄", 0, (body[1] if len(body) > 1 else "") + "\n※ 15 分鐘版不講，被問到再開。")
    s.notes_slide.notes_text_frame.text = s.notes_slide.notes_text_frame.text.replace("【附錄｜約 0 秒】", "【附錄｜不計時】")
appendix = [S[n] for n in range(53, 77)] + moved + ext
import re as _re
for s in appendix:                                                       # 附錄一律不計時
    tf = s.notes_slide.notes_text_frame
    tf.text = _re.sub(r"^【[^】]*】", "【附錄｜不計時】", tf.text) if tf.text.startswith("【") else "【附錄｜不計時】\n" + tf.text
drop = [S[4], S[6]]                                                    # 期中（二）已合併、舊的特色合併頁已拆開

idlst = prs.slides._sldIdLst
el_of = {id(s): el for s, el in zip(list(prs.slides), list(idlst))}   # 先記下每張投影片對應的清單項目
for el in list(idlst):
    idlst.remove(el)
for s in main_order + appendix:
    idlst.append(el_of[id(s)])
for s in drop:
    prs.part.drop_rel(el_of[id(s)].get(qn("r:id")))

# 頁碼重排
total = 0
for i, s in enumerate(prs.slides, 1):
    for sh in s.shapes:
        if sh.name == "頁碼" and sh.has_text_frame:
            set_run(sh, str(i))
for s in main_order:
    import re
    m = re.match(r"【[^｜]+｜約 (\d+) 秒】", s.notes_slide.notes_text_frame.text)
    total += int(m.group(1)) if m else 0

# 雲端連接器一次只能上傳 10 MB：拿掉投影片已不再引用的舊圖，再把 80 KB 以上的 PNG 壓成 256 色（尺寸、比例不變）
for s in prs.slides:
    xml = s._element.xml
    for rid, rel in list(s.part.rels.items()):
        if rel.reltype.endswith("/image") and f'"{rid}"' not in xml:
            s.part.drop_rel(rid)
prs.save(OUT)

import io as _io
import shutil
import zipfile
tmp = OUT + ".tmp"
with zipfile.ZipFile(OUT) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
    for it in zi.infolist():
        b = zi.read(it.filename)
        if it.filename.startswith("ppt/media/") and it.filename.endswith(".png") and len(b) > 80_000:
            q = Image.open(_io.BytesIO(b)).convert("RGBA").quantize(
                colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            buf = _io.BytesIO()
            q.save(buf, "PNG", optimize=True)
            if len(buf.getvalue()) < len(b):
                b = buf.getvalue()
        zo.writestr(it, b)
shutil.move(tmp, OUT)
print(OUT, round(os.path.getsize(OUT) / 1e6, 2), "MB")
print("總頁數", len(prs.slides), "正文", len(main_order), "附錄", len(appendix), "正文秒數", total)
