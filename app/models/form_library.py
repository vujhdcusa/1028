"""表單下載區（UC-28／F-53）：科辦上架的表單、分類與每一版的檔案。

版本發布後不能覆寫：改內容就新增一版，學生與老師下載的一定是最新版，舊版留在後台。
收件（學生繳回）2026-10-09 暫停，本版沒有收件的表。
"""
from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 form_categories：表單分類
# │ 存什麼：表單下載區的分類
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-13、F-11、F-12、F-13｜資料表
class FormCategory(db.Model):
    """科辦自訂的分類；不能刪除，只能停用（停用後底下的表單學生老師看不到）。"""

    __tablename__ = "form_categories"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 名稱
    name = db.Column(db.String(50), nullable=False, unique=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    items = db.relationship("FormItem", back_populates="category", order_by="FormItem.title")


# ┌ 資料表 form_items：表單項目
# │ 存什麼：表單下載區的各份表單與開放對象
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-14、F-11、F-12、F-13、F-17｜資料表
class FormItem(db.Model):
    __tablename__ = "form_items"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 分類編號
    category_id = db.Column(db.Integer, db.ForeignKey("form_categories.id"), nullable=False, index=True)
    # 成果或項目標題
    title = db.Column(db.String(100), nullable=False)
    # 說明文字
    description = db.Column(db.Text, nullable=True)
    # 開放學生
    open_to_students = db.Column(db.Boolean, nullable=False, default=False)
    # 開放教師
    open_to_teachers = db.Column(db.Boolean, nullable=False, default=False)
    # 是否發布
    is_published = db.Column(db.Boolean, nullable=False, default=True, index=True)
    # 學校網站上的原始連結（選填）。學校網站改版後連結常失效，科辦或管理員按「檢查連結」會更新下面三欄。
    source_url = db.Column(db.String(500), nullable=True)
    link_status = db.Column(db.String(20), nullable=True)  # ok 正常／broken 失效／unsure 無法確認；還沒檢查是空的
    link_detail = db.Column(db.String(100), nullable=True)  # 給科辦看的原因，例如「HTTP 404」「連線逾時」
    # 連結檢查時間
    link_checked_at = db.Column(db.DateTime, nullable=True)
    # 建立人
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 2026-11-13：表單由代理從學校網站抓（agent）或科辦手動上架（manual）；上架要主任或副主任核准
    origin = db.Column(db.String(20), nullable=False, default="manual", server_default="manual")
    # 核准人
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 核准時間
    approved_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    category = db.relationship("FormCategory", back_populates="items")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])

    @property
    def review_state(self):
        """上架中／待核准上架／已下架。"""
        if self.is_published:
            return "published"
        return "unpublished" if self.approved_at else "pending"
    versions = db.relationship("FormItemVersion", back_populates="item", order_by="FormItemVersion.version_no")

    @property
    def latest_version(self):
        return self.versions[-1] if self.versions else None


# ┌ 資料表 form_item_versions：表單檔案版本
# │ 存什麼：同一份表單每次上傳的檔案版本
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-11、F-13、F-14｜資料表
class FormItemVersion(db.Model):
    """一版的檔案。程式裡沒有任何修改這張表既有資料的路徑。"""

    __tablename__ = "form_item_versions"
    __table_args__ = (db.UniqueConstraint("item_id", "version_no", name="uq_form_item_version"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 簡章項目編號
    item_id = db.Column(db.Integer, db.ForeignKey("form_items.id"), nullable=False, index=True)
    # 送審版本序號
    version_no = db.Column(db.Integer, nullable=False)
    # 檔案儲存路徑
    file_path = db.Column(db.String(500), nullable=False)
    # 原始檔名
    original_filename = db.Column(db.String(255), nullable=False)
    # 檔案大小
    file_size = db.Column(db.Integer, nullable=False)
    # 檔案雜湊值
    file_sha256 = db.Column(db.String(64), nullable=False)
    # 補充備註
    note = db.Column(db.String(200), nullable=True)
    # 上傳人
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    item = db.relationship("FormItem", back_populates="versions")
    uploaded_by = db.relationship("User")
