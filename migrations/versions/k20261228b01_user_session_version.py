"""使用者加「登入版本」（2026-12-28 大測試 X-01：登出後舊的登入 cookie 要失效）。

接在 k20261228a01 之後。只加一個預設 0 的整數欄位，原有帳號都是 0，算出來的登入指紋和以前一樣，不會被登出。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261228b01"
down_revision = "k20261228a01"
branch_labels = None
depends_on = None

TABLE, COLUMN = "users", "session_version"


def _has():
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(TABLE) and COLUMN in {column["name"] for column in inspector.get_columns(TABLE)}


def upgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE) and not _has():
        with op.batch_alter_table(TABLE) as batch:
            batch.add_column(sa.Column(COLUMN, sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    if _has():
        with op.batch_alter_table(TABLE) as batch:
            batch.drop_column(COLUMN)
