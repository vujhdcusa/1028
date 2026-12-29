"""忘記密碼的信箱驗證碼：新增 password_reset_codes 資料表（2026-12-02）。

接在 k20261202a01（收藏與志願序，claude/p1202-favorites 分支，本分支放了一份相同內容方便測試）之後。

只存加鹽雜湊，不存原碼；見 app/models/password_reset.py。只新增資料表，不改既有資料。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261202b01"
down_revision = "k20261202a01"
branch_labels = None
depends_on = None

TABLE = "password_reset_codes"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("salt", sa.String(length=32), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_password_reset_codes_user_id", TABLE, ["user_id"])
    op.create_index("ix_password_reset_codes_created_at", TABLE, ["created_at"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        return
    op.drop_index("ix_password_reset_codes_created_at", table_name=TABLE)
    op.drop_index("ix_password_reset_codes_user_id", table_name=TABLE)
    op.drop_table(TABLE)
