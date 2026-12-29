"""獎懲來源標示：讓導師、科辦看出一筆獎懲是怎麼進來的、核對時有沒有改過字、有沒有附佐證。

12-03 審核老師問「複製貼上不就等於自己輸入」。系統不能證明貼上或截圖的內容是真的，
所以照實寫出來源，由人判斷；只標示，不擋送出，也不改學生的資料。
來源讀的是匯入當時就存下的紀錄（document_extractions.provider 與 result_json），不另外存欄位。
"""

from app.models import DocumentExtraction, Portfolio, PortfolioEvidence, SchoolAwardRecord
from app.extensions import db

# 來源代號 → 畫面上的字。要改字改這裡。
LABELS = {
    "paste": "學生貼上",
    "rapidocr": "學生上傳檔案",
    "gemini": "學生上傳檔案",
    "manual": "學生手動填寫",
}
UNKNOWN = "沒有留下原始資料"
TITLE_LENGTH = 150   # 匯入時經歷標題最多存 150 字，比對也只比前 150 字


def _describe(record, extraction, portfolio, evidence_count):
    provider = extraction.provider if extraction else None
    tags = [{"text": LABELS.get(provider, UNKNOWN), "tone": ""}]
    original = ""
    if record and record.record_type == "reward" and extraction:
        drafted = {row.get("key"): row.get("reason") or "" for row in (extraction.result_json or {}).get("rows") or []}
        if record.record_key in drafted:
            read = drafted[record.record_key].strip()[:TITLE_LENGTH]
            if read != record.reason or (portfolio and portfolio.title != read):
                original = read
                # 截圖讀錯字，學生改正是正常的；貼上的是原文，改過就要提醒
                tags.append({"text": "改過文字", "tone": "warn" if provider == "paste" else ""})
        else:   # 核對頁上自己加的列，不是從貼上或上傳的內容來的
            provider = "manual"
            tags = [{"text": LABELS["manual"], "tone": "warn"}]
    if portfolio:
        tags.append({"text": f"附 {evidence_count} 份佐證" if evidence_count else "沒附佐證", "tone": ""})
    return {"provider": provider or "unknown", "tags": tags, "original": original}


def _build(records, portfolios):
    """records 與 portfolios 都是同一位學生的；分開查一次，不逐筆查資料庫。"""
    document_ids = {item.source_document_id for item in [*records, *portfolios] if item.source_document_id}
    extractions = {row.source_document_id: row for row in DocumentExtraction.query.filter(
        DocumentExtraction.source_document_id.in_(document_ids))} if document_ids else {}
    ids = [portfolio.id for portfolio in portfolios]
    evidence = dict(db.session.query(PortfolioEvidence.portfolio_id, db.func.count(PortfolioEvidence.id)).filter(
        PortfolioEvidence.portfolio_id.in_(ids), PortfolioEvidence.deleted_at.is_(None)
    ).group_by(PortfolioEvidence.portfolio_id).all()) if ids else {}
    return extractions, evidence


def for_portfolios(portfolios):
    """導師、科辦看經歷用：{經歷編號: 來源說明}，只有從獎懲匯入的才有。"""
    portfolios = [item for item in portfolios if item.source == "award_record"]
    if not portfolios:
        return {}
    records = SchoolAwardRecord.query.filter(
        SchoolAwardRecord.portfolio_id.in_([item.id for item in portfolios])).order_by(SchoolAwardRecord.id.desc()).all()
    by_portfolio = {record.portfolio_id: record for record in records}
    extractions, evidence = _build(records, portfolios)
    return {item.id: _describe(by_portfolio.get(item.id), extractions.get(item.source_document_id), item,
                               evidence.get(item.id, 0)) for item in portfolios}


def for_student(student):
    return for_portfolios(Portfolio.active().filter_by(student_id=student.id).all())


def for_records(records):
    """科主任、科助看獎懲清單用：{獎懲編號: 來源說明}，獎勵和懲處都有。"""
    ids = [record.portfolio_id for record in records if record.portfolio_id]
    portfolios = Portfolio.active().filter(Portfolio.id.in_(ids)).all() if ids else []
    extractions, evidence = _build(records, portfolios)
    by_id = {item.id: item for item in portfolios}
    return {record.id: _describe(record, extractions.get(record.source_document_id), by_id.get(record.portfolio_id),
                                 evidence.get(record.portfolio_id, 0)) for record in records}
