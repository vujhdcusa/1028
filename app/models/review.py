# 保存導師審查相關欄位及歷史。
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 submission_assignments：送審教師分派
# │ 存什麼：存放送審教師分派資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 T-08｜資料表
class SubmissionAssignment(db.Model):
    __tablename__ = "submission_assignments"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 指派時間
    assigned_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    submission = db.relationship("PortfolioSubmission", back_populates="assignments")
    teacher = db.relationship("User", back_populates="review_assignments")


# ┌ 資料表 teacher_review_feedback：教師審查意見
# │ 存什麼：存放教師審查意見資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 T-08｜資料表
class TeacherReviewFeedback(db.Model):
    __tablename__ = "teacher_review_feedback"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False, index=True)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 補充或審查意見
    comment = db.Column(db.Text, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    submission = db.relationship("PortfolioSubmission")
    teacher = db.relationship("User")


# ┌ 資料表 project_review_results：專題審查結果
# │ 存什麼：存放專題審查結果資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-18｜資料表
class ProjectReviewResult(db.Model):
    __tablename__ = "project_review_results"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False)
    # 記錄者的使用者識別碼
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 審查決定
    decision = db.Column(db.String(30), nullable=False)
    # 補充或審查意見
    comment = db.Column(db.Text, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    submission = db.relationship("PortfolioSubmission", back_populates="review_results")
    recorded_by = db.relationship("User", foreign_keys=[recorded_by_id])
    revision_records = db.relationship("ProjectRevisionRecord", back_populates="review_result", cascade="all, delete-orphan")


# ┌ 資料表 project_revision_records：專題修正紀錄
# │ 存什麼：存放專題修正紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-18｜資料表
class ProjectRevisionRecord(db.Model):
    __tablename__ = "project_revision_records"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 審查結果識別碼
    review_result_id = db.Column(db.Integer, db.ForeignKey("project_review_results.id"), nullable=True)
    # 送審版本識別碼
    submission_id = db.Column(db.Integer, db.ForeignKey("portfolio_submissions.id"), nullable=False)
    # 待處理問題
    issue = db.Column(db.Text, nullable=False)
    # 問題處理結果
    resolution = db.Column(db.Text, nullable=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="open")
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    review_result = db.relationship("ProjectReviewResult", back_populates="revision_records")
    submission = db.relationship("PortfolioSubmission", back_populates="revision_records")
