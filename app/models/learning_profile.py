from datetime import datetime, timezone

from app.extensions import db
from app.services import file_preview


def _utcnow():
    return datetime.now(timezone.utc)


_GRADE_NUMBERS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}


def grade_number(grade_level):
    """把組員確認頁的年級文字（「三年級」或「3年級」）換成 1～5；看不懂就回傳 None。"""
    text = (grade_level or "").strip()
    if text.endswith("年級") and len(text) == 3:
        return _GRADE_NUMBERS.get(text[0])
    return None


# ┌ 資料表 source_documents：原始文件
# │ 存什麼：存放原始文件資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 52 個功能），改欄位前一定要跑完整測試｜資料表
class SourceDocument(db.Model):
    """A private source file supplied by a student for learning-profile analysis."""

    __tablename__ = "source_documents"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 擁有者識別碼
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 文件類型
    document_type = db.Column(db.String(30), nullable=False, index=True)
    # 顯示名稱
    display_name = db.Column(db.String(255), nullable=False)
    # 檔案儲存路徑
    file_path = db.Column(db.String(500), nullable=False)
    # 檔案 SHA-256 雜湊值
    sha256 = db.Column(db.String(64), nullable=False, index=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="uploaded", index=True)
    # 12-02 使用者：PDF、圖片掃成橫的或倒的，學生在確認頁按「向左轉／向右轉」選的方向（順時針 0、90、180、270 度）。
    # 不改原始檔；顯示、縮圖與重新辨識時才照這個角度轉。
    page_rotation = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    owner = db.relationship("User", back_populates="source_documents")
    extraction = db.relationship(
        "DocumentExtraction", back_populates="source_document", uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def extension(self):
        return file_preview.extension(self.display_name)

    @property
    def preview_kind(self):
        """"image"、"pdf" 或 None（不能預覽）。"""
        return file_preview.preview_kind(self.display_name)


# ┌ 資料表 document_extractions：文件辨識結果
# │ 存什麼：存放文件辨識結果資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-36、S-06、S-07、S-15、S-31｜資料表
class DocumentExtraction(db.Model):
    """Provider output kept separately from a student's confirmed records."""

    __tablename__ = "document_extractions"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 來源文件識別碼
    source_document_id = db.Column(
        db.Integer, db.ForeignKey("source_documents.id"), nullable=False, unique=True
    )
    # AI 服務供應者
    provider = db.Column(db.String(50), nullable=False)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="pending", index=True)
    # 工作結果（JSON 格式）
    result_json = db.Column(db.JSON, nullable=True)
    # 錯誤訊息
    error_message = db.Column(db.Text, nullable=True)
    # 確認時間
    confirmed_at = db.Column(db.DateTime, nullable=True)
    # 確認者的使用者識別碼
    confirmed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    source_document = db.relationship("SourceDocument", back_populates="extraction")
    confirmed_by = db.relationship("User", foreign_keys=[confirmed_by_id])


