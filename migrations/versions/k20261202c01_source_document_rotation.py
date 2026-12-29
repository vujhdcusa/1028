"""成績單、證照上傳檔的方向：source_documents 新增 page_rotation（2026-12-02）。

接在 k20261202b01（忘記密碼驗證碼）之後。學生在確認頁按「向左轉／向右轉」選的方向（順時針 0、90、180、270 度），
顯示與重新辨識時照這個角度轉；不改原始檔。只新增一個有預設值的欄位，既有資料都是 0。
"""
from alembic import op
import sqlalchemy as sa

revision = "k20261202c01"
down_revision = "k20261202b01"
branch_labels = None
depends_on = None

TABLE = "source_documents"
COLUMN = "page_rotation"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    # 舊資料庫的 source_documents 是 db.create_all 建的，遷移鏈裡沒有建表；沒有這張表就不用加
    if TABLE not in inspector.get_table_names():
        return
    if COLUMN in {column["name"] for column in inspector.get_columns(TABLE)}:
        return
    op.add_column(TABLE, sa.Column(COLUMN, sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        return
    if COLUMN not in {column["name"] for column in inspector.get_columns(TABLE)}:
        return
    # 不用 batch：SQLite 的 batch 會重建整張表，要先讀到外鍵指向的 users，從零建的資料庫沒有那張表
    op.drop_column(TABLE, COLUMN)
