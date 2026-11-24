from datetime import datetime, timezone

from app.extensions import db


class StudentCalendarEvent(db.Model):
    """學生自己新增的行事曆行程。只有本人看得到，不進 ICS 訂閱，也不送外部 AI。"""
    __tablename__ = "student_calendar_events"

    id = db.Column(db.Integer, primary_key=True)
    uid = db.Column(db.String(32), nullable=False, unique=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(16), nullable=False)
    color = db.Column(db.String(12), nullable=True)  # 空值＝用分類預設色
    day = db.Column(db.Date, nullable=False)
    end_day = db.Column(db.Date, nullable=True)  # 空值＝單日
    start_time = db.Column(db.Time, nullable=True)
    end_time = db.Column(db.Time, nullable=True)
    note = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
