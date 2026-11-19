from docx import Document
from pptx import Presentation
from pathlib import Path
p=next(Path('docs/01_正式規格/正式報告書').glob('*規定對照修正版.docx')); d=Document(p)
for i,x in enumerate(d.paragraphs):
 t=x.text
 if any(k in t for k in ['系統要求⑥','刪除','2023','926','2026-10-16','M15','M16','展示版','角色']): print('P',i,t[:350])
for j,t in enumerate(d.tables):
 for i,r in enumerate(t.rows):
  s=' | '.join(c.text.replace('\n',' ') for c in r.cells)
  if any(k in s for k in ['刪除','2023','926','2026-10-16','M15','M16','展示版','角色']): print('T',j,i,s[:400])
p=next(Path('docs/08_簡報').glob('*規定對照修正版.pptx')); q=Presentation(p)
for i,s in enumerate(q.slides,1):
 txt=' | '.join(sh.text.replace('\n',' / ') for sh in s.shapes if sh.has_text_frame)
 if any(k in txt for k in ['角色','2023','926','2026-10-16','M15','M16','展示版','驗收','2026/10/16']): print('S',i,txt[:600])
print('FIRST',[(i,x.text[:500]) for i,x in enumerate(d.paragraphs[:25]) if x.text])
for n in [5,8,15]:
 print('TABLE',n)
 for row in d.tables[n].rows: print(' | '.join(c.text.replace('\n',' ') for c in row.cells))
for n in [10,54]:
 print('SLIDE TABLE',n)
 for sh in q.slides[n-1].shapes:
  if sh.has_table:
   for row in sh.table.rows: print(' | '.join(c.text.replace('\n',' ') for c in row.cells))
