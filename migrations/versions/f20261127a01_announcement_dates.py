"""科辦公告可附日期（主任、副主任發布，發布後進對象角色的行事曆）。"""
from alembic import op
import sqlalchemy as sa

revision = "f20261127a01"
down_revision = "f20261125a01"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("announcements")}
    with op.batch_alter_table("announcements") as batch:
        if "event_start" not in columns:
            batch.add_column(sa.Column("event_start", sa.Date(), nullable=True))
        if "event_end" not in columns:
            batch.add_column(sa.Column("event_end", sa.Date(), nullable=True))


def downgrade():
    with op.batch_alter_table("announcements") as batch:
        batch.drop_column("event_end")
        batch.drop_column("event_start")
