"""獎狀頁的資料：把三個來源放在同一頁。

1. 學校獎懲記錄裡的獎勵（懲處不列）。
2. 競賽經歷底下的圖片或 PDF 佐證，加上活動經歷底下名稱含「獎、獎狀、證書、感謝狀」的（已刪除的不算）。
3. 學生自己新增、分類是「獎狀」的經歷。
"""

from app.models import Portfolio, PortfolioEvidence, SchoolAwardRecord
from app.services.file_preview import preview_kind

EVIDENCE_CATEGORIES = ("competition", "activity")
# 活動底下的照片很多是活動花絮；名稱看起來像獎狀的才列入。競賽底下的圖片與 PDF 全部列入。
AWARD_NAME_WORDS = ("獎狀", "證書", "感謝狀", "獎")  # 單獨的「狀」會誤判（例如「狀況說明」），所以不收


def _is_image_or_pdf(evidence):
    if evidence.evidence_type != "file":
        return False
    return bool(preview_kind(evidence.display_name or ""))


def award_gallery(user):
    rewards = (SchoolAwardRecord.query.filter_by(student_id=user.id, record_type="reward")
               .order_by(SchoolAwardRecord.school_year.desc(), SchoolAwardRecord.date.desc(),
                         SchoolAwardRecord.id.desc()).all())
    rows = (PortfolioEvidence.query.join(Portfolio, Portfolio.id == PortfolioEvidence.portfolio_id)
            .filter(Portfolio.student_id == user.id, Portfolio.deleted_at.is_(None),
                    Portfolio.category.in_(EVIDENCE_CATEGORIES),
                    PortfolioEvidence.deleted_at.is_(None), PortfolioEvidence.is_available.is_(True))
            .order_by(PortfolioEvidence.id.desc()).with_entities(PortfolioEvidence, Portfolio).all())
    evidence = [(item, portfolio) for item, portfolio in rows
                if _is_image_or_pdf(item) and (portfolio.category == "competition"
                                               or any(word in (item.display_name or "") for word in AWARD_NAME_WORDS))]
    imported_ids = {reward.portfolio_id for reward in rewards if reward.portfolio_id}
    own = [portfolio for portfolio in (Portfolio.active().filter_by(student_id=user.id, category="award")
                                       .order_by(Portfolio.id.desc()).all())
           if portfolio.id not in imported_ids and portfolio.source != "award_record"]
    return {"rewards": rewards, "evidence": evidence, "own": own,
            "count": len(rewards) + len(evidence) + len(own)}
