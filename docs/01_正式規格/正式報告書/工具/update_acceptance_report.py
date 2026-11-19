"""另存驗收報告；保留原檔與其既有排版，只補核對後的圖文。"""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from docx import Document
from docx.shared import Inches, Pt
from lxml import etree as E
from PIL import Image

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / 'docs/01_正式規格/正式報告書'
SOURCE = BASE / '資管科智慧學習歷程系統_專題報告書_V2_2026-11-17.docx'
OUTPUT = BASE / '資管科智慧學習歷程系統_專題報告書_V2_2026-11-18_驗收準備修訂版.docx'
N = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
     'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
     'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
     'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


def text(p):
    return ''.join(p.xpath('.//w:t/text()', namespaces=N))


def replace_text(p, old, new):
    value = text(p)
    if old not in value:
        return
    nodes = p.xpath('.//w:t', namespaces=N)
    nodes[0].text = value.replace(old, new)
    for t in nodes[1:]:
        t.text = ''


def main():
    if OUTPUT.exists():
        raise SystemExit('輸出已存在，停止避免覆蓋')
    with ZipFile(SOURCE) as z:
        files = {x.filename: z.read(x.filename) for x in z.infolist()}
    xml = E.fromstring(files['word/document.xml'])
    rels = E.fromstring(files['word/_rels/document.xml.rels'])
    by_id = {x.get('Id'): x.get('Target') for x in rels}
    for i, rid in enumerate(('rId22', 'rId23', 'rId24'), 1):
        picture = ROOT / f'docs/images/D-09-erd-current-{i}-2026-11-17.png'
        files['word/' + by_id[rid]] = picture.read_bytes()
        # Preserve the original width, recalculate height from the new image.
        blip = xml.xpath(f'//a:blip[@r:embed="{rid}"]', namespaces=N)[0]
        drawing = blip.xpath('ancestor::w:drawing', namespaces=N)[0]
        w, h = Image.open(picture).size
        for ex in drawing.xpath('.//wp:extent | .//a:xfrm/a:ext', namespaces=N):
            ex.set('cy', str(round(int(ex.get('cx')) * h / w)))

    replacements = {
        'ERD－帳號、學習資料與學校資料匯入': 'ERD－帳號與學習資料核心關聯',
        'ERD－資料來源、公告、表單與操作紀錄': 'ERD－資料來源、表單與操作紀錄核心關聯',
        '資料表的完整欄位與關聯以第二節的 ERD 為準。':
            '第二節 ERD 依 2026-11-17 整合版程式模型繪製，只呈現部分核心資料表及主外鍵；一般欄位與其他資料表省略。完整欄位另保留模型資料表核對檔，不代表正式 MySQL 已完成遷移。',
        '1744 項通過、2 項略過、0 項失敗（2026-11-17，分支 preview/student-v2 提交 85cfef6，使用 SQLite 記憶體資料庫）；固定驗收腳本 97 項全部通過':
            '整合版 47fd2f1 的完整測試為 1769 項通過、2 項略過；固定驗收 100 項通過。本次修正版另在隔離工作區測試，結果以驗收與正式使用規劃書為準，不以這組歷史結果代表正式上線。',
        '科辦線上核對、修改內文後核准，': '科助線上核對與修改內文，再由主任或副主任核准，',
        '二技公告功能規劃中，尚未併入展示版；寄信功能需要學校提供寄信帳號才會真的寄出。':
            '二技公告功能仍在規劃中。Gmail 加密登入與一封不含學生資料的實寄測試已通過，使用者已確認收到；正式網址、學生通知及備審附件寄送仍須另外驗證。',
    }
    for p in xml.xpath('//w:p', namespaces=N):
        for old, new in replacements.items():
            replace_text(p, old, new)
    for tr in xml.xpath('//w:tr', namespaces=N):
        if any(text(p) in ('M26', 'M27') for p in tr.xpath('.//w:p', namespaces=N)):
            for p in tr.xpath('.//w:p', namespaces=N):
                replace_text(p, '進行中，尚未併入展示版', '已併入整合版 47fd2f1；真實外部服務及公開站版本另驗')

    # Add current synthetic-data screenshots before chapter seven.
    anchor = next(p for p in xml.xpath('//w:p', namespaces=N)
                  if text(p).startswith('七、') and '決議' in text(p)
                  and not p.xpath('.//w:hyperlink', namespaces=N))
    fragment = Document()
    heading = fragment.add_paragraph('本機整合版系統畫面', style='Heading 2')
    fragment.add_paragraph('以下畫面來自 11-17 整合版與本次隔離修正版，均為假資料。畫面能操作不代表已通過真實學生、正式資料庫或雲端服務驗收。')
    image_root = Path(r'D:/democase/_worktrees/ai-wt-v2-preview/logs/gpt-deck-review')
    shots = [
        ('學生五年首頁', image_root / 'capture-deskHome.jpg'),
        ('畢業門檻工作台', image_root / 'capture-deskGraduation.jpg'),
        ('目標校系與地圖', image_root / 'capture-deskMap.jpg'),
        ('科助工作台：交由主任或副主任核准', ROOT / 'logs/readiness-evidence/staff-approver.jpg'),
    ]
    for i, (caption, shot) in enumerate(shots, 1):
        p = fragment.add_paragraph()
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(shot), width=Inches(5.6))
        p = fragment.add_paragraph(f'圖 6-{i}　{caption}（測試資料）')
        p.paragraph_format.space_after = Pt(12)
    b = BytesIO()
    fragment.save(b)
    with ZipFile(BytesIO(b.getvalue())) as z:
        fx = E.fromstring(z.read('word/document.xml'))
        fr = E.fromstring(z.read('word/_rels/document.xml.rels'))
        for i, rel in enumerate([r for r in fr if r.get('Type').endswith('/image')], 1):
            old, target = rel.get('Id'), rel.get('Target')
            new = f'rIdAcceptanceImage{i}'
            suffix = Path(target).suffix
            media = f'media/acceptance-screen-{i}{suffix}'
            files['word/' + media] = z.read('word/' + target)
            E.SubElement(rels, '{' + REL + '}Relationship', Id=new, Type=rel.get('Type'), Target=media)
            for blip in fx.xpath('//a:blip[@r:embed="' + old + '"]', namespaces=N):
                blip.set('{' + N['r'] + '}embed', new)
        for i, prop in enumerate(fx.xpath('//wp:docPr', namespaces=N), 600):
            prop.set('id', str(i))
        for p in fx.xpath('/w:document/w:body/w:p', namespaces=N):
            anchor.addprevious(deepcopy(p))
    # Request that Word refresh contents/page numbers on open.
    settings = E.fromstring(files['word/settings.xml'])
    u = settings.find('{' + N['w'] + '}updateFields')
    if u is None:
        u = E.SubElement(settings, '{' + N['w'] + '}updateFields')
    u.set('{' + N['w'] + '}val', 'true')
    for path, tree in [('word/document.xml', xml), ('word/_rels/document.xml.rels', rels), ('word/settings.xml', settings)]:
        files[path] = E.tostring(tree, encoding='UTF-8', xml_declaration=True, standalone=True)
    types = E.fromstring(files['[Content_Types].xml'])
    ct = 'http://schemas.openxmlformats.org/package/2006/content-types'
    if not any(x.get('Extension') == 'jpg' for x in types):
        E.SubElement(types, '{' + ct + '}Default', Extension='jpg', ContentType='image/jpeg')
    files['[Content_Types].xml'] = E.tostring(types, encoding='UTF-8', xml_declaration=True, standalone=True)
    with ZipFile(OUTPUT, 'w', ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
    print(OUTPUT)


if __name__ == '__main__':
    main()
