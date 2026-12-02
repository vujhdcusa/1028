"""從招聯會官方「二技技優入學招生重要日程表」PDF 讀出日程，存成候選（使用者 2026-11-26：管理員要有更新全體行事曆的按鈕）。

- 不用 AI：招聯會日程表每年格式固定（「116.4.8(星期四) 10：00起」），用程式直接讀，不需要金鑰、不花錢。
- 只存成「候選」，沿用既有流程：管理員在「升學管道與簡章 Agent」頁對照後整組核准，學生的升學時程與行事曆才換新。
- 每一筆記下官方網址與頁碼（網址後面加 #page=N）。
- 讀到的項目少於一半時視為格式改了，不存，請管理員改用「上傳簡章」或手動核對。
"""
import re
from datetime import datetime
from io import BytesIO

CHANNEL = "skill_review"
URL = "https://www.jctv.ntut.edu.tw/downloads/{year}/enter/{year}enterdate.pdf"

# 依序比對：(系統上的名稱, 原文要出現的關鍵字, 不能出現的字, 給學生的說明)。原文會換行，比對前先拿掉空白。
ITEMS = [
    ("簡章網路下載", "簡章網路下載", None, "從技專校院招生委員會聯合會網站下載"),
    ("報名資格審查：上網登錄並寄出審查資料", "審查資料上網登錄", None, "要先通過資格審查才能報名；寄件以郵戳為憑"),
    ("資格審查結果查詢", "資格審查結果查詢", "複查", "含優待加分百分比"),
    ("網路報名", "網路個別報名", None, "最後一天只到 17:00"),
    ("繳交報名費", "繳交報名費", None, "跨行匯款到 15:30；ATM 到 24:00"),
    ("向甄審校院繳費並寄送備審資料", "向甄審校院繳費", None, "以收件郵戳為憑"),
    ("各校公告指定項目甄審時間", "考生參加指定項目甄審日期", None, "到報名學校的網站查"),
    ("指定項目甄審", "進行指定項目甄審", None, "依各校系規定時間"),
    ("查詢甄審總成績", "查詢甄審總成績", None, ""),
    ("各校公告正、備取名單", "正取生、備取生名單", None, ""),
    ("登記就讀志願序", "登記就讀志願序", None, "正取、備取都一定要登記，否則不會分發"),
    ("統一分發放榜", "統一分發結果放榜", "複查", ""),
    ("報到截止", "報到截止", None, "依各校規定的時間與方式報到"),
]

# 「116.4.8(星期四) 10：00起」「116.4.22 (星期四) 24：00止」「116.4.27(星期二) 10：00前」「115.11.19(星期四)起」
DATE = re.compile(r"(\d{3})\.(\d{1,2})\.(\d{1,2})\s*\(星期.\)\s*(?:(\d{1,2})\s*[：:]\s*(\d{2}))?\s*(起|止|前)?")


# 功能 A-07｜共用程式
def official_url(year):
    return URL.format(year=int(year))


def _pages(content):
    import pypdfium2 as pdfium
    import unicodedata
    pdf = pdfium.PdfDocument(BytesIO(content))
    try:
        # 官方 PDF 有些字用「相容字」（例如「參」是 U+F96B、「讀」是 U+F95A），看起來一樣但比對不到，先轉成標準字
        return [unicodedata.normalize("NFKC", pdf[i].get_textpage().get_text_bounded()) for i in range(len(pdf))]
    finally:
        pdf.close()


def _moment(match, end=False):
    roc, month, day, hour, minute, _ = match.groups()
    if hour is None:
        hour, minute = (23, 59) if end else (0, 0)
    hour, minute = int(hour), int(minute)
    if hour == 24:  # 「24：00止」＝當天最後
        hour, minute = 23, 59
    return datetime(int(roc) + 1911, int(month), int(day), hour, minute)


