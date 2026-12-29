"""學習歷程清單共用的三態判斷。"""


def portfolio_state(record):
    """回傳活動與經歷的顯示狀態。"""
    if record.status != "confirmed":
        return "draft"
    if record.source != "student" or record.evidence_items:
        return "confirmed"
    return "pending-source"


def learning_profile_state(record):
    """回傳來源文件、成績或證照的顯示狀態。"""
    if getattr(record, "confirmation_status", None) == "awaiting_teacher":   # 姓名不符，等導師看過原圖
        return "pending-teacher"
    if getattr(record, "owner_id", None) and getattr(record, "status", None) == "confirmed":   # 文件本身：看底下的紀錄
        from app.services.certificate_name_check import waiting_document_ids
        if record.id in waiting_document_ids(record.owner_id):
            return "pending-teacher"
    if getattr(record, "status", None) == "confirmed":
        return "confirmed"
    if getattr(record, "confirmation_status", None) == "confirmed":
        return "confirmed"
    source_document = getattr(record, "source_document", None)
    if source_document and source_document.status == "confirmed":
        return "confirmed"
    return "draft"
