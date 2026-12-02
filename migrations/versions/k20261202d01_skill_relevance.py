"""技優簡章附錄二對照表：新增 admission_skill_relevance（2026-12-02 使用者要求）。

接在 k20261202c01（上傳檔方向）之後。一列是附錄二的一格：招生類別、職類（類科）、相關程度、印的頁碼與 PDF 頁序。
只建表，不放資料；資料由 app/content/technical_bonus_relevance_116.json 匯入
（flask --app run import-skill-relevance，展示站 scripts/run_demo.py 啟動時自動匯入）。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261202d01"
down_revision = "k20261202c01"
branch_labels = None
depends_on = None

TABLE = "admission_skill_relevance"
INDEX = "ix_skill_relevance_year_category"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_year", sa.Integer(), nullable=False),
        sa.Column("category_code", sa.String(10), nullable=False),
        sa.Column("category_name", sa.String(50), nullable=False),
        sa.Column("category_key", sa.String(50), nullable=False),
        sa.Column("qualification", sa.String(30), nullable=False),
        sa.Column("item_code", sa.String(10), nullable=True),
        sa.Column("item_name", sa.String(255), nullable=False),
        sa.Column("relevance", sa.String(20), nullable=False),
        sa.Column("printed_page", sa.Integer(), nullable=False),
        sa.Column("pdf_page", sa.Integer(), nullable=False),
        sa.Column("continued_pdf_page", sa.Integer(), nullable=True),
    )
    op.create_index(INDEX, TABLE, ["school_year", "category_key"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        return
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)
