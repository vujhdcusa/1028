"""修業科目表科目加「各學期學分」（2026-12-28 使用者：照科目表每個年級該修完多少，看學生有沒有落後）。

接在 k20261227b01 之後。只加一個可以空白的欄位，原有資料不受影響；舊資料是空的，學生頁會說「科目表還沒有各學期的資料」。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261228a01"
down_revision = "k20261227b01"
branch_labels = None
depends_on = None

TABLE, COLUMN = "curriculum_courses", "term_credits_json"


def _has():
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(TABLE) and COLUMN in {column["name"] for column in inspector.get_columns(TABLE)}


def upgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE) and not _has():
        op.add_column(TABLE, sa.Column(COLUMN, sa.JSON(), nullable=True))


def downgrade():
    if _has():
        op.drop_column(TABLE, COLUMN)
