"""身分組：一個人可以有好幾種身分（導師兼代理主任），由管理員給（2026-11-28）。

現有的老師、科辦帳號各補一筆和目前身分相同的身分組。
"""
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = "h20261128a01"
down_revision = "g20261128a01"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "user_identities" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "user_identities",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("role", sa.String(20), nullable=False),
            sa.Column("job_title", sa.String(30), nullable=True),
            sa.Column("granted_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", "role", name="uq_user_identity_role"),
        )
        op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"])
    inspector = sa.inspect(bind)
    if "users" not in inspector.get_table_names() or not {"role", "job_title"} <= {
            column["name"] for column in inspector.get_columns("users")}:
        return  # 只跑部分遷移鏈的資料庫（例如測試）沒有完整的帳號表，不用補
    rows = bind.execute(sa.text(
        "SELECT u.id, u.role, u.job_title FROM users u WHERE u.role IN ('teacher', 'staff') "
        "AND NOT EXISTS (SELECT 1 FROM user_identities i WHERE i.user_id = u.id AND i.role = u.role)")).fetchall()
    for user_id, role, title in rows:
        bind.execute(sa.text("INSERT INTO user_identities (user_id, role, job_title, created_at) "
                             "VALUES (:u, :r, :t, :c)"), {"u": user_id, "r": role, "t": title, "c": datetime.utcnow()})


def downgrade():
    if "user_identities" not in sa.inspect(op.get_bind()).get_table_names():
        return
    op.drop_index("ix_user_identities_user_id", table_name="user_identities")
    op.drop_table("user_identities")
