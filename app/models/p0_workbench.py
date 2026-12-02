# 定義工作檯相關資料的儲存結構。
from datetime import datetime, timezone
from app.extensions import db

def _utcnow():
    return datetime.now(timezone.utc)

# ┌ 資料表 consent_records：個資處理同意紀錄
# │ 存什麼：存放個資處理同意紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-15｜資料表
class ConsentRecord(db.Model):
    __tablename__ = "consent_records"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 來源文件識別碼
    source_document_id = db.Column(db.Integer, db.ForeignKey("source_documents.id"), nullable=False, index=True)
    # 個資處理目的
    purpose = db.Column(db.String(100), nullable=False)
    # 個資遮蔽規則版本
    mask_version = db.Column(db.String(50), nullable=False)
    # 同意時間
    agreed_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 撤回時間
    revoked_at = db.Column(db.DateTime, nullable=True)

    def revoke(self):
        self.revoked_at = _utcnow()

# ┌ 資料表 puzzle_pieces：學習歷程拼圖項目
# │ 存什麼：存放學習歷程拼圖項目資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class PuzzlePiece(db.Model):
    __tablename__ = "puzzle_pieces"
    __table_args__ = (
        db.UniqueConstraint("student_id", "piece_key", name="uq_puzzle_piece_student_key"),
    )
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 拼圖項目鍵值
    piece_key = db.Column(db.String(50), nullable=False)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="empty")
    # 下一步引導內容
    guidance = db.Column(db.Text, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    @db.validates("piece_key")
    def validate_piece_key(self, key, value):
        valid_keys = {"course", "work", "credential_skill", "competition_activity", "project", "internship", "reflection", "next_step"}
        if value not in valid_keys:
            raise ValueError(f"Invalid piece_key: {value}")
        return value

# ┌ 資料表 puzzle_evidence：拼圖證據關聯
# │ 存什麼：存放拼圖證據關聯資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class PuzzleEvidence(db.Model):
    __tablename__ = "puzzle_evidence"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 拼圖項目識別碼
    piece_id = db.Column(db.Integer, db.ForeignKey("puzzle_pieces.id"), nullable=False, index=True)
    # 佐證資料類型
    evidence_type = db.Column(db.String(50), nullable=False)
    # 佐證資料識別碼
    evidence_id = db.Column(db.Integer, nullable=False)
    # 確認時間
    confirmed_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

# ┌ 資料表 editable_drafts：編輯草稿
# │ 存什麼：存放編輯草稿資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class EditableDraft(db.Model):
    __tablename__ = "editable_drafts"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 草稿類型
    draft_type = db.Column(db.String(50), nullable=False)
    # 內容
    content = db.Column(db.Text, nullable=False)
    # 產生草稿時的來源資料快照 JSON
    source_snapshot_json = db.Column(db.JSON, nullable=False)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="draft")
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

# ┌ 資料表 api_key_metadata：外部 API 金鑰資訊
# │ 存什麼：存放外部 API 金鑰資訊資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class ApiKeyMetadata(db.Model):
    __tablename__ = "api_key_metadata"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 金鑰使用模式
    mode = db.Column(db.String(30), nullable=False)
    # 金鑰末四碼
    last_four = db.Column(db.String(4), nullable=False)
    # 撤回時間
    revoked_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

# ┌ 資料表 public_sources：公開資料來源
# │ 存什麼：存放公開資料來源資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-36｜資料表
class PublicSource(db.Model):
    __tablename__ = "public_sources"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 名稱
    name = db.Column(db.String(150), nullable=False)
    # 來源網址
    url = db.Column(db.String(500), nullable=False)
    # 資料來源類型
    source_type = db.Column(db.String(50), nullable=False)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=True)

# ┌ 資料表 public_source_snapshots：公開來源檢查快照
# │ 存什麼：存放公開來源檢查快照資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07｜資料表
class PublicSourceSnapshot(db.Model):
    __tablename__ = "public_source_snapshots"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 資料來源識別碼
    source_id = db.Column(db.Integer, db.ForeignKey("public_sources.id"), nullable=False, index=True)
    # 來源內容的 SHA-256 雜湊值
    content_hash = db.Column(db.String(64), nullable=False)
    # 來源抓取時間
    fetched_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

# ┌ 資料表 public_source_changes：公開來源變更
# │ 存什麼：存放公開來源變更資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-36｜資料表
class PublicSourceChange(db.Model):
    __tablename__ = "public_source_changes"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 來源快照識別碼
    snapshot_id = db.Column(db.Integer, db.ForeignKey("public_source_snapshots.id"), nullable=False, index=True)
    # 變更類型
    change_type = db.Column(db.String(30), nullable=False)
    # 來源變更差異 JSON
    diff_json = db.Column(db.JSON, nullable=False)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="candidate")

# ┌ 資料表 public_source_publications：公開來源發布紀錄
# │ 存什麼：存放公開來源發布紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class PublicSourcePublication(db.Model):
    __tablename__ = "public_source_publications"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 來源快照識別碼
    snapshot_id = db.Column(db.Integer, db.ForeignKey("public_source_snapshots.id"), nullable=False, unique=True)
    # 發布者的使用者識別碼
    published_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 發布時間
    published_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
