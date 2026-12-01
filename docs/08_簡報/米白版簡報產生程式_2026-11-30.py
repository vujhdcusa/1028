# -*- coding: utf-8 -*-
"""產生「資管科智慧學習歷程系統_專題報告簡報_2026-11-30_米白版.pptx」。

用法（在專案根目錄）：python "docs/08_簡報/米白版簡報產生程式_2026-11-30.py"
- 需要 python-pptx（專案已安裝）。
- 顏色、字型取自系統 CSS：app/static/css/design-system.css、public-shell.css、bg-squares.css。
- 背景方塊放在投影片版面（版面配置）上，改一次全份一起變。
- 系統展示頁只放灰色框「系統畫面（待截圖）」，之後換截圖時直接在 PowerPoint 裡把灰框換成圖片。
"""
import copy
import io
import os
import sys
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.oxml.ns import qn
from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-11-30_米白版.pptx")
if len(sys.argv) > 1:  # 簡報開在 PowerPoint 裡時，可以先輸出到別的路徑檢查
    OUT = sys.argv[1]
IMG_DIR = os.path.join(ROOT, "docs", "images")
ERD = os.path.join(IMG_DIR, "D-09-erd-full-1-2026-11-30.png")

# ---- 系統色票（design-system.css :root） ----
PAPER = "F3EFE6"      # --paper
PAPER_DEEP = "E9E2D3" # --paper-deep
SHEET = "FFFDF8"      # --sheet
INK = "1C2230"        # --ink
INK_SOFT = "3A4252"   # --ink-soft
MUTED = "5F6470"      # --muted 加深一點，投影機上才看得清楚（原 #6a6f78）
LINE = "D6CDBB"       # --line
ACCENT = "2448C9"     # --accent（方塊顏色也用它，bg-squares.css）
ACCENT_SOFT = "DFE5F8"
OK = "1F8A7A"; OK_SOFT = "DCEFEB"
WARN = "B7791F"; WARN_SOFT = "F6EAD2"
DANGER = "C2412D"; DANGER_SOFT = "F8E1DC"
YEAR = ["2448C9", "1F8A7A", "D9961F", "D4553A", "6B4BC2"]  # --year-1～5
HOME_GREEN = "52745D"      # home-film.css .film__title 第一段
HOME_BLUE = "3158BD"       # --ph-blue
HOME_FOLDER = "4F84DC"     # --ph-folder（首頁資料夾是漸層 #6a9fe8→#3f73cd，PowerPoint 用單色）
HOME_FOLDER_TAB = "6A9FE8"
FONT = "Microsoft JhengHei"  # 系統 --font-sans 的 Windows 字型

SW, SH = 13.333, 7.5
LM = 0.75          # 左右邊界
CW = SW - 2 * LM   # 內容寬

TABS = [("建議", "期中建議"), ("動機", "動機"), ("特色", "特色"), ("角色", "角色"), ("功能", "功能"),
        ("架構", "架構"), ("流程", "流程"), ("資料庫", "資料庫"), ("展示", "展示"), ("資安", "資安"), ("分工", "分工"), ("展望", "展望")]


# ---------------------------------------------------------------- 小工具
def rgb(h):
    return RGBColor.from_string(h)


def _alpha(fill_elm_parent, alpha):
    """在 srgbClr 底下加透明度（alpha 0-100，100＝不透明）。"""
    clr = fill_elm_parent.find(qn("a:srgbClr"))
    if clr is not None:
        for a in clr.findall(qn("a:alpha")):
            clr.remove(a)
        el = etree.SubElement(clr, qn("a:alpha"))
        el.set("val", str(int(alpha * 1000)))


def shadow(shape, blur=0.25, dist=0.08, alpha=22, color="3C280A"):
    spPr = shape._element.spPr
    for e in spPr.findall(qn("a:effectLst")):
        spPr.remove(e)
    eff = etree.SubElement(spPr, qn("a:effectLst"))
    sh = etree.SubElement(eff, qn("a:outerShdw"))
    sh.set("blurRad", str(int(Emu(Inches(blur)))))
    sh.set("dist", str(int(Emu(Inches(dist)))))
    sh.set("dir", "5400000")
    sh.set("algn", "t")
    sh.set("rotWithShape", "0")
    c = etree.SubElement(sh, qn("a:srgbClr"))
    c.set("val", color)
    a = etree.SubElement(c, qn("a:alpha"))
    a.set("val", str(alpha * 1000))


def no_shadow(shape):
    spPr = shape._element.spPr
    for e in spPr.findall(qn("a:effectLst")):
        spPr.remove(e)
    etree.SubElement(spPr, qn("a:effectLst"))


def box(sl, x, y, w, h, fill=None, alpha=None, line=None, line_alpha=None, lw=1.0,
        radius=None, rot=0, dash=False, shape=None, name=None):
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    s = sl.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
        if alpha is not None:
            _alpha(s._element.spPr.find(qn("a:solidFill")), alpha)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(lw)
        if line_alpha is not None:
            _alpha(s._element.spPr.find(qn("a:ln")).find(qn("a:solidFill")), line_alpha)
        if dash:
            s.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    else:
        s.line.fill.background()
    if rot:
        s.rotation = rot
    no_shadow(s)
    if name:
        s.name = name
    s.text_frame.text = ""
    return s


