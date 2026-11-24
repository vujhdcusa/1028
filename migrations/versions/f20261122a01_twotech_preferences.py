"""新增二技正式志願順序，保留超額的舊志願供學生選擇。"""

from collections import defaultdict

from alembic import op
import sqlalchemy as sa

revision = "f20261122a01"
down_revision = "f20261120b01"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if not inspector.has_table("student_targets"):
        return
    if any(column["name"] == "preference_rank" for column in inspector.get_columns("student_targets")):
        return
    op.add_column("student_targets", sa.Column("preference_rank", sa.Integer(), nullable=True))
    programs = connection.execute(sa.text("""
        SELECT id, program_code, admission_category
        FROM admission_rule_versions
        WHERE status = 'published'
        ORDER BY admission_year DESC, id
    """))
    newest = {}
    for program in programs:
        newest.setdefault(program.program_code, program)
    current = {program.id for program in newest.values() if program.admission_category != "插大（轉學考）"}
    grouped = defaultdict(list)
    rows = connection.execute(sa.text("""
        SELECT id, student_id, rule_version_id FROM student_targets
        ORDER BY student_id, selected_at, id
    """))
    for target in rows:
        if target.rule_version_id in current:
            grouped[target.student_id].append(target.id)
    ranks = [{"target_id": target_id, "preference": rank}
             for targets in grouped.values() if len(targets) <= 5
             for rank, target_id in enumerate(targets, start=1)]
    if ranks:
        connection.execute(sa.text("""
            UPDATE student_targets SET preference_rank = :preference WHERE id = :target_id
        """), ranks)


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("student_targets") and any(
        column["name"] == "preference_rank" for column in inspector.get_columns("student_targets")
    ):
        op.drop_column("student_targets", "preference_rank")
