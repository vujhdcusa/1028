"""學生自己的選單排列（鉛筆功能，2026-11-29）：側欄、手機底部列、「我的檔案」泡泡的順序與隱藏項目。"""
from alembic import op
import sqlalchemy as sa

revision = "h20261129a01"
down_revision = "i20261129a01"  # 11-29 合併整合分支後接在身分組、備用密碼後面（原本接 g20261128a01，會分岔成兩個 head）
branch_labels = None
depends_on = None


def upgrade():
    if "user_nav_preferences" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "user_nav_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_user_nav_preferences_user_id", "user_nav_preferences", ["user_id"], unique=True)


def downgrade():
    op.drop_index("ix_user_nav_preferences_user_id", table_name="user_nav_preferences")
    op.drop_table("user_nav_preferences")
