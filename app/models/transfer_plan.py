"""插大自填目標（B18）：學生自己登錄轉學考的校系、簡章、考科與日期，系統依考期倒數與考科進度算準備度。

各校轉學考每年改、格式不一，不由系統維護全國資料（使用者 2026-11-13 決定學生自填）。
不提供實體刪除：學生不用的目標改成封存（archived），老師修正會寫進 audit_logs。
"""

from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ┌ 資料表 transfer_plans：轉學考計畫
# │ 存什麼：學生的轉學考目標學校與準備計畫
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-47、T-10、T-12｜資料表
class TransferPlan(db.Model):
    __tablename__ = "transfer_plans"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 學校名稱
    school_name = db.Column(db.String(100), nullable=False)
    # 科系名稱
    department_name = db.Column(db.String(100), nullable=False)
    entry_grade = db.Column(db.Integer, nullable=True)  # 插入年級：2 或 3
    admission_year = db.Column(db.Integer, nullable=False)  # 簡章的民國學年度
    # 簡章網址
    brochure_url = db.Column(db.String(500), nullable=True)
    # 報名開始
    apply_start = db.Column(db.Date, nullable=True)
    # 報名截止
    apply_end = db.Column(db.Date, nullable=True)
    # 考試日期
    exam_date = db.Column(db.Date, nullable=True)
    # 補充備註
    note = db.Column(db.Text, nullable=True)
    # 導師備註
    teacher_note = db.Column(db.Text, nullable=True)
    # 是否封存
    archived = db.Column(db.Boolean, nullable=False, default=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    # 最後修改人
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    student = db.relationship("User", foreign_keys=[student_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])
    subjects = db.relationship(
        "TransferPlanSubject", back_populates="plan", cascade="all, delete-orphan",
        order_by="TransferPlanSubject.sort_order",
    )


# ┌ 資料表 transfer_plan_subjects：轉學考準備科目
# │ 存什麼：轉學考計畫中每一科的準備進度
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-47、T-12｜資料表
class TransferPlanSubject(db.Model):
    __tablename__ = "transfer_plan_subjects"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 轉學考計畫編號
    plan_id = db.Column(db.Integer, db.ForeignKey("transfer_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    # 名稱
    name = db.Column(db.String(60), nullable=False)
    progress = db.Column(db.Integer, nullable=False, default=0)  # 學生自評 0–100
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    plan = db.relationship("TransferPlan", back_populates="subjects")
