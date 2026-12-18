"""Paper text for the flow reading page

Revision ID: flow_papers_v1
Revises: sealed_park_v1
"""
from alembic import op
import sqlalchemy as sa

revision = "flow_papers_v1"
down_revision = "sealed_park_v1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "flow_papers",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("blocks", sa.JSON(), nullable=False),
        sa.Column("pdf", sa.LargeBinary()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("flow_papers")
