"""缺曠合計加「誰匯入的」（2026-12-27 使用者：學生自己匯入的數字可以改，導師要看得出來）。

接在 k20261216a01 之後。只加一個可以空白的欄位，原有資料不受影響；舊資料是空的，畫面當成學生自己匯入。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261227a01"
down_revision = "k20261216a01"
branch_labels = None
depends_on = None

TABLE, COLUMN = "attendance_summaries", "source"


def _has():
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(TABLE) and COLUMN in {column["name"] for column in inspector.get_columns(TABLE)}


def upgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE) and not _has():
        op.add_column(TABLE, sa.Column(COLUMN, sa.String(10), nullable=True))


def downgrade():
    if _has():
        op.drop_column(TABLE, COLUMN)
