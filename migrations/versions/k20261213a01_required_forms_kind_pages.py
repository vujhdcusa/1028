"""簡章指定表件：加「表件用途」與「空白表在簡章第幾頁」（2026-12-13 使用者：各校附錄由 Agent 去找）。

接在 k20261212a01 之後。只加兩個欄位，原有資料一律視為備審要交的表。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261213a01"
down_revision = "k20261212a01"
branch_labels = None
depends_on = None

TABLE = "admission_required_forms"


def _columns():
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade():
    existing = _columns()
    if "kind" not in existing:
        op.add_column(TABLE, sa.Column("kind", sa.String(20), nullable=False, server_default="portfolio"))
    if "form_pages" not in existing:
        op.add_column(TABLE, sa.Column("form_pages", sa.String(20), nullable=True))


def downgrade():
    existing = _columns()
    for name in ("form_pages", "kind"):
        if name in existing:
            op.drop_column(TABLE, name)
