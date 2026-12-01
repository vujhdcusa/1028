"""把演講稿 Markdown 轉成同名 Word（列印用）。
用法：python 演講稿轉Word_2026-12-01.py [檔名.md]（不給檔名就是 `演講稿_定版4_2026-12-01.md`；12-01 下午加可指定檔名，給定版6用）"""
import os
import sys

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "演講稿_定版4_2026-12-01.md")
FONT = "Microsoft JhengHei"


def clean(text):
    return text.replace("**", "").replace("`", "")


doc = Document()
sec = doc.sections[0]
sec.left_margin = sec.right_margin = Cm(2)
sec.top_margin = sec.bottom_margin = Cm(1.8)
for name in ("Normal", "Heading 1", "Heading 2"):
    style = doc.styles[name]
    style.font.name = FONT
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
doc.styles["Normal"].font.size = Pt(13)
table = None
for line in open(SRC, encoding="utf-8").read().split("\n"):
    if line.startswith("# "):
        doc.add_heading(clean(line[2:]), 1)
        continue
    if line.startswith("## "):
        doc.add_heading(clean(line[3:]), 2)
        table = None
        continue
    if line.startswith("|"):
        cells = [clean(c.strip()) for c in line.strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if table is None:
            table = doc.add_table(rows=0, cols=len(cells))
            table.style = "Table Grid"
        for cell, text in zip(table.add_row().cells, cells):
            cell.text = text
        continue
    table = None
    if not line.strip() or line.strip() == "---":
        continue
    if line.startswith("- 講者"):
        run = doc.add_paragraph().add_run(clean(line[2:]))
        run.bold = True
        run.font.color.rgb = RGBColor(0xB4, 0x23, 0x18)
        continue
    if line.startswith(">"):
        run = doc.add_paragraph().add_run(clean(line.lstrip("> ")))
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0x5B, 0x66, 0x75)
        continue
    doc.add_paragraph(clean(line))
out = SRC[:-3] + ".docx"
doc.save(out)
print("已寫出", out)
