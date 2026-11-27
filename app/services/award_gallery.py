"""獎狀頁的資料：把三個來源放在同一頁。

1. 學校獎懲記錄裡的獎勵（懲處不列）。
2. 競賽與活動經歷底下的圖片或 PDF 佐證（已刪除的不算）。
3. 學生自己新增、分類是「獎狀」的經歷。
"""

from app.models import Portfolio, PortfolioEvidence, SchoolAwardRecord
from app.services.file_preview import preview_kind

EVIDENCE_CATEGORIES = ("competition", "activity")


def _is_image_or_pdf(evidence):
    if evidence.evidence_type != "file":
        return False
    return bool(preview_kind(evidence.display_name or "") or preview_kind(evidence.file_path or ""))


def award_gallery(user):
    rewards = (SchoolAwardRecord.query.filter_by(student_id=user.id, record_type="reward")
               .order_by(SchoolAwardRecord.school_year.desc(), SchoolAwardRecord.date.desc(),
                         SchoolAwardRecord.id.desc()).all())
    rows = (PortfolioEvidence.query.join(Portfolio, Portfolio.id == PortfolioEvidence.portfolio_id)
            .filter(Portfolio.student_id == user.id, Portfolio.deleted_at.is_(None),
                    Portfolio.category.in_(EVIDENCE_CATEGORIES),
                    PortfolioEvidence.deleted_at.is_(None), PortfolioEvidence.is_available.is_(True))
            .order_by(PortfolioEvidence.id.desc()).with_entities(PortfolioEvidence, Portfolio).all())
    evidence = [(item, portfolio) for item, portfolio in rows if _is_image_or_pdf(item)]
    own = (Portfolio.active().filter_by(student_id=user.id, category="award")
           .order_by(Portfolio.id.desc()).all())
    return {"rewards": rewards, "evidence": evidence, "own": own,
            "count": len(rewards) + len(evidence) + len(own)}
