"""學期回顧草稿與改善建議（只存匿名彙總數字）。"""
from alembic import op
import sqlalchemy as sa

revision = "f20261125a01"
down_revision = "f20261124b01"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    has_users = inspector.has_table("users")

    def user_fk():  # 每個欄位要用新的外鍵物件
        return [sa.ForeignKey("users.id")] if has_users else []

    if not inspector.has_table("term_reviews"):
        op.create_table(
            "term_reviews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("scope_key", sa.String(40), nullable=False),
            sa.Column("scope_label", sa.String(120), nullable=False),
            sa.Column("term_label", sa.String(40), nullable=False),
            sa.Column("created_by_id", sa.Integer(), *user_fk(), nullable=False),
            sa.Column("mode", sa.String(8), nullable=False),
            sa.Column("provider", sa.String(30)),
            sa.Column("stats_json", sa.JSON(), nullable=False),
            sa.Column("content_json", sa.JSON(), nullable=False),
            sa.Column("run_log_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_term_reviews_scope_key", "term_reviews", ["scope_key"])
    if not inspector.has_table("term_review_suggestions"):
        op.create_table(
            "term_review_suggestions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("review_id", sa.Integer(), sa.ForeignKey("term_reviews.id"), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("text", sa.String(300), nullable=False),
            sa.Column("reason", sa.String(300), nullable=False),
            sa.Column("status", sa.String(12), nullable=False),
            sa.Column("owner_id", sa.Integer(), *user_fk()),
            sa.Column("due_date", sa.Date()),
            sa.Column("decided_by_id", sa.Integer(), *user_fk()),
            sa.Column("decided_at", sa.DateTime()),
        )
        op.create_index("ix_term_review_suggestions_review_id", "term_review_suggestions", ["review_id"])


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("term_review_suggestions"):
        op.drop_table("term_review_suggestions")
    if inspector.has_table("term_reviews"):
        op.drop_table("term_reviews")
