"""延畢生標示：student_profiles 加 deferred_graduation（2026-11-29）。

延畢生不掛班，由科主任、副主任代替導師確認送審；名單、全年級檢視、學生詳細頁顯示「延畢」。
"""
from alembic import op
import sqlalchemy as sa

revision = "j20261129a01"
down_revision = "h20261129a01"
branch_labels = None
depends_on = None


def _columns(inspector):
    return {column["name"] for column in inspector.get_columns("student_profiles")}


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "student_profiles" not in inspector.get_table_names():
        return
    if "deferred_graduation" not in _columns(inspector):
        with op.batch_alter_table("student_profiles") as batch:
            batch.add_column(sa.Column("deferred_graduation", sa.Boolean(), nullable=False,
                                       server_default=sa.false()))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if "student_profiles" not in inspector.get_table_names() or "deferred_graduation" not in _columns(inspector):
        return
    with op.batch_alter_table("student_profiles") as batch:
        batch.drop_column("deferred_graduation")