def _blocks(pages):
    """切成「一列日期＋這一列的文字」：連續的日期行是同一列（起、止各一行），之後到下一個日期之前的字都屬於它。"""
    blocks = []
    for page_no, text in enumerate(pages, start=1):
        current = None
        for line in text.splitlines():
            found = list(DATE.finditer(line))
            starts_with_date = found and line.strip().startswith(found[0].group(0).strip()[:5])
            if starts_with_date and current is not None and current["text"].strip():
                blocks.append(current)
                current = None
            if starts_with_date:
                if current is None:
                    current = {"page": page_no, "dates": [], "text": ""}
                current["dates"] += found
                rest = line[found[-1].end():]
                current["text"] += rest
            elif current is not None:
                current["text"] += line
        if current is not None:
            blocks.append(current)
    return blocks


# 功能 A-07｜共用程式
def parse(content, year):
    """回傳 (events, missing)：events 是 [{name, start, end, note, page}]，missing 是讀不到的項目名稱。"""
    blocks = _blocks(_pages(content))
    events, missing = [], []
    for name, keyword, exclude, note in ITEMS:
        block = next((b for b in blocks if keyword in re.sub(r"\s+", "", b["text"])
                      and not (exclude and exclude in re.sub(r"\s+", "", b["text"]))), None)
        if block is None or not block["dates"]:
            missing.append(name)
            continue
        dates = block["dates"]
        start = _moment(dates[0])
        end = _moment(dates[1], end=True) if len(dates) > 1 else None
        if end and end < start:
            missing.append(name)
            continue
        events.append({"name": name, "start": start, "end": end, "note": note, "page": block["page"]})
    return events, missing


# 讀寫的資料表：招生時程、操作稽核紀錄
# 功能 A-07｜共用程式
def save_candidates(year, events, actor):
    """存成候選（同一學年度舊的候選先退回，避免重複）；回傳新增筆數。呼叫端負責 commit。"""
    from app.extensions import db
    from app.models import AdmissionScheduleEvent, AuditLog
    for old in AdmissionScheduleEvent.query.filter_by(channel=CHANNEL, admission_year=year, status="candidate").all():
        old.status = "rejected"
    url = official_url(year)
    for event in events:
        db.session.add(AdmissionScheduleEvent(
            channel=CHANNEL, admission_year=year, name=event["name"], start_at=event["start"], end_at=event["end"],
            note=event["note"] or None, source_url=f"{url}#page={event['page']}", status="candidate",
            data_origin="official_pdf"))
    db.session.add(AuditLog(user_id=actor.id, action="admission_schedule.official_import", target_type="admission_schedule",
                            target_id=year, detail_json={"channel": CHANNEL, "year": year, "count": len(events), "source": url}))
    return len(events)


# 讀寫的資料表：招生時程、操作稽核紀錄
# 功能 A-07｜共用程式
def import_year(year, actor, fetch=None):
    """下載官方日程表、讀出日程、存成候選。回傳 (訊息, 是否成功)。"""
    from app.services.admission_agent_service import fetch_url
    url = official_url(year)
    try:
        content, content_type = (fetch or fetch_url)(url)
    except Exception as error:  # noqa: BLE001  連不上或官方還沒公布
        return f"{year} 學年度：抓不到官方日程表（{url}），可能還沒公布或連不上網路。（{str(error)[:80]}）", False
    if not content[:5] == b"%PDF-":
        return f"{year} 學年度：官方網址回傳的不是 PDF，可能還沒公布。", False
    events, missing = parse(content, year)
    if len(events) < len(ITEMS) // 2:
        return (f"{year} 學年度：只讀到 {len(events)} 項，官方表格格式可能改了；請改用「上傳簡章」或手動核對。"), False
    count = save_candidates(year, events, actor)
    note = f"（讀不到：{'、'.join(missing)}，請對照原文補上）" if missing else ""
    return f"{year} 學年度：已從官方日程表讀出 {count} 項，存成候選{note}。請在下方「候選日程」對照後核准。", True
