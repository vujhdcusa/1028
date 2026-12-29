"""修業科目表版本（2026-11-09）：代理從資管科網頁抓 PDF、程式解析，管理員確認後才生效。

status：
- candidate：解析與檢查都通過，等管理員確認（學生、畢業門檻還不會用）。
- check_failed：解析出來的數字對不上，不能確認；留著讓管理員看原因。
- published：管理員確認，畢業門檻改用這一版。同一入學年度只會有一版 published。
- superseded：被同年度較新的確認版本取代。
- rejected：管理員不採用。
"""
from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


# ┌ 資料表 curriculum_versions：課程規劃版本
# │ 存什麼：各入學年度的課程規劃表版本與學分統計
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-09、A-36、C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28｜資料表
# 功能 S-22、S-25、S-26、S-36、S-45、S-48、S-49、S-53、S-59、S-60、T-02、T-03｜資料表
# 功能 T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜資料表
class CurriculumVersion(db.Model):
    __tablename__ = "curriculum_versions"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=False, index=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="candidate", index=True)
    # 官方或外部來源網址
    source_url = db.Column(db.String(500), nullable=False)
    # 檔案雜湊值
    file_sha256 = db.Column(db.String(64), nullable=False, index=True)
    # 總學分
    total_credits = db.Column(db.Integer, nullable=True)
    # 必修學分
    required_credits = db.Column(db.Integer, nullable=True)
    # 選修學分
    elective_credits = db.Column(db.Integer, nullable=True)
    # 檢查結果
    checks_json = db.Column(db.JSON, nullable=True)
    # 來源變更差異 JSON
    diff_json = db.Column(db.JSON, nullable=True)
    # 備註
    notes_json = db.Column(db.JSON, nullable=True)
    # 摘要
    summary = db.Column(db.Text, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    # 審查者的使用者識別碼
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 審查時間
    reviewed_at = db.Column(db.DateTime, nullable=True)

    courses = db.relationship("CurriculumCourse", back_populates="version", cascade="all, delete-orphan",
                              order_by="CurriculumCourse.sort_order")
    reviewed_by = db.relationship("User")

    @property
    def checks_ok(self):
        return bool(self.checks_json) and all(check.get("ok") for check in self.checks_json)


# ┌ 資料表 curriculum_courses：課程規劃科目
# │ 存什麼：課程規劃表中的每一門科目
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-09、S-59、S-60｜資料表
class CurriculumCourse(db.Model):
    __tablename__ = "curriculum_courses"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 課程規劃版本編號
    version_id = db.Column(db.Integer, db.ForeignKey("curriculum_versions.id"), nullable=False, index=True)
    # 資料類別
    category = db.Column(db.String(20), nullable=True)
    # 名稱
    name = db.Column(db.String(100), nullable=False)
    # 英文名稱
    english_name = db.Column(db.String(200), nullable=True)
    # 學分數
    credits = db.Column(db.Integer, nullable=False, default=0)
    # 時數
    hours = db.Column(db.Integer, nullable=False, default=0)
    # 補充備註
    note = db.Column(db.String(100), nullable=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # 各學期學分：長度 10 的整數清單，依序專一上到專五下；PDF 讀不到就是空的（2026-12-28 照年級看進度用）
    term_credits_json = db.Column(db.JSON(none_as_null=True), nullable=True)

    version = db.relationship("CurriculumVersion", back_populates="courses")
