"""學校名錄（2026-11-13）：地區、縣市、座標與網站，給目標校系頁的分區選單、台灣地圖與學校卡片用。

學校名稱和 admission_rule_versions.school_name 對應（簡章上的校名）。管理員在「學校資料」頁維護。
"""
from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 schools：學校
# │ 存什麼：二技學校的基本資料、所在地與官方網址
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-26、A-27、C-06、S-36、S-45、S-47、S-48、S-49、S-50、S-53｜資料表
class School(db.Model):
    __tablename__ = "schools"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 名稱
    name = db.Column(db.String(100), nullable=False, unique=True)
    region = db.Column(db.String(10), nullable=False)  # 北部／中部／南部／東部／離島
    # 縣市
    city = db.Column(db.String(20), nullable=True)
    # 緯度
    latitude = db.Column(db.Float, nullable=True)
    # 經度
    longitude = db.Column(db.Float, nullable=True)
    # 學校網址
    website_url = db.Column(db.String(500), nullable=True)
    # 招生網址
    admission_url = db.Column(db.String(500), nullable=True)
    checked_on = db.Column(db.Date, nullable=True)  # 資料最後人工確認的日期
    links_checked_at = db.Column(db.DateTime, nullable=True)  # 系統最後自動檢查連結的時間
    # 連結問題
    link_problems = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    department_links = db.relationship("SchoolDepartmentLink", back_populates="school", cascade="all, delete-orphan",
                                       order_by="SchoolDepartmentLink.department_name")


# ┌ 資料表 school_department_links：學校系所連結
# │ 存什麼：各學校系所的官方網頁連結
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-26、A-27｜資料表
class SchoolDepartmentLink(db.Model):
    """一所學校一個科系的介紹網址（科系名稱用簡章上的寫法）。"""

    __tablename__ = "school_department_links"
    __table_args__ = (db.UniqueConstraint("school_id", "department_name", name="uq_school_department"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學校編號
    school_id = db.Column(db.Integer, db.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    # 科系名稱
    department_name = db.Column(db.String(100), nullable=False)
    # 來源網址
    url = db.Column(db.String(500), nullable=False)

    school = db.relationship("School", back_populates="department_links")
