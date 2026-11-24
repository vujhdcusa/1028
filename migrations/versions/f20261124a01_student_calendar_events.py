"""學生自己新增的行事曆行程（分類、顏色、時間、跨天）。"""
from alembic import op
import sqlalchemy as sa

revision = "f20261124a01"
down_revision = "b502be58ff12"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("student_calendar_events"):
        return
    # 只有完整資料庫才有 users 表，外鍵只在那時加（與公告資料表的作法相同）
    user_fk = [sa.ForeignKey("users.id")] if inspector.has_table("users") else []
    op.create_table(
        "student_calendar_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("uid", sa.String(32), nullable=False, unique=True),
        sa.Column("student_id", sa.Integer(), *user_fk, nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("color", sa.String(12)),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("end_day", sa.Date()),
        sa.Column("start_time", sa.Time()),
        sa.Column("end_time", sa.Time()),
        sa.Column("note", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_student_calendar_events_student_id", "student_calendar_events", ["student_id"])


def downgrade():
    if sa.inspect(op.get_bind()).has_table("student_calendar_events"):
        op.drop_index("ix_student_calendar_events_student_id", table_name="student_calendar_events")
        op.drop_table("student_calendar_events")
