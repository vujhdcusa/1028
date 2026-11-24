"""行事曆行程新增「所屬目標校系」與出處網址、簡章頁碼。"""
from alembic import op
import sqlalchemy as sa

revision = "f20261124b01"
down_revision = "f20261124a01"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("student_calendar_events"):
        return
    existing = {column["name"] for column in inspector.get_columns("student_calendar_events")}
    with op.batch_alter_table("student_calendar_events") as batch:
        if "target_id" not in existing:
            batch.add_column(sa.Column("target_id", sa.Integer()))
        if "source_url" not in existing:
            batch.add_column(sa.Column("source_url", sa.String(500)))
        if "source_page" not in existing:
            batch.add_column(sa.Column("source_page", sa.Integer()))
    if "target_id" not in existing:
        op.create_index("ix_student_calendar_events_target_id", "student_calendar_events", ["target_id"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("student_calendar_events"):
        return
    existing = {column["name"] for column in inspector.get_columns("student_calendar_events")}
    if "target_id" in existing:
        op.drop_index("ix_student_calendar_events_target_id", table_name="student_calendar_events")
    with op.batch_alter_table("student_calendar_events") as batch:
        for name in ("target_id", "source_url", "source_page"):
            if name in existing:
                batch.drop_column(name)
