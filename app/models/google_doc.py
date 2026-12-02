from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 autobiography_google_docs：自傳雲端文件連結
# │ 存什麼：學生自傳對應的 Google 文件與同步紀錄
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-09、S-10、S-66｜資料表
class AutobiographyGoogleDoc(db.Model):
    """學生把某個校系的自傳放到自己 My Drive 的那一份 Google 文件。

    只記文件 ID、連結和對應的自傳版本；Google 權杖不存在這裡（只放伺服器記憶體，見 google_docs_service）。
    同一位學生、同一個校系只有一份，之後再按「在 Google 文件中編輯」就開同一份。
    """

    __tablename__ = "autobiography_google_docs"
    __table_args__ = (db.UniqueConstraint("student_id", "program_id", name="uq_autobiography_google_doc"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 目標校系編號
    program_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    # 雲端檔案代碼
    google_file_id = db.Column(db.String(128), nullable=False)
    # 雲端檢視連結
    web_view_link = db.Column(db.String(500), nullable=False)
    # 依據版本編號
    based_on_output_id = db.Column(db.Integer, db.ForeignKey("learning_profile_outputs.id"), nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # 最後同步時間
    last_pulled_at = db.Column(db.DateTime, nullable=True)
    # 最後同步版本編號
    last_pulled_output_id = db.Column(db.Integer, db.ForeignKey("learning_profile_outputs.id"), nullable=True)


# ┌ 資料表 student_drive_folders：學生雲端資料夾
# │ 存什麼：學生在 Google 雲端硬碟的對應資料夾
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-09、S-10｜資料表
class StudentDriveFolder(db.Model):
    """學生雲端硬碟裡本系統建立的資料夾編號：「備審資料」一個，各校系一個（備審資料／校名_科系）。

    只建一次，之後重用；編號只是 Drive 上的 ID，不含檔案內容。
    folder_key：root 代表「備審資料」，program:<校系 id> 代表該校系的資料夾。
    """

    __tablename__ = "student_drive_folders"
    __table_args__ = (db.UniqueConstraint("student_id", "folder_key", name="uq_student_drive_folder"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 資料夾代碼
    folder_key = db.Column(db.String(40), nullable=False)
    # 雲端資料夾代碼
    google_folder_id = db.Column(db.String(128), nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
