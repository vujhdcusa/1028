"""管理員確認後套用的頁面文字／顏色設定（2026-12-01）。"""

from alembic import op
import sqlalchemy as sa


revision = "k20261201a01"
down_revision = "j20261129a01"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "developer_overrides" in inspector.get_table_names():
        return
    op.create_table(
        "developer_overrides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("selector", sa.String(length=500), nullable=False),
        sa.Column("replacement_text", sa.String(length=80), nullable=True),
        sa.Column("text_color", sa.String(length=7), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("path", "selector", name="uq_developer_override_target"),
    )
    op.create_index("ix_developer_overrides_path", "developer_overrides", ["path"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if "developer_overrides" not in inspector.get_table_names():
        return
    op.drop_index("ix_developer_overrides_path", table_name="developer_overrides")
    op.drop_table("developer_overrides")
