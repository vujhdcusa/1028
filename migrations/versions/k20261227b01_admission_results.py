"""新增放榜結果與畢業去向（2026-12-27 使用者：選完學校沒有地方記有沒有上榜；導師、科主任要能改，也要統計）。

接在 k20261216a01 之後。只新增兩張表，原有資料不受影響。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261227b01"
down_revision = "k20261227a01"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if not {"users", "admission_rule_versions"} <= tables:   # 只建了部分資料表的測試庫不處理
        return
    if "student_admission_results" not in tables:
        op.create_table(
            "student_admission_results",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("rule_version_id", sa.Integer(), sa.ForeignKey("admission_rule_versions.id"), nullable=True),
            sa.Column("school_name", sa.String(80), nullable=True),
            sa.Column("department_name", sa.String(80), nullable=True),
            sa.Column("channel", sa.String(40), nullable=True),
            sa.Column("result", sa.String(10), nullable=False),
            sa.Column("waitlist_rank", sa.Integer(), nullable=True),
            sa.Column("promoted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("enrolled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("source", sa.String(10), nullable=False, server_default="student"),
            sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("confirmed_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("student_id", "rule_version_id", name="uq_student_admission_result"),
        )
        op.create_index("ix_student_admission_results_student_id", "student_admission_results", ["student_id"])
    if "student_outcomes" not in tables:
        op.create_table(
            "student_outcomes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
            sa.Column("kind", sa.String(10), nullable=False),
            sa.Column("note", sa.String(120), nullable=True),
            sa.Column("source", sa.String(10), nullable=False, server_default="student"),
            sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )


def downgrade():
    for table in ("student_outcomes", "student_admission_results"):
        if sa.inspect(op.get_bind()).has_table(table):
            op.drop_table(table)
