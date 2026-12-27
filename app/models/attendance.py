from app.extensions import db


# ┌ 資料表 attendance_summaries：缺曠學期合計
# │ 存什麼：只存每學期的缺曠合計，不存每日明細；不送外部 AI
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-11、F-17、F-20、F-23、F-24、F-25、F-28、S-05、S-22、S-62、T-01、T-02｜資料表
# 功能 T-04、T-12、T-23｜資料表
class AttendanceSummary(db.Model):
    """One private, student-confirmed attendance summary per school term."""

    __tablename__ = "attendance_summaries"
    __table_args__ = (db.UniqueConstraint("student_id", "school_year", "semester",
                                          name="uq_attendance_student_term"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 學年度
    school_year = db.Column(db.Integer, nullable=False)
    # 學期
    semester = db.Column(db.Integer, nullable=False)
    # 缺曠合計
    totals = db.Column(db.JSON, nullable=False)
    # 誰匯入的（2026-12-27）：student＝學生自己匯入（數字可以自己改，沒有和學校核對）、staff＝科辦整批匯入；舊資料是空的，當成學生自己匯入
    source = db.Column(db.String(10), nullable=True)

    @property
    def source_label(self):
        return "科辦匯入" if self.source == "staff" else "學生自己匯入，未經學校核對"