# ┌ 資料表 learning_course_records：課程與成績紀錄
# │ 存什麼：存放課程與成績紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 56 個功能），改欄位前一定要跑完整測試｜資料表
class LearningCourseRecord(db.Model):
    """A course record that the student has reviewed and confirmed."""

    __tablename__ = "learning_course_records"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 來源文件識別碼
    source_document_id = db.Column(db.Integer, db.ForeignKey("source_documents.id"), nullable=True, index=True)
    # 學年度
    school_year = db.Column(db.Integer, nullable=True)
    # 學期
    semester = db.Column(db.String(20), nullable=True)
    # 年級
    grade_level = db.Column(db.String(20), nullable=True)
    # 課程名稱
    course_name = db.Column(db.String(150), nullable=False)
    # 正規化後的課程名稱
    normalized_course_name = db.Column(db.String(150), nullable=False, index=True)
    # 學分數
    credits = db.Column(db.Integer, nullable=True)
    # 課程成績
    score = db.Column(db.Integer, nullable=True)
    # 成績單中的狀態標記
    status_mark = db.Column(db.String(10), nullable=True)
    # 補考學期
    makeup_season = db.Column(db.String(10), nullable=True)
    course_mark = db.Column(db.String(4), nullable=True)  # 成績單「選課別」：必／選；讀不到為空
    # 學生選擇不放進備審（2026-11-12）；簡章規定必備的類別仍會放，見 services/package_exclusion.py
    excluded_from_package = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # 資料確認狀態
    confirmation_status = db.Column(db.String(30), nullable=False, default="confirmed", index=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    student = db.relationship("User", foreign_keys=[student_id])
    source_document = db.relationship("SourceDocument")

    @property
    def is_score(self):
        return self.score is not None

    @property
    def year_for_placement(self):
        """放進「我的五年」用的年級或民國學年度：先用 school_year，沒有就用組員確認頁的 grade_level。"""
        return self.school_year if self.school_year is not None else grade_number(self.grade_level)

    @property
    def acquisition_status(self):
        if self.status_mark in {"抵", "免"}:
            return "pending_rule_confirmation"
        if self.status_mark == "補":
            return "makeup_record"
        if self.score is None:
            return "unclassified"
        return "passed" if self.score >= 60 else "not_passed"


# ┌ 資料表 course_rules：課程與畢業規則
# │ 存什麼：存放課程與畢業規則資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-01、S-15、S-59、S-60｜資料表
class CourseRule(db.Model):
    """A school-year-scoped curriculum rule maintained by an administrator."""

    __tablename__ = "course_rules"
    __table_args__ = (
        db.UniqueConstraint("school_year", "normalized_course_name", name="uq_course_rule_year_name"),
    )

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學年度
    school_year = db.Column(db.Integer, nullable=False, index=True)
    # 課程名稱
    course_name = db.Column(db.String(150), nullable=False)
    # 正規化後的課程名稱
    normalized_course_name = db.Column(db.String(150), nullable=False)
    # 資料類別
    category = db.Column(db.String(50), nullable=False)
    # 課程規則類型
    requirement_type = db.Column(db.String(30), nullable=False)
    # 學分數
    credits = db.Column(db.Integer, nullable=True)
    # 課程能力領域
    ability_domain = db.Column(db.String(100), nullable=True)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)


# ┌ 資料表 credential_records：證照成果
# │ 存什麼：存放證照成果資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 57 個功能），改欄位前一定要跑完整測試｜資料表
class CredentialRecord(db.Model):
    """A student-confirmed certificate or credential extracted from a source document."""

    __tablename__ = "credential_records"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 來源文件識別碼
    source_document_id = db.Column(db.Integer, db.ForeignKey("source_documents.id"), nullable=True, index=True)
    # 證照名稱
    credential_name = db.Column(db.String(200), nullable=False)
    # 證照級別
    level = db.Column(db.String(50), nullable=True)
    # 證照核發機構
    issuing_organization = db.Column(db.String(150), nullable=True)
    # 證照發證日期
    issue_date = db.Column(db.Date, nullable=True)
    # 資料類別
    category = db.Column(db.String(100), nullable=True)
    # 自傳材料：準備時最難的地方、怎麼解決（12-14，學生上傳時選填）
    challenge = db.Column(db.String(500), nullable=True)
    # 自傳材料：考這張證照學到什麼（12-14，學生上傳時選填）
    learned = db.Column(db.String(500), nullable=True)
    # 學生選擇不放進備審（2026-11-12）；簡章規定必備的類別仍會放，見 services/package_exclusion.py
    excluded_from_package = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # 資料確認狀態
    confirmation_status = db.Column(db.String(30), nullable=False, default="confirmed", index=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    student = db.relationship("User", foreign_keys=[student_id])
    source_document = db.relationship("SourceDocument")


# ┌ 資料表 learning_profile_outputs：學習歷程產出
# │ 存什麼：存放學習歷程產出資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 59 個功能），改欄位前一定要跑完整測試｜資料表
class LearningProfileOutput(db.Model):
    """A generated, versioned output with the rule and record IDs used to produce it."""

    __tablename__ = "learning_profile_outputs"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 產出文件類型
    output_type = db.Column(db.String(50), nullable=False, index=True)
    # 產出內容 JSON
    content_json = db.Column(db.JSON, nullable=False)
    # 產生草稿時的來源資料快照 JSON
    source_snapshot_json = db.Column(db.JSON, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    student = db.relationship("User", foreign_keys=[student_id])


# 2026-12-02 使用者決定：辨識結果存進資料庫前，遮掉讀到的身分證字號與出生日期（app/services/pii_mask.py）。
# 掛在模型上，不論從辨識背景工作、確認頁、重新辨識還是獎懲匯入存檔，都會經過這裡。
from sqlalchemy import event as _event  # noqa: E402


@_event.listens_for(DocumentExtraction, "before_insert")
@_event.listens_for(DocumentExtraction, "before_update")
def _mask_extraction_pii(_mapper, _connection, target):
    if target.result_json:
        from app.services.pii_mask import mask_result
        masked = mask_result(target.result_json)
        if masked != target.result_json:
            target.result_json = masked
