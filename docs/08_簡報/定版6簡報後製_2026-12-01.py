"""定版6（2026-12-01 下午）：在第 9 頁「11-30 新增」後面加一頁「12-01 學弟妹試用後」，其他頁和定版5一樣（頁碼跟著往後一頁）。

原因：使用者 12-01 下午說報告書、簡報要寫進今天依學弟妹試用回饋做的新功能（報告書 V5.2 第五章第三節之二十五～二十九）。
做法：照第 9 頁複製一頁（同樣三張卡片），只換標題、卡片文字與備忘稿；目錄「1.5」改成「新增功能」；
第 10 頁以後的頁碼文字全部重編。字少、不寫口號（簡報照學長姐與報告書的規則）。
用法：python 定版6簡報後製_2026-12-01.py
"""
import copy
import os

from pptx import Presentation

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-12-01_定版5.pptx")
OUT = os.path.join(HERE, "資管科智慧學習歷程系統_專題報告簡報_2026-12-01_定版6.pptx")

TITLE = "12-01 學弟妹試用後"
CARDS = [  # (標題框, 內文框, 標題, 內文兩行)
    ("TextBox 18", "TextBox 19", "回報問題", ["每頁都有信封", "遇到問題直接回報"]),
    ("TextBox 22", "TextBox 23", "學校規定看得懂", ["實習、專題、補救", "都附公告與表單"]),
    ("TextBox 26", "TextBox 27", "實習履歷更好用", ["手機直接編輯", "Word 改好可上傳"]),
]
NOTE = ("【講者待定｜約 30 秒】\n"
        "12-01 指導老師請學弟妹實際試用，我們依回饋改了三類：每一頁頂端列多了信封，遇到問題直接回報給專題小組；"
        "實務專題、企業實習、成績單頁的「?」整理了學校的流程、公告和要填的表單，例如實習錄取名單、專題沒過怎麼複評、科目沒過怎麼重補修；"
        "實習履歷在手機上一進來就能編輯，下載 Word 改好後可以上傳回系統，系統上直接看。\n"
        "※ 依展示分支 codex/oral-aligned-1124 開發日誌（12-01 下午）與報告書 V5.2 第五章第三節之二十五～二十九。")


def set_text(shape, lines):
    """保留第一個段落與第一個字串的格式，只換字；多的段落刪掉、不夠的照第一段複製。"""
    frame = shape.text_frame
    paragraphs = list(frame.paragraphs)
    template = copy.deepcopy(paragraphs[0]._p)
    for extra in paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    first = frame.paragraphs[0]
    for run in first.runs[1:]:
        run._r.getparent().remove(run._r)
    first.runs[0].text = lines[0]
    for line in lines[1:]:
        new_p = copy.deepcopy(template)
        frame._txBody.append(new_p)
        paragraph = frame.paragraphs[-1]
        for run in paragraph.runs[1:]:
            run._r.getparent().remove(run._r)
        paragraph.runs[0].text = line


def shape_named(slide, name):
    found = [sh for sh in slide.shapes if sh.name == name]
    assert len(found) == 1, (name, len(found))
    return found[0]


prs = Presentation(SRC)
src = prs.slides[8]
assert shape_named(src, "標題").text_frame.text == "11-30 新增"
new = prs.slides.add_slide(src.slide_layout)
for shape in list(new.shapes):
    shape._element.getparent().remove(shape._element)
for shape in src.shapes:
    new.shapes._spTree.append(copy.deepcopy(shape._element))
if src._element.cSld.bg is not None:
    new._element.cSld.insert(0, copy.deepcopy(src._element.cSld.bg))
# 新頁搬到第 10 頁
ids = prs.slides._sldIdLst
moved = list(ids)[-1]
ids.remove(moved)
ids.insert(9, moved)

set_text(shape_named(new, "標題"), [TITLE])
for title_box, body_box, title, body in CARDS:
    set_text(shape_named(new, title_box), [title])
    set_text(shape_named(new, body_box), body)
new.notes_slide.notes_text_frame.text = NOTE

# 目錄 1.5
toc = [sh for sh in prs.slides[1].shapes if sh.has_text_frame and sh.text_frame.text.strip() == "1.5　11-30 新增"]
assert len(toc) == 1, len(toc)
set_text(toc[0], ["1.5　新增功能"])   # 「11-30、12-01 新增」會折成兩行

# 頁碼重編（封面沒有頁碼框）
for number, slide in enumerate(prs.slides, 1):
    for shape in slide.shapes:
        if shape.name == "頁碼" and shape.has_text_frame:
            set_text(shape, [str(number)])

prs.save(OUT)
print("已寫出", OUT, "共", len(prs.slides), "頁", round(os.path.getsize(OUT) / 1024 / 1024, 2), "MB")