def _font(run, size, bold=False, color=INK, italic=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    latin = rPr.get_or_add_latin()
    latin.set("typeface", FONT)
    for tag in ("a:ea", "a:cs"):
        for e in rPr.findall(qn(tag)):
            rPr.remove(e)
    ea = etree.Element(qn("a:ea")); ea.set("typeface", FONT)
    cs = etree.Element(qn("a:cs")); cs.set("typeface", FONT)
    latin.addnext(ea)
    ea.addnext(cs)


def text(sl, x, y, w, h, paras, size=28, bold=False, color=INK, align="l", anchor="t",
         spacing=1.1, after=0, margin=0.0, shape=None, name=None):
    """paras：字串、或段落清單；段落可以是字串或 [(文字, {size,bold,color}), ...]。"""
    if shape is None:
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    else:
        tb = shape
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    m = Inches(margin)
    tf.margin_left = tf.margin_right = m
    tf.margin_top = tf.margin_bottom = Inches(0.02) if margin == 0 else m
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    if isinstance(paras, str):
        paras = [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        p.line_spacing = spacing
        if after:
            p.space_after = Pt(after)
        runs = [(para, {})] if isinstance(para, str) else para
        for t, o in runs:
            r = p.add_run()
            r.text = t
            _font(r, o.get("size", size), o.get("bold", bold), o.get("color", color))
    if name:
        tb.name = name
    return tb


def card(sl, x, y, w, h, fill=SHEET, line=LINE, radius=0.14, shade=True):
    c = box(sl, x, y, w, h, fill=fill, line=line, lw=1.0, radius=radius)
    if shade:
        shadow(c, blur=0.25, dist=0.08, alpha=18)
    return c


def arrow(sl, x1, y1, x2, y2, color=INK_SOFT, w=2.25):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle"); tail.set("w", "med"); tail.set("len", "med")
    return c


# ---------------------------------------------------------------- 系統畫面截圖
SCREENS = os.path.join(HERE, "screens")
SHOT_SKIP = {"admin-dashboard"}           # 同頁有兩張時，投影片用另一張
SHOT_PENDING = {"確認辨識結果": "示範成績單含真實個資，待用遮蔽過的檔案重截",
               "電子獎狀": "電子證明書／獎狀還在改，先不放"}
HIGHLIGHT = "D33A2C"


def load_shots():
    """讀 screens/_shots.json：頁碼 → 那頁用的局部放大圖與重點框（裁切後像素座標）。"""
    import json
    path = os.path.join(SCREENS, "_shots.json")
    if not os.path.exists(path):
        return {}
    out = {}
    for r in json.load(open(path, encoding="utf-8")):
        if not r.get("focus") or any(k in r["focus"] for k in SHOT_SKIP):
            continue
        out[r["page"]] = r
    return out


def place_shot(sl, rec):
    """截圖放大到「一句說明」下方的整塊區域；有重點就畫紅框。回傳圖片左上角（放角色標籤用）。"""
    fp = os.path.join(SCREENS, rec["focus"])
    W, H = Image.open(fp).size
    ax, ay, aw, ah = LM, 2.68, CW, SH - 2.68 - 0.62
    s = min(aw / W, ah / H)
    w, h = W * s, H * s
    x, y = ax + (aw - w) / 2, ay
    card(sl, x - 0.06, y - 0.06, w + 0.12, h + 0.12, fill="FFFFFF", radius=0.06)
    pic = sl.shapes.add_picture(fp, Inches(x), Inches(y), Inches(w), Inches(h))
    pic.name = "系統畫面 " + rec["focus"]
    hl = rec.get("highlight")
    if hl:
        x0, y0, x1, y1 = [max(0, v) for v in hl]
        x1, y1 = min(x1, W), min(y1, H)
        b = box(sl, x + x0 * s, y + y0 * s, (x1 - x0) * s, (y1 - y0) * s, line=HIGHLIGHT, lw=4.5, radius=0.06,
                name="重點框")
    return x, y


# ---------------------------------------------------------------- 演講稿 → 備忘稿
SPEECH = os.path.join(HERE, "演講稿_米白版_2026-11-30.md")


def read_speech(path):
    """讀演講稿：「## 第 N 頁｜標題」、「- 講者：誰｜約 N 秒」、內容；「> ※」開頭的提醒去掉「> 」。"""
    import re
    pages, cur = {}, None
    for line in open(path, encoding="utf-8").read().splitlines():
        m = re.match(r"^## 第 (\d+) 頁｜(.+)$", line)
        if m:
            cur = {"title": m.group(2).strip(), "who": "", "sec": 0, "body": []}
            pages[int(m.group(1))] = cur
            continue
        if cur is None:
            continue
        m = re.match(r"^- 講者：(.+?)｜約 (\d+) 秒", line)
        if m and not cur["who"]:
            cur["who"], cur["sec"] = m.group(1), int(m.group(2))
            continue
        if line.startswith("> "):
            line = line[2:]
        cur["body"].append(line)
    for p in pages.values():
        p["body"] = "\n".join(l for l in p["body"] if l.strip()).strip()
    return pages


def apply_speech(prs):
    """正文每頁的備忘稿換成演講稿內容（演講稿是唯一來源）；附錄頁不在演講稿裡，保留原備忘稿。"""
    if not os.path.exists(SPEECH):
        return
    pages = read_speech(SPEECH)
    for i, sl in enumerate(prs.slides, 1):
        p = pages.get(i)
        if not p:
            continue
        shown = ""
        for sh in sl.shapes:
            if sh.name in ("標題", "大字標題") and sh.has_text_frame:
                shown = sh.text_frame.text.replace("\n", "")
                break
        key = p["title"]
        if shown and not key.startswith("分隔頁") and key not in shown and shown not in key and i != 1:
            print(f"注意：第 {i} 頁演講稿標題「{p['title']}」和投影片「{shown}」不一樣")
        sl.notes_slide.notes_text_frame.text = f"【{p['who']}｜約 {p['sec']} 秒】\n{p['body']}"
    print("演講稿頁數", len(pages), "正文秒數", sum(p["sec"] for p in pages.values()))


# ---------------------------------------------------------------- 正式圖切段
FIG_Y, FIG_H, FIG_W, FIG_GAP = 2.1, 4.75, CW, 0.25


def _cut_at_blank(ink_profile, target, lo, hi, span=None):
    """在 lo～hi 之間找墨水最少、又最接近 target 的那一列（或一欄）。
    span＝那一欄墨水上下跨多遠：單條箭頭跨很短、菱形或方框的邊跨很長，所以優先切在箭頭上。"""
    lo, hi = max(1, int(lo)), min(len(ink_profile) - 1, int(hi))
    best = None
    for i in range(lo, hi):
        cost = int(ink_profile[i]) + (int(span[i]) * 2 if span is not None else 0)
        key = (cost, abs(i - target))
        if best is None or key < best[0]:
            best = (key, i)
    return best[1] if best else int(target)


def split_figure(im, bw, bh, gap):
    """回傳 (切好的圖片清單, "cols" 或 "rows")。cols＝直的圖切成幾段左右並排；rows＝扁的圖切成幾段上下排。
    比較 1～3 段哪一種放得最大；多切一段至少要放大 15% 才切。"""
    W, H = im.size
    a = np.asarray(im.convert("L")) < 200
    row_ink, col_ink = a.sum(axis=1), a.sum(axis=0)
    opts = []
    for n in (1, 2, 3):
        opts.append((min(bh / (H / n), (bw - gap * (n - 1)) / (n * W)), "cols", n))
        if n > 1:
            opts.append((min(bw / (W / n), (bh - gap * (n - 1)) / (n * H)), "rows", n))
    base = opts[0][0]
    best = opts[0]
    for o in opts[1:]:
        if o[0] > best[0] * 1.15 and o[0] > base * 1.15:
            best = o
    _, mode, n = best
    if n == 1:
        return [im], "cols"
    cuts = [0]
    L = H if mode == "cols" else W
    prof = row_ink if mode == "cols" else col_ink
    m = a if mode == "rows" else a.T  # 每一欄（或每一列）裡墨水的上下範圍
    has = m.any(axis=0)
    first = np.where(has, m.argmax(axis=0), 0)
    last = np.where(has, m.shape[0] - 1 - m[::-1].argmax(axis=0), 0)
    span = last - first
    for k in range(1, n):
        t = L * k / n
        cuts.append(_cut_at_blank(prof, t, t - L * 0.15, t + L * 0.15, span))
    cuts.append(L)
    segs = []
    for s, e in zip(cuts, cuts[1:]):
        segs.append(im.crop((0, s, W, e)) if mode == "cols" else im.crop((s, 0, e, H)))
    return segs, mode


# ---------------------------------------------------------------- 版面（背景＋方塊）
def build_layout(prs):
    """用空白版面配置當底：米白底＋幾個淡藍色、微旋轉的方塊（bg-squares.css）。"""
    layout = prs.slide_layouts[6]  # 空白
    layout.name = "米白底＋背景方塊"
    bg = layout.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(PAPER)
    # 先畫在暫存投影片上，再把形狀搬進版面配置
    tmp = prs.slides.add_slide(layout)
    squares = [  # x, y, 邊長, 旋轉, 不透明度（系統 --sq-strength .18 × 各方塊 --a）
        (9.05, -0.35, 1.05, 24, 14),   # 頂端列後面：透過玻璃列看得到
        (2.35, -0.22, 0.55, 14, 16),   # 頂端列後面
        (12.35, 1.05, 0.5, 42, 15),
        (12.2, 5.55, 1.55, 18, 11),
        (12.75, 3.55, 0.55, 33, 13),
        (-0.45, 4.95, 1.25, 26, 11),
        (0.2, 6.85, 0.5, 40, 15),
        (5.95, 7.05, 0.75, 12, 11),
        (3.9, 7.12, 0.36, 30, 16),
        (9.4, 7.0, 0.42, 48, 13),
    ]
    for i, (x, y, s, r, a) in enumerate(squares):
        box(tmp, x, y, s, s, fill=ACCENT, alpha=a, radius=0.05, rot=r, name=f"背景方塊{i + 1}")
    tree = layout.shapes._spTree
    for shp in list(tmp.shapes):
        tree.append(copy.deepcopy(shp._element))
    # 刪掉暫存投影片
    sldIdLst = prs.slides._sldIdLst
    rId = sldIdLst[-1].get(qn("r:id"))
    prs.part.drop_rel(rId)
    sldIdLst.remove(sldIdLst[-1])
    return layout


# ---------------------------------------------------------------- 每頁共用
def glass_bar(sl, active=None):
    """頂端清透玻璃列（public-shell.css .masthead__inner）：半透明米白、細邊框、淡陰影、膠囊形。"""
    bx, by, bw, bh = 0.55, 0.22, SW - 1.1, 0.66
    bar = box(sl, bx, by, bw, bh, fill=PAPER, alpha=72, line=INK, line_alpha=14, lw=1.0,
              radius=bh / 2, name="頂端玻璃列")
    shadow(bar, blur=0.3, dist=0.12, alpha=30, color=INK)
    # 頁籤寬度依字數
    widths = [0.34 + 0.27 * len(t) for t, _ in TABS]
    gap = 0.06
    total = sum(widths) + gap * (len(TABS) - 1)
    x = bx + (bw - total) / 2
    for (label, key), w in zip(TABS, widths):
        on = key == active
        th, ty = 0.5, by + (bh - 0.5) / 2
        if on:
            pill = box(sl, x, ty, w, th, fill=INK, radius=th / 2, name=f"頁籤-{label}（目前）")
            text(sl, 0, 0, 0, 0, [[(label, {"color": SHEET, "bold": True})]], size=18,
                 align="c", anchor="m", shape=pill)
        else:
            text(sl, x, ty, w, th, [[(label, {"color": INK_SOFT})]], size=18, align="c", anchor="m",
                 name=f"頁籤-{label}")
        x += w + gap


def title(sl, t, lead=None):
    text(sl, LM, 1.08, CW, 0.85, t, size=44, bold=True, color=INK, anchor="m", name="標題")
    if lead:
        text(sl, LM, 1.98, CW, 0.55, lead, size=24, color=INK_SOFT, name="引言")


def page_no(sl, n):
    text(sl, SW - 1.55, SH - 0.58, 0.95, 0.4, str(n), size=18, color=MUTED, align="r", name="頁碼")


def notes(sl, s):
    sl.notes_slide.notes_text_frame.text = s


# ---------------------------------------------------------------- 各頁
def build():
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    layout = build_layout(prs)
    n = [0]

    def new(active=None):
        sl = prs.slides.add_slide(layout)
        n[0] += 1
        glass_bar(sl, active)
        if n[0] > 1:
            page_no(sl, n[0])
        return sl

    # 首頁（index.html、home-film.css）的元素：藍色資料夾、半透明膠囊引言、綠＋藍兩色大字
    def folder(sl, x, y, w):
        h = w * 0.58
        tab = box(sl, x + w * 0.08, y - h * 0.13, w * 0.42, h * 0.2, fill=HOME_FOLDER_TAB, radius=min(0.04, h * 0.08))
        body = box(sl, x, y, w, h, fill=HOME_FOLDER, radius=min(0.06, h * 0.1))
        shadow(body, blur=0.12 + w * 0.08, dist=0.04 + w * 0.06, alpha=28, color="14285A")
        return body

    def folder_sea(sl, rows, top, bottom, w_back, w_front, aisle_back, aisle_front, span_back=7.0, span_front=7.0):
        """首頁第一幕：一排排資料夾往後縮小、往遠處收窄，中間留走道。span＝從中線往外排到多遠。"""
        for r in range(rows):
            t = r / (rows - 1) if rows > 1 else 1
            w = w_back + (w_front - w_back) * t
            y = top + (bottom - top) * (t ** 1.25)
            gap = w * 0.28
            aisle = aisle_back + (aisle_front - aisle_back) * t
            span = span_back + (span_front - span_back) * t
            for side in (-1, 1):
                k = 0
                while True:
                    if side < 0:
                        x = SW / 2 - aisle / 2 - (k + 1) * w - k * gap
                    else:
                        x = SW / 2 + aisle / 2 + k * (w + gap)
                    far = (SW / 2 - x) if side < 0 else (x + w - SW / 2)
                    if far > span or x > SW - w * 0.35 or x < -w * 0.65:
                        break
                    folder(sl, x, y, w)
                    k += 1

    def pill(sl, cy, s, size=24, w=None):
        w = w or (0.7 + 0.36 * len(s) * size / 24)
        p = box(sl, SW / 2 - w / 2, cy - 0.33, w, 0.66, fill=PAPER, alpha=93, line=INK, line_alpha=10,
                radius=0.33)
        text(sl, 0, 0, 0, 0, [[(s, {"color": INK_SOFT})]], size=size, align="c", anchor="m", shape=p)

    def two_tone(sl, y, h, a, b, size):
        size = min(size, int(11.8 * 72 / len(a + b)))  # 一行放得下：中文字寬約等於字級
        text(sl, 0.4, y, SW - 0.8, h, [[(a, {"color": HOME_GREEN}), (b, {"color": HOME_BLUE})]],
             size=size, bold=True, align="c", anchor="m", name="大字標題")

    def divider(active, kicker, a, b, say):
        """章節分隔頁：一幕一句大字、留白多（像首頁每一幕）。"""
        sl = new(active)
        folder_sea(sl, rows=2, top=5.6, bottom=6.4, w_back=0.5, w_front=0.8, aisle_back=2.0, aisle_front=3.0,
                   span_back=4.2, span_front=6.9)
        pill(sl, 2.35, kicker)
        two_tone(sl, 2.95, 1.6, a, b, 60)
        notes(sl, f"【轉場｜約 5 秒】\n{say}")
        return sl

    def fig_slide(active, ttl, fname, crop_x=None, crop_y=None, say="", cuts=None, drop_title=False, lead=None):
        """正式圖一頁一張：標題寫圖名，圖放到最大。圖太長或太扁時，只在空白處切成 2～3 段並排或上下排，
        讓字放大；圖的內容不改。頁尾標圖檔名，之後換 11-30 版圖時好找。
        cuts＝手動指定切在第幾成的寬度（扁的流程圖用，切在箭頭上）；drop_title＝拿掉圖左上角的圖名（已寫在頁標題）。"""
        sl = new(active)
        title(sl, ttl, lead)
        fy, fh = (2.65, 4.2) if lead else (FIG_Y, FIG_H)
        im = Image.open(os.path.join(IMG_DIR, fname)).convert("RGB")
        W, H = im.size
        top = 0
        if drop_title:  # 圖名在左上角 5%～40% 寬、上方 10% 高；從圖名下緣切
            a = np.asarray(im.convert("L"))[: int(H * 0.1), int(W * 0.05): int(W * 0.25)] < 160
            rows = np.where(a.sum(axis=1) > 0)[0]
            if len(rows):
                top = (rows.max() + 10) / H
        if crop_x or crop_y or top:
            cx = crop_x or (0, 1); cy = crop_y or (top, 1)
            im = im.crop((int(W * cx[0]), int(H * cy[0]), int(W * cx[1]), int(H * cy[1])))
        if cuts:
            Wc, Hc = im.size
            xs = [0] + [int(Wc * c) for c in cuts] + [Wc]
            segs, mode = [im.crop((s, 0, e, Hc)) for s, e in zip(xs, xs[1:])], "rows"
        else:
            segs, mode = split_figure(im, FIG_W, fh, FIG_GAP)
        if mode == "cols":
            scale = min(fh / max(s.size[1] for s in segs),
                        (FIG_W - FIG_GAP * (len(segs) - 1)) / sum(s.size[0] for s in segs))
            tot_w = sum(s.size[0] for s in segs) * scale + FIG_GAP * (len(segs) - 1)
            x = LM + (FIG_W - tot_w) / 2
            for s in segs:
                w, h = s.size[0] * scale, s.size[1] * scale
                _put(sl, s, x, fy, w, h)
                x += w + FIG_GAP
        else:
            scale = min(FIG_W / max(s.size[0] for s in segs),
                        (fh - FIG_GAP * (len(segs) - 1)) / sum(s.size[1] for s in segs))
            tot_h = sum(s.size[1] for s in segs) * scale + FIG_GAP * (len(segs) - 1)
            y = fy + (fh - tot_h) / 2
            for s in segs:
                w, h = s.size[0] * scale, s.size[1] * scale
                _put(sl, s, LM + (FIG_W - w) / 2, y, w, h)
                y += h + FIG_GAP
        text(sl, LM, SH - 0.58, 9.0, 0.4, f"圖檔：docs/images/{fname}", size=18, color=MUTED, name="圖檔名")
        notes(sl, say + f"\n※ 圖檔：docs/images/{fname}")
        return sl

    def _put(sl, seg, x, y, w, h):
        card(sl, x - 0.08, y - 0.08, w + 0.16, h + 0.16, fill="FFFFFF", radius=0.08, shade=True)
        buf = io.BytesIO()
        seg.save(buf, format="PNG")
        buf.seek(0)
        sl.shapes.add_picture(buf, Inches(x), Inches(y), Inches(w), Inches(h))

    # 1 封面 ---------------------------------------------------------
    sl = new()
    folder_sea(sl, rows=5, top=1.3, bottom=3.5, w_back=0.36, w_front=1.0, aisle_back=0.5, aisle_front=2.0,
               span_back=2.6, span_front=6.9)
    pill(sl, 1.95, "把五年，拼成下一站。", size=26)
    two_tone(sl, 4.4, 1.2, "資管科", "智慧學習歷程系統", 66)
    text(sl, 0.4, 5.62, SW - 0.8, 0.5, "111534105 田心于　111534107 張馨羽　111534124 林承諺",
         size=24, color=INK, align="c")
    text(sl, 0.4, 6.17, SW - 0.8, 0.5, "指導老師　李栢松 老師　｜　康寧大學 資訊管理科　115 學年度專題審核",
         size=24, color=INK_SOFT, align="c")
    notes(sl, "【田心于｜約 15 秒】\n各位老師好，我們是資管科專題組，題目是「資管科智慧學習歷程系統」，指導老師是李栢松老師。"
              "我們想做的事很簡單：幫五專生把五年累積的資料，整理成考二技、找實習用得上的東西。")

    # 2 目錄 ---------------------------------------------------------
    sl = new()
    title(sl, "報告內容")
    items = ["期中建議與改善", "開發動機與差異", "系統特色", "五種使用者", "功能與目前狀態", "架構與流程",
             "資料庫", "系統展示", "資安與個資保護", "分工與時程", "未來展望", "謝謝與問答"]
    tw, th, gx, gy = 3.73, 0.92, 0.32, 0.25
    for i, it in enumerate(items):
        r, col = divmod(i, 3)
        x = LM + col * (tw + gx); y = 2.2 + r * (th + gy)
        card(sl, x, y, tw, th, radius=0.14, shade=False)
        box(sl, x + 0.28, y + th / 2 - 0.15, 0.3, 0.3, fill=YEAR[i % 5], radius=0.05, rot=12)
        text(sl, x + 0.8, y, tw - 0.9, th, it, size=28, anchor="m",
             bold=(it == "系統展示"), color=(ACCENT if it == "系統展示" else INK))
    notes(sl, "【田心于｜約 15 秒】\n今天依序報告：期中建議改了什麼、我們和既有做法差在哪、做了哪些功能，"
              "最後用大約四分半鐘走一次完整的系統流程。")

    # 3-4 期中建議與改善 ------------------------------------------------
    def advice(sl, rows):
        y = 3.05
        text(sl, LM + 0.35, y - 0.5, 4.6, 0.45, "老師的建議", size=24, color=MUTED, bold=True)
        text(sl, LM + 5.75, y - 0.5, 4.6, 0.45, "我們的改法", size=24, color=MUTED, bold=True)
        for a, b, st in rows:
            card(sl, LM, y, CW, 1.15)
            text(sl, LM + 0.35, y, 4.75, 1.15, a, size=28, anchor="m")
            arrow(sl, LM + 5.05, y + 0.575, LM + 5.55, y + 0.575, color=ACCENT, w=3)
            text(sl, LM + 5.75, y, 4.45, 1.15, b, size=28, bold=True, color=ACCENT, anchor="m")
            chip = box(sl, LM + CW - 1.45, y + 0.33, 1.2, 0.5, fill=OK_SOFT, radius=0.25)
            text(sl, 0, 0, 0, 0, [[(st, {"color": "145C51", "bold": True})]], size=20, align="c", anchor="m",
                 shape=chip)
            y += 1.3

    sl = new("期中建議")
    title(sl, "期中建議與改善（一）", "指導老師 11-26、11-27 試用後的建議")
    advice(sl, [("目標校系和備審分開", "拆成兩頁，可連續加入", "待上線"),
                ("新增經歷要有範本", "提供常用範本", "待上線"),
                ("下載時要看得出在跑", "顯示「正在準備」", "待上線")])
    notes(sl, "【田心于｜約 25 秒】\n指導老師 11 月 26、27 日試用後給了建議：目標校系和備審資料拆成兩頁、可以連續加；新增經歷有常用範本；下載備審時畫面看得出正在準備。\n※ 「待上線」：六項已在 11-29 合進總分支 claude/p1130-all 並在測試站驗收；上展示站後改成「已完成」。若有學校正式的期中審查意見，換成那份。")

    sl = new("期中建議")
    title(sl, "期中建議與改善（二）", "指導老師 11-26、11-27 試用後的建議")
    advice(sl, [("老師端要看出是哪位學生", "標出姓名與學號", "待上線"),
                ("延畢生要有人確認", "標示延畢，主任代確認", "待上線"),
                ("審查時要找得到程式", "顯示畫面對應的程式", "待上線")])
    notes(sl, "【田心于｜約 25 秒】\n另外三項：老師端標出學生姓名和學號；延畢生會標示，由科主任代替導師確認；管理員可以顯示畫面對應的程式位置，審查時要現場修改也找得到。\n※ 上展示站前不要說「現在網站上就有」。")

    divider("動機", "第一部分　為什麼要做", "散落的每一件事，", "都能成為出發的線索。",
            "接下來說我們為什麼要做、和既有做法差在哪。（句子取自系統首頁）")

    # 5 開發動機 -------------------------------------------------------
    sl = new("動機")
    title(sl, "開發動機：我們自己就是使用者", "五年會累積成績、證照、競賽、實習、專題，多數人到升學前才開始找")
    pains = [("新生", "不知道五年\n先做什麼", YEAR[0]), ("升學", "考二技要自己\n翻大量簡章", YEAR[2]),
             ("導師", "很難確認自傳\n和證據一致", YEAR[1])]
    cw = (CW - 2 * 0.35) / 3
    for i, (k, v, col) in enumerate(pains):
        x = LM + i * (cw + 0.35)
        card(sl, x, 2.85, cw, 3.65)
        box(sl, x + 0.45, 3.25, 0.62, 0.62, fill=col, radius=0.08, rot=10)
        text(sl, x + 0.45, 4.05, cw - 0.8, 0.7, k, size=36, bold=True, color=col)
        text(sl, x + 0.45, 4.8, cw - 0.8, 1.4, v, size=28, spacing=1.15)
    notes(sl, "【田心于｜約 30 秒】\n我們自己就是使用者。五年會累積成績、證照、競賽、實習、專題，多數人到升學前才開始找資料。三個困擾：新生不知道先做什麼；考二技要自己翻大量簡章；導師很難確認自傳和證據一致。")

    # 6 和教育部差在哪 ---------------------------------------------------
    sl = new("動機")
    title(sl, "和教育部學習歷程檔案差在哪")
    cols = [2.35, 4.6, 4.88]
    x0 = LM; y0 = 2.05
    heads = ["", "教育部學習歷程檔案", "我們的系統"]
    rows = [("重點", "留存、認證、上傳中央", "從整理資料到產出備審"),
            ("起點", "自己勾選要上傳的", "先選目標，告訴你缺什麼"),
            ("確認", "教師認證課程成果", "證據編號＋送審快照")]
    card(sl, x0 + cols[0] + cols[1], y0, cols[2], 0.8 + 3 * 1.08, fill=ACCENT_SOFT, line=ACCENT, shade=False)
    x = x0
    for j, h in enumerate(heads):
        text(sl, x + 0.25, y0, cols[j] - 0.3, 0.8, h, size=28, bold=True,
             color=(ACCENT if j == 2 else INK_SOFT), anchor="m")
        x += cols[j]
    for i, r in enumerate(rows):
        y = y0 + 0.8 + i * 1.08
        sep = box(sl, x0, y, CW, 0.02, fill=LINE)
        x = x0
        for j, v in enumerate(r):
            text(sl, x + 0.25, y, cols[j] - 0.3, 1.08, v, size=28, anchor="m",
                 bold=(j != 1), color=(MUTED if j == 0 else (ACCENT if j == 2 else INK)))
            x += cols[j]
    text(sl, LM, 6.4, CW, 0.5, "我們不取代教育部系統；正式報名仍走招生單位的系統。", size=24, color=INK_SOFT)
    notes(sl, "【田心于｜約 40 秒】\n教育部學習歷程檔案的重點是留存、認證、勾選上傳到中央資料庫。我們做的是五專生從整理資料到產出備審的工具：先選目標校系，系統照簡章告訴你缺什麼，整理好再送導師確認。確認過的資料有出處，導師看的是送審當下的快照。我們不取代教育部系統，正式報名仍走招生單位的系統。")

    # 7 和學長姊專題差在哪 -------------------------------------------------
    sl = new("動機")
    title(sl, "延續學長姊的方向", "114 學年度「升學競賽全方位資源網」期中審查建議，我們接著做")
    rows = [("依配分比對適合的科系", "照簡章配分算準備度"),
            ("依資料產生備審初稿", "用確認過的資料寫自傳"),
            ("導師不要一個一個看", "工作台列出等你確認的")]
    text(sl, LM + 0.35, 2.68, 5.0, 0.45, "當時的審查建議", size=24, bold=True, color=MUTED)
    text(sl, LM + 6.55, 2.68, 5.0, 0.45, "我們的做法", size=24, bold=True, color=MUTED)
    y = 3.18
    for a, b in rows:
        card(sl, LM, y, 5.6, 1.0, shade=False, fill=PAPER_DEEP, line=LINE)
        text(sl, LM + 0.35, y, 5.1, 1.0, a, size=28, anchor="m", color=INK_SOFT)
        arrow(sl, LM + 5.7, y + 0.5, LM + 6.1, y + 0.5, color=ACCENT, w=3)
        card(sl, LM + 6.2, y, CW - 6.2, 1.0)
        text(sl, LM + 6.55, y, CW - 6.8, 1.0, b, size=28, bold=True, color=ACCENT, anchor="m")
        y += 1.2
    notes(sl, "【田心于｜約 25 秒】\n114 學年度學長姊的「升學競賽全方位資源網」和我們方向最接近。它的期中審查建議有三點，我們延續下去：照簡章配分算準備度、用確認過的資料寫自傳、導師工作台列出等你確認的。\n※ 用詞要尊重學長姊：是「延續」，不是「比較好」。")

    # 8 系統特色（依系統規格設計書 v2 第 38、44、69、93 行） ---------------
    sl = new("特色")
    title(sl, "系統特色", "依系統規格設計書 v2")
    feats = [("Evidence 證據", "確認過的資料\n保留出處，\n自傳可以引用", ACCENT),
             ("送審快照", "送審當下\n固定一份版本，\n修改不改舊快照", OK),
             ("人工確認", "OCR、AI 只做\n擷取與建議，\n人工確認才算數", YEAR[4])]
    cw = (CW - 2 * 0.35) / 3
    for i, (k, v, col) in enumerate(feats):
        x = LM + i * (cw + 0.35)
        card(sl, x, 2.75, cw, 3.95)
        box(sl, x + 0.42, 3.1, 0.55, 0.55, fill=col, radius=0.08, rot=10)
        text(sl, x + 0.42, 3.8, cw - 0.6, 0.75, k, size=34, bold=True, color=col)
        text(sl, x + 0.42, 4.6, cw - 0.6, 2.0, v, size=28, spacing=1.2)
    notes(sl, "【田心于｜約 25 秒】\n規格書寫的系統特色是五年學習歷程、OCR 與結構化資料、Evidence、自傳草稿、缺件規則和導師確認。三個機制：Evidence 保留出處；送審快照固定送審當下的版本；OCR、AI 只做擷取與建議，人工確認才算數。\n※ 出處：docs/01_正式規格/資管科智慧學習歷程系統-系統規格設計書-開發閱讀版_v2.md 第 38、44、69、93 行。")

    divider("角色", "第二部分　做了什麼", "每一件事，", "都是一塊拼圖。",
            "接下來說誰會用、做了哪些功能、系統怎麼組起來。（句子取自系統首頁）")

    # 9 五種使用者（用語依功能架構總圖 D-23） -------------------------------
    sl = new("角色")
    title(sl, "五種使用者", "用語依功能架構總圖（D-23，11-30 版）")
    roles = [("學生", "目標校系\n準備度\n送導師確認", YEAR[0]), ("班導師", "誰要關心\n段落註解\n確認或退回", OK),
             ("科助", "表單建立\n轉科核對\n抵免確認", YEAR[2]), ("科主任", "核准上架\n指派導師\n全年級唯讀", YEAR[3]),
             ("管理者", "帳號身分組\n批次新增\n校系規則", YEAR[4])]
    gap = 0.22
    cw = (CW - 4 * gap) / 5
    for i, (k, v, col) in enumerate(roles):
        x = LM + i * (cw + gap)
        card(sl, x, 2.75, cw, 3.95)
        box(sl, x + cw / 2 - 0.35, 3.05, 0.7, 0.7, fill=col, radius=0.1, rot=8)
        text(sl, x, 3.9, cw, 0.65, k, size=32, bold=True, color=col, align="c")
        text(sl, x + 0.05, 4.6, cw - 0.1, 2.0, v, size=28, align="c", spacing=1.15)
    notes(sl, "【張馨羽｜約 28 秒】\n使用者有五種，用語照功能架構總圖。學生選目標、整理資料、送導師確認；班導師看誰要關心、留段落註解、確認或退回；科助管表單、核對轉科與抵免，看不到自傳；科主任核准上架、指派導師、全年級唯讀；管理者管帳號、批次新增與規則。")

    # 使用者案例圖（D-01 11-30 版，一個角色一頁） --------------------------
    usecases = [("學生", "D-01-use-case-student_2026-11-30.png"), ("班導師", "D-01-use-case-teacher_2026-11-30.png"),
                ("科主任", "D-01-use-case-staff-chief_2026-11-30.png"), ("科助", "D-01-use-case-staff-assistant_2026-11-30.png"),
                ("系統管理者", "D-01-use-case-admin_2026-11-30.png")]
    for role, f in usecases:
        fig_slide("角色", f"使用者案例圖：{role}", f,
                  say=f"【張馨羽｜約 6 秒】\n這是{role}的使用者案例圖，列出{role}在系統裡能做的事。")

    # 權限矩陣（D-35 11-30 版） ---------------------------------------------
    fig_slide("角色", "權限矩陣", "D-35-permission-matrix_2026-11-30.png",
              say="【張馨羽｜約 15 秒】\n權限矩陣：每種使用者能看、能改什麼。科助看不到自傳和實習履歷；"
                  "科主任全年級唯讀，延畢生送審由科主任代替導師確認；顯示程式位置只有管理員。")

    # 10 功能需求與目前狀態 ----------------------------------------------
    sl = new("功能")
    title(sl, "功能需求與目前狀態", "先訪談使用者 → 需求分析 → 和指導老師確認調整；共 36 項")
    stats = [("29", "完成", OK, OK_SOFT), ("6", "部分完成", WARN, WARN_SOFT), ("1", "未完成", DANGER, DANGER_SOFT)]
    cw = 2.45
    for i, (num, lab, col, soft) in enumerate(stats):
        x = LM + i * (cw + 0.3)
        card(sl, x, 2.75, cw, 2.75, fill=soft, line=col)
        text(sl, x, 2.95, cw, 1.4, num, size=80, bold=True, color=col, align="c", anchor="m")
        text(sl, x, 4.45, cw, 0.6, lab, size=28, bold=True, color=INK, align="c")
    x = LM + 3 * (cw + 0.3) + 0.1
    w = CW - (x - LM)
    card(sl, x, 2.75, w, 2.75)
    text(sl, x + 0.35, 2.95, w - 0.6, 0.5, "完成度", size=24, color=MUTED, bold=True)
    text(sl, x + 0.35, 3.5, w - 0.6, 0.9, "待重算", size=48, bold=True, color=ACCENT)
    text(sl, x + 0.35, 4.5, w - 0.6, 0.9, "部分完成算一半", size=24, color=INK_SOFT)
    text(sl, LM, 5.8, CW, 1.0, ["未完成：套用各校指定備審格式。", "正式 MySQL、學校伺服器屬環境驗收，另外列。"],
         size=24, color=INK_SOFT)
    notes(sl, "【張馨羽｜約 30 秒】\n功能清單 36 項：29 項完成、6 項部分完成、1 項未完成。沒完成的是套用各校指定格式；部分完成的多半卡在學校帳號或政策，例如 Google 實機驗收、資料保存期限。正式 MySQL 和學校伺服器屬環境驗收，另外列。\n※ 完成度「待重算」，不要直接講 89%。※ 導師、科主任、科助、管理員的訪談紀錄填完才可以說「訪談過」。")

    # 架構圖（正式圖；D-05 沒有 11-30 版，沿用 11-19 版） ----------------------
    fig_slide("架構", "系統架構圖", "D-05-system-architecture_2026-11-19.png",
              say="【林承諺｜約 14 秒】\n系統架構：瀏覽器進來，Flask 後端處理權限與規則，資料在 MySQL 8.0；"
                  "OCR 在本機跑，學生確認後去識別化才送 Gemini（選用）。開發工具是 Antigravity IDE 和 Git。")
    fig_slide("架構", "功能架構總圖", "D-23-function-architecture_2026-11-30.png",
              say="【林承諺｜約 10 秒】\n功能架構總圖：學生、班導師、科助、科主任、系統管理者，加上資料整理與推薦，共六塊。"
                  "各角色的細圖放在附錄。")

    # 流程圖（正式圖 11-30 版） ------------------------------------------------
    fig_slide("流程", "系統總流程圖", "D-47-總流程_2026-11-30.png",
              say="【林承諺｜約 15 秒】\n總流程：管理員準備帳號與規則、科辦更新表單；學生用學校 Google 登入，上傳資料核對後確認，選目標校系看準備度；"
                  "選好目標後整理備審，送導師確認或下載。延畢生由科主任代替導師確認；各校格式範本尚未完成。")
    flows = [("學生流程圖（一）", "D-48-學生1_2026-11-30.png"), ("學生流程圖（二）", "D-48-學生2_2026-11-30.png"),
             ("導師流程圖（一）", "D-49-導師1_2026-11-30.png"), ("導師流程圖（二）", "D-49-導師2_2026-11-30.png"),
             ("科主任流程圖", "D-50-科主任_2026-11-30.png"), ("科助流程圖", "D-50-科助_2026-11-30.png"),
             ("管理員流程圖（一）", "D-51-管理員1_2026-11-30.png"), ("管理員流程圖（二）", "D-51-管理員2_2026-11-30.png")]
    for t, f in flows:
        fig_slide("流程", t, f, say=f"【林承諺｜約 4 秒】\n{t}，等一下系統展示會走到，這裡翻過即可。")

    # 13 資料庫：6 群 ---------------------------------------------------
    sl = new("資料庫")
    title(sl, "資料庫：77 張表，分成 6 群", "125 條外來鍵；送審版本、修改紀錄、操作紀錄完整保留")
    groups = [("帳號、權限與系統", 17), ("文件與學習資料", 15), ("校系、目標與自傳", 13),
              ("成果送審與專題", 13), ("課程與畢業門檻", 12), ("公開資料與表單", 7)]
    tw, th = (CW - 2 * 0.3) / 3, 1.75
    for i, (g, c_) in enumerate(groups):
        r, col = divmod(i, 3)
        x = LM + col * (tw + 0.3); y = 2.75 + r * (th + 0.3)
        card(sl, x, y, tw, th)
        text(sl, x + 0.35, y + 0.12, tw - 0.5, 0.95,
             [[(str(c_), {"size": 54, "bold": True, "color": YEAR[i % 5]}), (" 張", {"size": 24, "color": MUTED})]],
             anchor="m")
        text(sl, x + 0.35, y + 1.05, tw - 0.5, 0.6, g, size=28, bold=True)
    notes(sl, "【張馨羽｜約 15 秒】\n資料庫共 77 張表、125 條外來鍵，依功能分成 6 群：帳號權限、上傳文件與學習資料、校系簡章與自傳、成果送審、課程與畢業門檻、公開資料來源。"
              "送審版本、修改紀錄和操作紀錄完整保留，不提供實體刪除。\n※ 數字來源：docs/01_正式規格/正式報告書/資料庫設計說明_2026-11-30.md（基準 5005d863）。")

    # 15-29 系統展示 ----------------------------------------------------
    demos = [
        ("訪客", "登入與個資告知", "學生用學校 Google 登入，登入前先看到個資告知", "/login", YEAR[4],
         "實際使用是學校 Google 登入，學號第 4～6 碼 534 是資管科，自動建帳號；展示用示範帳號。指出「登入即表示你已閱讀個人資料蒐集告知」。"),
        ("學生", "五年首頁", "依年級提示現在該做什麼", "/student/dashboard", ACCENT,
         "我們用測試學生王小明（專三）。首頁依年級告訴他現在該做什麼。"),
        ("學生", "目標校系", "先選目標，系統才知道要準備什麼", "/student/targets", ACCENT,
         "先有目標才知道要準備什麼；專五前只選目標，五上才排志願。（拆頁、連續加入：已在總分支驗收，上展示站後才現場操作）"),
        ("學生", "上傳成績單", "紙本成績單拍照或掃描上傳，在本機辨識", "/student/learning-profile", ACCENT,
         "學校沒有電子成績單：要到行政大樓 2 樓教務處前的學生繳費機列印紙本成績單，拍照或掃描成 PDF 上傳。辨識在本機跑，等待時可以先去做別的事。"),
        ("學生", "確認辨識結果", "沒按確認之前，不會算進任何地方", "/student/learning-profile/documents/<文件編號>/review", ACCENT,
         "看「讀到幾門課、有幾門要請你看一下」，補一格再確認。注意：不得投影含真實姓名學號的原圖。"),
        ("學生", "準備度", "照簡章評分項目算，不是錄取機率", "/student/targets/<校系編號>（缺件比對）", ACCENT,
         "選了校系起點是基本分 20，其餘 80 分照簡章評分項目與配分分配；這是準備程度，不是錄取機率。（基本分算法：已在總分支驗收，上展示站後才現場操作）"),
        ("學生", "畢業門檻", "照學校科目表，列出還缺什麼", "/student/graduation-check", ACCENT,
         "畢業門檻照學校科目表檢查還缺哪些學分、證照、必選修科目。（大積木畫面：已在總分支驗收，上展示站後再截圖）"),
        ("學生", "自傳（A4 版面）", "段落標出引用哪一筆資料", "/student/autobiography", ACCENT,
         "自傳是專五的功能，換一位專五測試學生張小華。完整 A4 版面，找不到根據的句子會提醒。"),
        ("學生", "送給導師", "送出的版本固定，之後再改另存新版", "/student/targets/<校系編號>（送導師確認）", ACCENT,
         "送出的版本固定下來，就是送審快照。"),
        ("導師", "工作台", "一進來就知道今天要處理幾件", "/teacher/dashboard", OK,
         "換導師帳號。導師端以效率為主，直接列出等你確認的和要關心的學生；導師只看得到指派的班級。"),
        ("導師", "確認送審版本", "看快照、留言，確認或退回", "/teacher/students/<學生編號>/autobiography/<版本>/edit", OK,
         "導師看的是送出那一刻的版本，可以留言、確認或退回。"),
        ("學生", "下載備審", "導師確認後，下載備審 Word", "/student/targets/<校系編號>/package.docx", ACCENT,
         "回到學生，看到已確認，下載備審 Word。這就是從選目標到產出備審資料的完整一條流程。"),
        ("科主任", "全年級總覽", "看全年級進度，可匯出 Excel", "/grade-overview", YEAR[3],
         "科主任看得到全年級的備審和自傳進度，可以匯出 Excel。"),
        ("科助", "電子獎狀", "科助建立，科主任核准才生效", "/staff/certificates", YEAR[2],
         "科助負責處理、科主任負責核准。電子獎狀由科助建立，主任核准；管理員可關閉這個功能。"),
        ("管理員", "招生資料巡查", "定期巡查，管理員核准才生效", "/admin/agent", YEAR[4],
         "校系招生資料由系統定期巡查，預設每半年，可改每季或每年；抓到的更新要管理員核准才生效。學校希望多久一次待確認。"),
    ]
    divider("展示", "第三部分　系統展示", "五年，", "一鍵打包成備審資料。",
            "我們走剛才那一條完整大流程，畫面上都是測試資料。（句子取自系統首頁）")
    shots = load_shots()
    for role, page, line, url, col, say in demos:
        sl = new("展示")
        title(sl, f"{role}：{page}")
        text(sl, LM, 1.98, CW, 0.6, line, size=28, color=INK_SOFT, name="一句說明")
        rec = shots.get(n[0])
        if rec:
            gx_, gy_ = place_shot(sl, rec)
        else:
            gx_, gy_, gw_, gh_ = LM, 2.8, CW, 4.0
            g = box(sl, gx_, gy_, gw_, gh_, fill="E2DED6", line="8A8F98", lw=1.5, radius=0.14, dash=True,
                    name="系統畫面（待截圖）")
            why = SHOT_PENDING.get(page, "")
            text(sl, gx_, gy_ + 1.1, gw_, 0.8, "系統畫面（待截圖）", size=36, bold=True, color=MUTED, align="c")
            text(sl, gx_, gy_ + 1.95, gw_, 0.55, url, size=24, color=MUTED, align="c")
            if why:
                text(sl, gx_, gy_ + 2.55, gw_, 0.55, why, size=24, color=MUTED, align="c")
        cw_ = 0.45 + 0.36 * len(role)  # 角色標籤放在標題列右邊，不蓋到畫面
        chip = box(sl, LM + CW - cw_, 1.23, cw_, 0.55, fill=col, radius=0.27)
        text(sl, 0, 0, 0, 0, [[(role, {"color": SHEET, "bold": True})]], size=22, align="c", anchor="m", shape=chip)
        notes(sl, f"【系統展示｜約 18 秒｜一人操作、一人講】\n{say}\n"
                  f"※ 截圖網址：{url}。現場操作出狀況就停在這頁講。開頭第一頁先說：「我們走剛才那一條完整大流程，畫面上都是測試資料。」")

    divider("資安", "第四部分　安全、分工與展望", "AI 只當輔助，", "人確認才算數。",
            "最後說資料怎麼保護、我們怎麼分工、還有什麼沒做到。")

    # 30 資安與 AI 個資保護 ----------------------------------------------
    sl = new("資安")
    title(sl, "資安與 AI 個資保護")
    sec = [("後端檢查權限", "登入、角色\n資料歸屬都檢查", ACCENT),
           ("送 AI 前遮蔽", "遮蔽姓名、學號\n缺曠不送外部", OK),
           ("紀錄完整保留", "操作、登入紀錄\n雙重驗證", YEAR[4])]
    cw = (CW - 2 * 0.35) / 3
    for i, (k, v, col) in enumerate(sec):
        x = LM + i * (cw + 0.35)
        card(sl, x, 2.3, cw, 3.85)
        box(sl, x + 0.42, 2.7, 0.55, 0.55, fill=col, radius=0.08, rot=10)
        text(sl, x + 0.42, 3.45, cw - 0.7, 0.75, k, size=32, bold=True, color=col)
        text(sl, x + 0.42, 4.3, cw - 0.6, 1.7, v, size=28, spacing=1.2)
    text(sl, LM, 6.4, CW, 0.5, "成績單在本機辨識；AI 結果都要人工確認才生效。", size=24, color=INK_SOFT)
    notes(sl, "【田心于｜約 25 秒】\n權限在後端檢查：登入、角色、資料歸屬都要過。外送 AI 前遮蔽姓名、學號、電話、地址，缺曠不外送，成績單在本機辨識。操作與登入紀錄完整保留，另有雙重驗證和登入防猜。")

    # 31 分工 ----------------------------------------------------------
    sl = new("分工")
    title(sl, "分工")
    mem = [("田", "田心于", "111534105", "需求分析\n學生端介面\n簡報與展示", YEAR[0]),
           ("張", "張馨羽", "111534107", "資料庫設計\n後端與權限\n招生規則", OK),
           ("林", "林承諺", "111534124", "AI 模組\n文件辨識\n系統測試", YEAR[4])]
    cw = (CW - 2 * 0.35) / 3
    for i, (ini, nm, sid, duty, col) in enumerate(mem):
        x = LM + i * (cw + 0.35)
        card(sl, x, 2.2, cw, 3.95)
        o = box(sl, x + 0.42, 2.55, 0.95, 0.95, fill=col, shape=MSO_SHAPE.OVAL)
        text(sl, 0, 0, 0, 0, [[(ini, {"color": SHEET, "bold": True})]], size=34, align="c", anchor="m", shape=o)
        text(sl, x + 1.6, 2.55, cw - 1.8, 0.6, nm, size=32, bold=True)
        text(sl, x + 1.6, 3.12, cw - 1.8, 0.45, sid, size=24, color=MUTED)
        text(sl, x + 0.42, 3.8, cw - 0.6, 2.2, duty, size=28, spacing=1.2)
    text(sl, LM, 6.4, CW, 0.5, "全體：架構討論、功能整合、使用者測試、成果展示", size=24, color=INK_SOFT)
    notes(sl, "【田心于｜約 20 秒】\n這是工作分配，實際完成項目以開發與測試紀錄為準。三個人都要能從頭講到尾。\n※ 分工內容沿用 11-29 版簡報第 59 頁；組員確認後再改。")

    # 32 時程 ----------------------------------------------------------
    sl = new("分工")
    title(sl, "開發時程")
    ms = [("10-16", "V2 規格\n決議"), ("10-28", "本機 OCR\n主線串接"), ("11-04", "投影片\n給老師"),
          ("11-16", "備審打包\n畢業門檻"), ("11-26", "送審進度\n自動巡檢"), ("12-03", "專題審核")]
    y = 3.75
    box(sl, LM + 0.5, y - 0.03, CW - 1.0, 0.06, fill=LINE)
    step = (CW - 1.0) / (len(ms) - 1)
    for i, (d, lab) in enumerate(ms):
        cx = LM + 0.5 + i * step
        last = i == len(ms) - 1
        col = DANGER if last else YEAR[i % 5]
        box(sl, cx - 0.2, y - 0.2, 0.4, 0.4, fill=col, radius=0.06, rot=45)
        text(sl, cx - 1.0, y - 1.3, 2.0, 0.6, d, size=30, bold=True, color=col, align="c")
        text(sl, cx - 1.0, y + 0.45, 2.0, 1.3, lab, size=24, align="c", spacing=1.15)
    text(sl, LM, 6.2, CW, 0.5, "審核日可能提前到 12-02（待確認）", size=24, color=INK_SOFT)
    notes(sl, "【田心于｜約 15 秒】\n10 月中決議規格、10 月底本機 OCR 串接、11 月 4 日交投影片、11 月中備審打包與畢業門檻、11 月底送審進度與自動巡檢，12 月初審核。")

    # 33 未來展望 ------------------------------------------------------
    sl = new("展望")
    title(sl, "未來展望：還沒做到的，照實說")
    fut = [("套用各校指定備審格式", "唯一未完成的功能"),
           ("學校環境實機驗收", "Google、MySQL、伺服器"),
           ("讓真實學生長期使用", "辨識率評估、保存期限")]
    y = 2.3
    for i, (k, v) in enumerate(fut):
        card(sl, LM, y, CW, 1.25)
        box(sl, LM + 0.4, y + 0.42, 0.4, 0.4, fill=YEAR[i * 2 % 5], radius=0.06, rot=12)
        text(sl, LM + 1.1, y, 5.6, 1.25, k, size=30, bold=True, anchor="m")
        text(sl, LM + 6.7, y, CW - 6.95, 1.25, v, size=28, color=INK_SOFT, anchor="m")
        y += 1.45
    notes(sl, "【田心于｜約 25 秒】\n主要流程已經完成：選目標、整理資料、寫自傳到導師確認。還沒做到的照實說：各校指定格式套用、正式 MySQL 與學校伺服器驗收、OCR 辨識率評估、資料保存期限待學校決定。")

    # 34 謝謝 ----------------------------------------------------------
    sl = new("展望")
    folder_sea(sl, rows=2, top=5.6, bottom=6.4, w_back=0.5, w_front=0.8, aisle_back=2.0, aisle_front=3.0,
               span_back=4.2, span_front=6.9)
    pill(sl, 1.75, "從今天開始，拼你的下一站。")
    two_tone(sl, 2.3, 1.5, "謝謝聆聽，", "敬請指導。", 72)
    text(sl, 0.4, 4.0, SW - 0.8, 0.55, "111534105 田心于　111534107 張馨羽　111534124 林承諺", size=26,
         color=INK_SOFT, align="c")
    text(sl, 0.4, 4.6, SW - 0.8, 0.55, "指導老師　李栢松 老師", size=26, color=INK_SOFT, align="c")
    notes(sl, "【田心于｜約 10 秒】\n以上是我們的報告，敬請指導。\n※ 被問到時翻預想問答（docs/08_簡報/預想問答_2026-11-30.md）。")

    # 附錄（被問到再開，不計入報告時間） --------------------------------------
    def erd_slide():
        sl = new(None)
        title(sl, "附錄｜ERD 圖一：帳號、權限與系統")
        text(sl, LM, 2.3, 3.6, 3.6, ["以「使用者帳號」", "為中心，連到", "17 張表、21 條關係"],
             size=28, spacing=1.25)
        text(sl, LM, 5.0, 3.6, 1.2, "完整六張分圖在報告書第三章", size=24, color=INK_SOFT, spacing=1.15)
        # 裁切 users 一帶，放大到看得清楚
        img_w = CW - 3.85
        L, T, R, B = 253 / 2352, 1564 / 3954, 1627 / 2352, 2417 / 3954
        ratio = ((R - L) * 2352) / ((B - T) * 3954)
        ih = min(4.55, img_w / ratio)
        iw = ih * ratio
        ix = LM + CW - iw; iy = 2.15
        fr = card(sl, ix - 0.12, iy - 0.12, iw + 0.24, ih + 0.24, fill="FFFFFF")
        pic = sl.shapes.add_picture(ERD, Inches(ix), Inches(iy), Inches(iw), Inches(ih))
        pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = L, T, 1 - R, 1 - B
        pic.name = "ERD 圖一（裁切）"
        notes(sl, "【附錄｜不計時】\n這是 ERD 圖一，以使用者帳號為中心，連到通知、身分組、公告、操作紀錄等 17 張表。完整六張分圖在報告書第三章。\n"
                  "※ 圖檔：docs/images/D-09-erd-full-1-2026-11-30.png（這頁是裁切中間 users 一帶）。")

    sl = new(None)
    pill(sl, 2.35, "附錄　被問到再開")
    two_tone(sl, 2.95, 1.6, "細圖與分圖，", "需要時翻這裡。", 60)
    notes(sl, "【附錄｜不計時】\n以下是角色功能架構細圖、電子獎狀流程、ERD 圖一，報告時不翻；被問到再開。")
    role_arch = [("學生", "D-31-student-role-architecture_2026-11-30.png"), ("班導師", "D-32-teacher-role-architecture_2026-11-30.png"),
                 ("科主任", "D-33-chief-role-architecture_2026-11-30.png"), ("科助", "D-33-assistant-role-architecture_2026-11-30.png"),
                 ("系統管理員", "D-34-admin-role-architecture_2026-11-30.png")]
    for role, f in role_arch:
        fig_slide(None, f"附錄｜角色功能架構圖：{role}", f, say=f"【附錄｜不計時】\n{role}的功能架構細圖，被問到再開。")
    fig_slide(None, "附錄｜電子獎狀流程圖", "D-50-獎狀_2026-11-30.png",
              say="【附錄｜不計時】\n電子獎狀：科助建立或修改內文，科主任審核，核准後產生並通知學生。被問到再開。")
    erd_slide()

    apply_speech(prs)
    prs.core_properties.title ="資管科智慧學習歷程系統 專題報告簡報（米白版）"
    prs.core_properties.author = "111534105 田心于、111534107 張馨羽、111534124 林承諺"
    prs.save(OUT)
    print(OUT, len(prs.slides._sldIdLst), "頁")


if __name__ == "__main__":
    build()
