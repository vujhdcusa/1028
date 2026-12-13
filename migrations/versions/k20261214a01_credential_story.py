"""證照加兩欄自傳材料：準備時最難的地方、學到什麼（2026-12-14 使用者：上傳時就能填，不要等寫自傳才問）。

接在 k20261213a01 之後。兩欄都可以空白，原有證照不受影響。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261214a01"
down_revision = "k20261213a01"
branch_labels = None
depends_on = None

TABLE = "credential_records"


def _columns():
    """目前有哪些欄位；資料庫沒有證照表（例如只建了部分資料表的測試庫）回傳 None，不處理。"""
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(TABLE)} if inspector.has_table(TABLE) else None


def upgrade():
    existing = _columns()
    if existing is None:
        return
    for name in ("challenge", "learned"):
        if name not in existing:
            op.add_column(TABLE, sa.Column(name, sa.String(500), nullable=True))


def downgrade():
    existing = _columns()
    if existing is None:
        return
    for name in ("learned", "challenge"):
        if name in existing:
            op.drop_column(TABLE, name)
