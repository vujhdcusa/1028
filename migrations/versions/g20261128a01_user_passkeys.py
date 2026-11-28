"""通行金鑰（FIDO2／WebAuthn）：第二步驗證的另一種方式（2026-11-28，風險評鑑 R2、R3）。"""
from alembic import op
import sqlalchemy as sa

revision = "g20261128a01"
down_revision = "f20261127a01"
branch_labels = None
depends_on = None


def upgrade():
    if "user_passkeys" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "user_passkeys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("credential_id", sa.String(512), nullable=False, unique=True),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("sign_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("rp_id", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_user_passkeys_user_id", "user_passkeys", ["user_id"])


def downgrade():
    op.drop_index("ix_user_passkeys_user_id", table_name="user_passkeys")
    op.drop_table("user_passkeys")
