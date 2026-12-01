"""定版5（2026-12-01）：只把第 10～15 頁的流程圖換成最新版（11-30d／12-01），其他頁和定版4一樣。

原因：使用者問「流程圖全部都沒有問題嗎」，核對後發現簡報流程圖還是更早的舊版：
學生流程是「先上傳、再選目標」的舊順序（11-30d 已更正為先看歡迎頁、先選二技目標校系），管理員圖沒有 12-01 的系統維護。
圖檔來源：分支 claude/p1130-diagrams 的 docs/images（唯讀引用）。圖在內容區內等比例縮放、置中；備忘稿只改學生順序那兩句。
用法：python 定版5簡報後製_2026-12-01.py
"""
import io
import os

from PIL import Image
from pptx import Presentation
from pptx.util import Emu, Inches

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-12-01_定版4.pptx")
OUT = os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-12-01_定版5.pptx")
IMG = r"D:\democase\ai\.worktrees\p1130-diagrams\docs\images"

# 簡報頁碼 → 新流程圖
FLOWS = {
    10: "D-47-總流程_2026-11-30d.png",
    11: "D-48-學生1-主線_2026-11-30d.png",
    12: "D-49-導師1_2026-11-30c.png",
    13: "D-50-科主任_2026-11-30c.png",
    14: "D-50-科助_2026-11-30c.png",
    15: "D-51-管理員2_2026-12-01.png",
}
# 內容區（標題下方到頁尾上方）
BOX_L, BOX_T, BOX_W, BOX_H = Inches(0.6), Inches(2.0), Inches(12.13), Inches(5.15)

NOTES = {
    10: ("學生登入、上傳資料核對確認，選目標校系看準備度；選好目標後整理備審",
         "學生第一次登入先看歡迎頁、先選二技目標校系，再上傳有利的備審資料、核對確認；資料就緒後整理備審"),
    11: ("學生：上傳確認、選目標、整理備審、下載。", "學生：先選目標、再上傳確認、整理備審、下載。"),
}

prs = Presentation(SRC)
for number, name in FLOWS.items():
    slide = prs.slides[number - 1]
    pictures = [sh for sh in slide.shapes if sh.shape_type == 13]
    assert len(pictures) == 1, (number, len(pictures))
    old = pictures[0]
    path = os.path.join(IMG, name)
    with Image.open(path) as raw:
        # 有些流程圖背景是透明的，直接放會露出不規則的白塊：先鋪滿白底
        im = Image.new("RGB", raw.size, "white")
        im.paste(raw.convert("RGBA"), mask=raw.convert("RGBA").split()[3])
        w, h = im.size
        # 圖檔 5200 寬，直接放會讓簡報很大：縮到 2600 寬再放（投影仍清楚）
        if w > 2600:
            im = im.resize((2600, round(h * 2600 / w)), Image.LANCZOS)
            w, h = im.size
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
    scale = min(BOX_W / w, BOX_H / h)
    pw, ph = int(w * scale), int(h * scale)
    left = BOX_L + (BOX_W - pw) // 2
    top = BOX_T + (BOX_H - ph) // 2
    buf.seek(0)
    pic = slide.shapes.add_picture(buf, left, top, pw, ph)
    pic.name = f"流程圖 {name}"
    old._element.getparent().remove(old._element)
    # 底稿在舊圖後面墊了一張白卡（照舊圖形狀做的）：改成跟新圖一樣大，四邊各留 0.08 吋
    pad = Inches(0.08)
    for card in [sh for sh in slide.shapes if sh.shape_type == 1 and sh.name.startswith("Rounded Rectangle")]:
        card.left, card.top, card.width, card.height = left - pad, top - pad, pw + 2 * pad, ph + 2 * pad
    print(number, name, f"{w}x{h}", f"{Emu(pw).inches:.2f}x{Emu(ph).inches:.2f} 吋")

for number, (old_text, new_text) in NOTES.items():
    frame = prs.slides[number - 1].notes_slide.notes_text_frame
    text = frame.text
    assert old_text in text, (number, text[:80])
    frame.text = text.replace(old_text, new_text)

# 第 5 頁「系統核心」：順序跟著總流程圖改成先選目標校系、再上傳資料
CORE_OLD, CORE_NEW = "上傳資料、核對確認 → 選目標校系、看準備度", "選目標校系、看準備度 → 上傳資料、核對確認"
core = prs.slides[4]
changed = 0
for shape in core.shapes:
    if shape.has_text_frame:
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                if CORE_OLD in run.text:
                    run.text = run.text.replace(CORE_OLD, CORE_NEW)
                    changed += 1
assert changed == 1, changed
frame = core.notes_slide.notes_text_frame
old_note = "學生上傳成績單和證照，核對確認後才寫入；選好目標校系，系統照簡章算準備度、列出缺件；"
assert old_note in frame.text
frame.text = frame.text.replace(old_note, "學生先選目標校系，系統照簡章算準備度、列出缺件；再上傳成績單和證照，核對確認後才寫入；")

prs.save(OUT)
print("已寫出", OUT, round(os.path.getsize(OUT) / 1024 / 1024, 2), "MB")
