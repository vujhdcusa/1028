"""收藏與志願序分開：student_targets 加 is_favorite（2026-12-02 使用者定案）。

收藏（is_favorite=1）：不設上限，只代表喜歡、想看看，不能產生備審與自傳、不能送導師。
志願序（is_favorite=0）：二技最多 5 所、有先後順序（preference_rank），只有這些能產生備審與自傳並送導師。
5 所是系統規則（保護導師審閱量），不是簡章規定。插大維持原本的獨立清單，不受影響。

資料轉換：已經有超過 5 所二技目標的學生，依原本順序（preference_rank，再依加入時間）前 5 所留在志願序並重新編 1～5，
其餘改成收藏（preference_rank 清空）。舊學年度與插大的目標不動。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261202a01"
down_revision = "j20261129a01"
branch_labels = None
depends_on = None

LIMIT = 5
TRANSFER_CATEGORY = "插大（轉學考）"


def _columns(inspector):
    return {column["name"] for column in inspector.get_columns("student_targets")}


def _split_existing(bind):
    programs = bind.execute(sa.text(
        "SELECT id, program_code, admission_year, admission_category FROM admission_rule_versions "
        "WHERE status = 'published'")).fetchall()
    newest = {}
    for row in sorted(programs, key=lambda r: -(r.admission_year or 0)):
        newest.setdefault(row.program_code, row)
    active = {row.id for row in newest.values() if row.admission_category != TRANSFER_CATEGORY}
    if not active:
        return
    targets = bind.execute(sa.text(
        "SELECT id, student_id, rule_version_id, preference_rank, selected_at FROM student_targets")).fetchall()
    by_student = {}
    for row in targets:
        if row.rule_version_id in active:
            by_student.setdefault(row.student_id, []).append(row)
    for rows in by_student.values():
        rows.sort(key=lambda r: (r.preference_rank is None, r.preference_rank or 0, str(r.selected_at or ""), r.id))
        for index, row in enumerate(rows, start=1):
            if index <= LIMIT:
                bind.execute(sa.text("UPDATE student_targets SET preference_rank = :rank, is_favorite = :fav "
                                     "WHERE id = :id"), {"rank": index, "fav": False, "id": row.id})
            else:
                bind.execute(sa.text("UPDATE student_targets SET preference_rank = NULL, is_favorite = :fav "
                                     "WHERE id = :id"), {"fav": True, "id": row.id})


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "student_targets" not in inspector.get_table_names():
        return
    if "is_favorite" not in _columns(inspector):
        # 直接加欄位（不用 batch）：SQLite 的 batch 會重建整張表、要讀 users 外鍵，空的遷移鏈沒有 users 會失敗
        op.add_column("student_targets", sa.Column("is_favorite", sa.Boolean(), nullable=False,
                                                   server_default=sa.text("0")))
    if "admission_rule_versions" in inspector.get_table_names():
        _split_existing(bind)


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if "student_targets" not in inspector.get_table_names() or "is_favorite" not in _columns(inspector):
        return
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE student_targets DROP COLUMN is_favorite")  # SQLite 3.35 起支援
    else:
        op.drop_column("student_targets", "is_favorite")
