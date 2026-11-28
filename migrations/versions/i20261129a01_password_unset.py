"""只用學校 Google 登入的帳號：記下系統密碼還沒設定，本人可直接設備用密碼（2026-11-29）。"""
from alembic import op
import sqlalchemy as sa

revision = "i20261129a01"
down_revision = "h20261128a01"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "users" not in inspector.get_table_names():
        return
    if "password_unset" not in {column["name"] for column in inspector.get_columns("users")}:
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("password_unset", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if "users" not in inspector.get_table_names() or "password_unset" not in {
            column["name"] for column in inspector.get_columns("users")}:
        return
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_unset")
