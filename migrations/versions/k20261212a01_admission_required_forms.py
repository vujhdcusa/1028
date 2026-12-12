"""簡章指定表件：新增 admission_required_forms（2026-12-12 指導老師：備審要照各校簡章附錄的格式）。

接在 k20261202d01（技優簡章附錄二對照表）之後。一列是某個志願的一份指定表件：
表件名稱、簡章附錄編號、簡章頁序、由誰填寫、是否必繳、官方下載網址。
只建表，不放資料；資料用 scripts/import_required_forms.py 從 CSV 匯入。
還沒有資料的志願照舊：北商資管 116 仍用 app/services/admission_required_forms.py 內建的表 A、表 B。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261212a01"
down_revision = "k20261202d01"
branch_labels = None
depends_on = None

TABLE = "admission_required_forms"
INDEX = "ix_admission_required_forms_rule_version_id"
STATUS_INDEX = "ix_admission_required_forms_status"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rule_version_id", sa.Integer(), sa.ForeignKey("admission_rule_versions.id"), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("appendix_ref", sa.String(50), nullable=True),
        sa.Column("prospectus_page", sa.Integer(), nullable=True),
        sa.Column("filled_by", sa.String(20), nullable=False, server_default="student"),
        sa.Column("is_required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("download_url", sa.Text(), nullable=True),
        sa.Column("official_page_url", sa.String(500), nullable=True),
        sa.Column("note", sa.String(255), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
        sa.Column("data_origin", sa.String(20), nullable=False, server_default="manual"),
    )
    op.create_index(INDEX, TABLE, ["rule_version_id"])
    op.create_index(STATUS_INDEX, TABLE, ["status"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        return
    op.drop_index(STATUS_INDEX, table_name=TABLE)
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)
