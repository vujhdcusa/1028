# 定義學生送審資料的儲存結構。
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 portfolio_submissions：成果送審版本
# │ 存什麼：存放成果送審版本資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-18、S-40、T-08｜資料表
class PortfolioSubmission(db.Model):
    __tablename__ = "portfolio_submissions"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 成果識別碼
    portfolio_id = db.Column(db.Integer, db.ForeignKey("portfolios.id"), nullable=False, index=True)
    # 送審版本序號
    version_no = db.Column(db.Integer, nullable=False, default=1)
    # 前一版送審資料識別碼
    previous_submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="draft", index=True)
    # 送出時間
    submitted_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    portfolio = db.relationship("Portfolio", back_populates="submissions", foreign_keys=[portfolio_id])
    previous_submission = db.relationship("PortfolioSubmission", remote_side=[id], uselist=False)
    goal_snapshots = db.relationship("PortfolioGoalSnapshot", back_populates="submission", cascade="all, delete-orphan")
    evidence_links = db.relationship("SubmissionEvidence", back_populates="submission", cascade="all, delete-orphan")
    assignments = db.relationship("SubmissionAssignment", back_populates="submission", cascade="all, delete-orphan")
    review_results = db.relationship("ProjectReviewResult", back_populates="submission", cascade="all, delete-orphan")
    revision_records = db.relationship("ProjectRevisionRecord", back_populates="submission", cascade="all, delete-orphan")


# ┌ 資料表 portfolio_goal_snapshots：送審目標快照
# │ 存什麼：存放送審目標快照資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-40｜資料表
class PortfolioGoalSnapshot(db.Model):
    __tablename__ = "portfolio_goal_snapshots"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False)
    # 招生要求項目識別碼
    requirement_item_id = db.Column(db.Integer, db.ForeignKey("requirement_items.id"), nullable=True)
    # 成果或項目標題
    title = db.Column(db.String(150), nullable=False)
    # 說明文字
    description = db.Column(db.Text, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    submission = db.relationship("PortfolioSubmission", back_populates="goal_snapshots")


# ┌ 資料表 submission_evidence：送審證據關聯
# │ 存什麼：存放送審證據關聯資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class SubmissionEvidence(db.Model):
    __tablename__ = "submission_evidence"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False)
    # 佐證資料識別碼
    evidence_id = db.Column(db.Integer, db.ForeignKey("portfolio_evidence.id"), nullable=False)
    submission = db.relationship("PortfolioSubmission", back_populates="evidence_links")
    evidence = db.relationship("PortfolioEvidence")
