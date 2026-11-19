from pathlib import Path
from docx import Document
from pptx import Presentation

report=next(Path('docs/01_正式規格/正式報告書').glob('*規定對照修正版.docx'))
deck=next(Path('docs/08_簡報').glob('*規定對照修正版.pptx'))
d=Document(report)
for p in d.paragraphs:
 if p.text.startswith('系統要求⑥：'):
  p.text='系統要求⑥：規定要求可刪除；本系統對部分未確認資料提供刪除，其餘列為規劃中；已確認資料依類型撤回或封存，以保留稽核依據。實際範圍如下表，保存期限與永久清理政策仍待決定。'
 if p.text=='保存：歷史版本、自傳修改紀錄與操作紀錄保留；是否允許實體刪除，待學校政策決議。':
  p.text='保存：歷史版本、自傳修改紀錄與操作紀錄保留；其他資料依後述刪除或撤回規則處理，保存期限及永久清理政策待學校決議。'
for row in d.tables[15].rows:
 c=row.cells
 if c[0].text=='備用信箱':
  c[1].text='移除綁定，清空信箱及驗證時間欄位，並記錄操作'; c[2].text='app/routes/account_password.py：backup_email_remove；app/services/backup_email.py：remove'
 if c[0].text=='導師班級指派': c[1].text='科主任或管理員實體刪除指派資料列，保留操作紀錄'
 if c[0].text=='公告': c[1].text='管理員撤回已發布公告，狀態改為下架並留操作紀錄'
 if c[0].text=='表單': c[1].text='科辦下架，取消發布狀態並留操作紀錄'
 if c[0].text=='歷史版本、自傳修改紀錄、操作日誌': c[2].text='保留稽核依據與學習歷程完整性；不提供實體刪除'
for row in d.tables[3].rows:
 for c in row.cells:
  if '規劃核對轉科基本資料' in c.text: c.text=c.text.replace('規劃核對轉科基本資料','已納入統一版轉科基本資料核對')
for row in d.tables[5].rows:
 for c in row.cells:
  if '（公告功能規劃中）' in c.text: c.text=c.text.replace('（公告功能規劃中）','')
  if '。規劃轉科帳號建置、更正及重設' in c.text: c.text=c.text.replace('。規劃轉科帳號建置、更正及重設','；統一版含轉科帳號建置與更正流程，正式作業待驗收')
d.save(report)
q=Presentation(deck)
for idx in [10,54]:
 for sh in q.slides[idx-1].shapes:
  if sh.has_text_frame:
   for p in sh.text_frame.paragraphs:
    for run in p.runs:
     run.text=run.text.replace('角色權限｜開發分支與正式作業規劃','角色權限｜統一版與正式作業規劃')
  if sh.has_table:
   for row in sh.table.rows:
    for cell in row.cells:
     for p in cell.text_frame.paragraphs:
      for run in p.runs: run.text=run.text.replace('規劃建帳與更正','統一版含轉科建帳與更正')
q.save(deck)
print('已更新', report, deck)
