from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


# ┌ 資料表 student_admission_results：放榜結果
# │ 存什麼：每一所學校放榜後的結果（正取、備取第幾名、未錄取）、最後去哪一所報到、是誰填的
# │   志願序裡的學校用 rule_version_id；不在系統裡的學校（rule_version_id 空白）用 school_name、department_name、channel 自己寫
# │ 注意：source 是 student 表示學生自己回報、沒有核對；導師或科主任改過就變成 teacher／staff（已核對），學生不能再改
# │ 現場要改的話：改欄位要同時做「資料庫遷移」（migrations/），不能只改這個檔案
# 功能 S-63、T-25、F-30 放榜結果｜資料表
class StudentAdmissionResult(db.Model):
    """一位學生一所學校的放榜結果。"""

    __tablename__ = "student_admission_results"
    __table_args__ = (db.UniqueConstraint("student_id", "rule_version_id", name="uq_student_admission_result"),)

    RESULTS = {"admitted": "正取", "waitlist": "備取", "rejected": "未錄取"}
    SOURCES = {"student": "學生自己回報", "teacher": "導師已核對", "staff": "科主任已核對"}

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 志願序裡的校系；不在系統裡的學校是空白
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=True)
    # 不在系統裡的學校：校名、系名、招生管道（自己寫）
    school_name = db.Column(db.String(80), nullable=True)
    department_name = db.Column(db.String(80), nullable=True)
    channel = db.Column(db.String(40), nullable=True)
    # 結果：admitted 正取、waitlist 備取、rejected 未錄取
    result = db.Column(db.String(10), nullable=False)
    # 備取第幾名（只有備取才填）
    waitlist_rank = db.Column(db.Integer, nullable=True)
    # 備取後來有沒有遞補上
    promoted = db.Column(db.Boolean, nullable=False, default=False)
    # 是不是最後去報到的那一所（一位學生最多一所）
    enrolled = db.Column(db.Boolean, nullable=False, default=False)
    # 誰填的：student、teacher、staff
    source = db.Column(db.String(10), nullable=False, default="student")
    # 最後一次是誰改的、什麼時候
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    confirmed_at = db.Column(db.DateTime, nullable=False, default=_now)

    program = db.relationship("AdmissionProgram")

    @property
    def label(self):
        if self.result == "waitlist":
            text = "備取" + (f"第 {self.waitlist_rank} 名" if self.waitlist_rank else "")
            return text + ("（已遞補）" if self.promoted else "")
        return self.RESULTS.get(self.result, "")

    @property
    def got_in(self):
        """有沒有錄取資格：正取，或備取後遞補上。"""
        return self.result == "admitted" or (self.result == "waitlist" and self.promoted)

    @property
    def source_label(self):
        return self.SOURCES.get(self.source, self.SOURCES["student"])

    @property
    def school(self):
        return self.program.school_name if self.program else (self.school_name or "")

    @property
    def department(self):
        return self.program.department_name if self.program else (self.department_name or "")


# ┌ 資料表 student_outcomes：畢業後的去向
# │ 存什麼：一位學生一列；升學、就業、服役、準備考試、其他，加一句說明（例如公司名稱）
# 功能 S-63、T-25、F-30 放榜結果｜資料表
class StudentOutcome(db.Model):
    """畢業後的去向。"""

    __tablename__ = "student_outcomes"

    KINDS = {"study": "升學", "work": "就業", "military": "服役", "prepare": "準備考試或重考", "other": "其他"}

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    kind = db.Column(db.String(10), nullable=False)
    note = db.Column(db.String(120), nullable=True)
    source = db.Column(db.String(10), nullable=False, default="student")
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    @property
    def label(self):
        return self.KINDS.get(self.kind, "")
