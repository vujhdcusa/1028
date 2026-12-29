from datetime import datetime, timezone

from sqlalchemy.ext.hybrid import hybrid_property

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 graduation_cases：畢業門檻案件
# │ 存什麼：學生畢業門檻的缺漏項目與處理進度
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-15、S-22、T-02、T-03、T-10｜資料表
class GraduationCase(db.Model):
    """畢業缺口案件；只做提醒與追蹤，不代表學校正式審核結果。"""

    __tablename__ = "graduation_cases"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # gap / data_needed / inquiry
    case_type = db.Column(db.String(20), nullable=False)
    # gap：檢核項目；data_needed：certificates / credits；inquiry：general
    item = db.Column(db.String(40), nullable=False)
    # pending / in_progress / awaiting_verification / closed
    status = db.Column(db.String(30), nullable=False, default="pending")
    # improved / no_gap / None
    close_reason = db.Column(db.String(20), nullable=True)
    # 初始缺少數量
    initial_amount = db.Column(db.Integer, nullable=True)
    # 目前缺少數量
    current_amount = db.Column(db.Integer, nullable=True)
    # 單位
    unit = db.Column(db.String(20), nullable=True)
    # 認定依據
    basis = db.Column(db.String(255), nullable=False, default="")
    # 詳細說明
    detail = db.Column(db.Text, nullable=False, default="")
    # 開啟中的案件用 student:item:type 防重複；結案後設為 NULL（唯一欄位允許多個 NULL）
    open_key = db.Column(db.String(80), nullable=True, unique=True)
    # 前一案件編號
    previous_case_id = db.Column(db.Integer, db.ForeignKey("graduation_cases.id"), nullable=True)
    # 最近一次同步看到的判斷結果：缺口案件存 gap / met / progress；資料補充案件存 insufficient / sufficient。
    # 同步只在結果「轉變」時動作，避免蓋掉人工送出、退回或結案。
    last_result = db.Column(db.String(30), nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    # 結案時間
    closed_at = db.Column(db.DateTime, nullable=True)
    # 結案人
    closed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    student = db.relationship("User", foreign_keys=[student_id])
    closed_by = db.relationship("User", foreign_keys=[closed_by_id])
    previous_case = db.relationship("GraduationCase", remote_side=[id], foreign_keys=[previous_case_id])

    @property
    def number(self):
        """案件編號，例如 G-000123。"""
        return f"G-{self.id:06d}"

    @property
    def is_open(self):
        return self.status != "closed"

    @property
    def improved_pending(self):
        """11-09 以前留下來、停在待核對的舊案件，而且最近一次同步看到的資料已改善（下次同步會自動結案）。"""
        return (self.status == "awaiting_verification" and self.case_type != "inquiry"
                and self.last_result not in ("gap", "insufficient"))

    @classmethod
    def open_key_for(cls, student_id, item, case_type):
        return f"{student_id}:{item}:{case_type}"


# ┌ 資料表 graduation_case_events：畢業門檻案件歷程
# │ 存什麼：畢業門檻案件每次狀態或數量變更的紀錄
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-15、T-10｜資料表
class GraduationCaseEvent(db.Model):
    """案件事件紀錄；actor_id 為空代表系統。"""

    __tablename__ = "graduation_case_events"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 案件編號
    case_id = db.Column(db.Integer, db.ForeignKey("graduation_cases.id"), nullable=False, index=True)
    # 操作人
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # created / student_note / teacher_note / started / submitted / recalculated /
    # auto_closed / teacher_closed / data_changed（11-09 起）；舊資料另有 auto_verify / verified / rejected / closed_no_gap
    event_type = db.Column(db.String(30), nullable=False)
    # 原狀態
    from_status = db.Column(db.String(30), nullable=True)
    # 新狀態
    to_status = db.Column(db.String(30), nullable=True)
    # 變更前數量
    amount_before = db.Column(db.Integer, nullable=True)
    # 變更後數量
    amount_after = db.Column(db.Integer, nullable=True)
    # 補充備註
    note = db.Column(db.Text, nullable=False, default="")
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    case = db.relationship("GraduationCase", backref=db.backref("events", lazy="dynamic"))
    actor = db.relationship("User", foreign_keys=[actor_id])


# ┌ 資料表 notifications：通知
# │ 存什麼：系統發給使用者的站內通知
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-33、A-35、A-42、C-04、C-12、C-15、C-16、C-17、C-18、C-21、C-23、F-03｜資料表
# 功能 F-05、F-07、F-09、F-15、F-20、F-29、S-12、S-15、S-31、S-59、S-70、T-02｜資料表
# 功能 T-04、T-09、T-12、T-18、T-19、T-22｜資料表
class Notification(db.Model):
    """站內通知；同一接收者對同一事件只會有一筆。

    畢業缺口案件的通知有 case_id 與 event_id；其他通知（例如電子獎狀核准或退回）兩者為空，
    改用 link 存要開啟的站內網址。
    """

    __tablename__ = "notifications"
    __table_args__ = (db.UniqueConstraint("recipient_id", "event_id", name="uq_notification_recipient_event"),
                      db.UniqueConstraint("recipient_id", "notify_key", name="uq_notification_recipient_key"))

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 收件人
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 事件編號
    event_id = db.Column(db.Integer, db.ForeignKey("graduation_case_events.id"), nullable=True)
    # 通知內容
    message = db.Column(db.String(255), nullable=False, default="")
    # 各學期預警、檢核日期倒數這類沒有案件事件的提醒，用這個鍵去重（同一人同一鍵只通知一次）
    notify_key = db.Column(db.String(120), nullable=True)
    link = db.Column(db.String(255), nullable=True)  # 站內路徑，例如 /certificates/3；只接受 / 開頭
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # 讀取時間
    read_at = db.Column(db.DateTime, nullable=True)

    recipient = db.relationship("User", foreign_keys=[recipient_id])
    event = db.relationship("GraduationCaseEvent")

    # 第三正規化（2026-11-13）：案件由事件決定（通知 → 事件 → 案件），不另存 case_id。
    # 用 hybrid_property：物件上讀得到，查詢時 filter_by(case_id=…) 也會轉成子查詢
    @hybrid_property
    def case_id(self):
        return self.event.case_id if self.event else None

    @case_id.expression
    def case_id(cls):
        return (db.select(GraduationCaseEvent.case_id).where(GraduationCaseEvent.id == cls.event_id)
                .scalar_subquery())

    @property
    def case(self):
        return self.event.case if self.event else None
