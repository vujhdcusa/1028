# 活動與經歷（Portfolio）的共用規則：只能改自己的資料、送審時留下快照
# 依操作者核對作品集所屬關係，並建立送審快照。
from datetime import datetime, timezone

from flask import abort

from app.extensions import db
from app.models import (
    Portfolio,
    PortfolioGoalSnapshot,
    PortfolioSubmission,
    StudentProjectAssignment,
)


# 取出自己的一筆經歷（不是自己的就擋下）
# 讀寫的資料表：學習歷程成果
# 功能 S-38、S-39、S-40、S-43、S-44、S-66｜共用程式
def owned_portfolio(portfolio_id, actor):
    portfolio = db.session.get(Portfolio, portfolio_id)
    if not portfolio or portfolio.deleted_at:  # 學生刪除過的（只標記）當成不存在
        abort(404)
    if actor.role not in {"admin", "staff"} and portfolio.student_id != actor.id:
        # 12-28 大測試 S-14：別人的和不存在的回一樣的 404，從回應分不出「這個編號有人用」（和上傳檔的做法一致）
        abort(404)
    return portfolio


# 送審時把經歷內容另存一份快照（之後修改不影響送審版本）
# 讀寫的資料表：送審目標快照、成果送審版本、學生專題分派
# 功能 S-40｜共用程式
def create_submission_snapshot(portfolio, actor):
    if actor.role not in {"admin", "staff"} and portfolio.student_id != actor.id:
        abort(403)
    previous = portfolio.submissions[-1] if portfolio.submissions else None
    submission = PortfolioSubmission(
        portfolio=portfolio,
        version_no=(previous.version_no + 1) if previous else 1,
        previous_submission=previous,
        status="submitted",
        submitted_at=datetime.now(timezone.utc),
    )
    db.session.add(submission)
    assignment = StudentProjectAssignment.query.filter_by(student_id=portfolio.student_id, status="active").first()
    if assignment:
        for item in assignment.template.items:
            submission.goal_snapshots.append(
                PortfolioGoalSnapshot(
                    requirement_item_id=item.id,
                    title=item.title,
                    description=item.description,
                )
            )
    return submission
