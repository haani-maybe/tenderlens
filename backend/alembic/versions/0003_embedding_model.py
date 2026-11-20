"""record which model made each embedding

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-21 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('firms') as batch_op:
        batch_op.add_column(sa.Column('embedding_model', sa.String(length=100), nullable=True))
    with op.batch_alter_table('tenders') as batch_op:
        batch_op.add_column(sa.Column('embedding_model', sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('tenders') as batch_op:
        batch_op.drop_column('embedding_model')
    with op.batch_alter_table('firms') as batch_op:
        batch_op.drop_column('embedding_model')
