"""獎狀頁的資料：把三個來源放在同一頁。

1. 學校獎懲記錄裡的獎勵（懲處不列）。
2. 競賽經歷底下的圖片或 PDF 佐證，加上活動經歷底下名稱含「獎、獎狀、證書、感謝狀」的（已刪除的不算）。
3. 學生自己新增、分類是「獎狀」的經歷。
4. 科辦核准的證明書圖片（2026-11-30：evidence_type="certificate"，不論經歷分類都列入）。
"""

from sqlalchemy import or_

from app.models import Portfolio, PortfolioEvidence, SchoolAwardRecord
from app.services.file_preview import preview_kind

EVIDENCE_CATEGORIES = ("competition", "activity")
# 活動底下的照片很多是活動花絮；名稱看起來像獎狀的才列入。競賽底下的圖片與 PDF 全部列入。
AWARD_NAME_WORDS = ("獎狀", "證書", "感謝狀", "獎")  # 單獨的「狀」會誤判（例如「狀況說明」），所以不收


def _is_image_or_pdf(evidence):
    if evidence.evidence_type not in ("file", "certificate"):
        return False
    return bool(preview_kind(evidence.display_name or ""))


# 整理學生的獎狀與獎勵紀錄，給獎狀牆顯示
# 讀寫的資料表：學習歷程成果、成果佐證、學校獎懲紀錄
# 功能 S-18、S-42｜共用程式
def award_gallery(user):
    rewards = (SchoolAwardRecord.query.filter_by(student_id=user.id, record_type="reward")
               .order_by(SchoolAwardRecord.school_year.desc(), SchoolAwardRecord.date.desc(),
                         SchoolAwardRecord.id.desc()).all())
    rows = (PortfolioEvidence.query.join(Portfolio, Portfolio.id == PortfolioEvidence.portfolio_id)
            .filter(Portfolio.student_id == user.id, Portfolio.deleted_at.is_(None),
                    or_(Portfolio.category.in_(EVIDENCE_CATEGORIES), PortfolioEvidence.evidence_type == "certificate"),
                    PortfolioEvidence.deleted_at.is_(None), PortfolioEvidence.is_available.is_(True))
            .order_by(PortfolioEvidence.id.desc()).with_entities(PortfolioEvidence, Portfolio).all())
    evidence = [(item, portfolio) for item, portfolio in rows
                if _is_image_or_pdf(item) and (portfolio.category == "competition" or item.evidence_type == "certificate"
                                               or any(word in (item.display_name or "") for word in AWARD_NAME_WORDS))]
    imported_ids = {reward.portfolio_id for reward in rewards if reward.portfolio_id}
    own = [portfolio for portfolio in (Portfolio.active().filter_by(student_id=user.id, category="award")
                                       .order_by(Portfolio.id.desc()).all())
           if portfolio.id not in imported_ids and portfolio.source != "award_record"]
    return {"rewards": rewards, "evidence": evidence, "own": own,
            "count": len(rewards) + len(evidence) + len(own)}


def _first_file(portfolio):
    """經歷底下第一個可預覽的圖片或 PDF 佐證（給獎狀卡片與點開視窗用）。"""
    if portfolio is None:
        return None
    for item in sorted(portfolio.evidence_items, key=lambda e: e.id):
        if item.deleted_at is None and getattr(item, "is_available", True) and _is_image_or_pdf(item):
            return item
    return None


# 讀寫的資料表：學習歷程成果、成果佐證、學校獎懲紀錄
# 功能 S-42｜共用程式
def award_cards(user):
    """11-29 使用者：獎狀也照證照的做法——三個來源合成同一種卡片，依專一到專五分組。
    回傳 [(年級名稱, [卡片…]), …]；卡片：kind（來源標籤）、title、sub、date、evidence（圖片或 PDF 佐證，可能沒有）、edit_url。"""
    from flask import url_for
    from app.services.journey_service import grade_for
    profile = user.student_profile
    admission = profile.admission_year if profile else None
    gallery = award_gallery(user)
    cards = []
    linked = {}
    ids = [r.portfolio_id for r in gallery["rewards"] if r.portfolio_id]
    if ids:
        linked = {p.id: p for p in Portfolio.query.filter(Portfolio.id.in_(ids)).all()}
    for record in gallery["rewards"]:
        portfolio = linked.get(record.portfolio_id)
        cards.append({"id": f"rw{record.id}", "kind": "學校獎勵",
                      "title": f"{record.name or '獎勵'}{f' {record.count} 次' if record.count else ''}",
                      "sub": record.reason or "", "date": record.date or "",
                      "grade": grade_for(record.school_year, admission),
                      "evidence": _first_file(portfolio),
                      "edit_url": url_for("student.portfolio_edit", portfolio_id=portfolio.id) if portfolio else url_for("award.award_upload_page")})
    for item, portfolio in gallery["evidence"]:
        cards.append({"id": f"ev{item.id}", "kind": "競賽獎狀" if portfolio.category == "competition" else "活動獎狀",
                      "title": portfolio.title, "sub": item.display_name or "", "date": "",
                      "grade": grade_for(portfolio.school_year, admission), "evidence": item,
                      "edit_url": url_for("student.portfolio_edit", portfolio_id=portfolio.id)})
    for portfolio in gallery["own"]:
        cards.append({"id": f"own{portfolio.id}", "kind": "我新增的", "title": portfolio.title,
                      "sub": (portfolio.description or "").strip().split("\n")[0][:60], "date": "",
                      "grade": grade_for(portfolio.school_year, admission), "evidence": _first_file(portfolio),
                      "edit_url": url_for("student.portfolio_edit", portfolio_id=portfolio.id)})
    names = {1: "專一", 2: "專二", 3: "專三", 4: "專四", 5: "專五", None: "還沒填年級"}
    groups = []
    for grade in (1, 2, 3, 4, 5, None):
        items = [c for c in cards if (c["grade"] if c["grade"] in (1, 2, 3, 4, 5) else None) == grade]
        if items:
            groups.append((names[grade], items))
    return groups
