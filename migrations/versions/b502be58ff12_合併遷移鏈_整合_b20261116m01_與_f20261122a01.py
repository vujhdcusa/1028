"""合併遷移鏈：整合 b20261116m01 與 f20261122a01

Revision ID: b502be58ff12
Revises: b20261116m01, f20261122a01
Create Date: 2026-11-24 11:05:04.120040

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b502be58ff12'
down_revision = ('b20261116m01', 'f20261122a01')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
