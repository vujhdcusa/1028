"""新增學生線上填的學校指定表件（2026-12-16 老師希望選學校時就能在系統上填；先做北商表 A）。

接在 k20261214a01 之後。只新增一張表，原有資料不受影響。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261216a01"
down_revision = "k20261214a01"
branch_labels = None
depends_on = None

TABLE = "student_school_forms"


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if TABLE in tables or not {"users", "admission_rule_versions"} <= tables:   # 只建了部分資料表的測試庫不處理
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("rule_version_id", sa.Integer(), sa.ForeignKey("admission_rule_versions.id"), nullable=False),
        sa.Column("form_key", sa.String(50), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("student_id", "rule_version_id", "form_key", name="uq_student_school_form"),
    )
    op.create_index("ix_student_school_forms_student_id", TABLE, ["student_id"])


def downgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE):
        op.drop_table(TABLE)
