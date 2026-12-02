from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


MATCH_FILTER_CATEGORIES = ("department", "region", "level", "eligible")


# ┌ 資料表 match_filter_options：校系篩選選項
# │ 存什麼：找校系頁面的篩選條件選項
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-02、S-48｜資料表
class MatchFilterOption(db.Model):
    """管理員維護的排行篩選選項（科系、地區、學制、資格），學生端排行頁只顯示啟用中的。"""

    __tablename__ = "match_filter_options"
    __table_args__ = (
        db.UniqueConstraint("category", "value", name="uq_match_filter_category_value"),
    )

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 資料類別
    category = db.Column(db.String(30), nullable=False, index=True)
    # 顯示名稱
    label = db.Column(db.String(100), nullable=False)
    # 設定值
    value = db.Column(db.String(100), nullable=False)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    @db.validates("category")
    def validate_category(self, key, value):
        if value not in MATCH_FILTER_CATEGORIES:
            raise ValueError(f"Invalid category: {value}")
        return value

    @classmethod
    def active_options(cls, category):
        return (
            cls.query.filter_by(category=category, is_active=True)
            .order_by(cls.sort_order, cls.id)
            .all()
        )
