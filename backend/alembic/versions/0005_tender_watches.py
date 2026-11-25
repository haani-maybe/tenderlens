"""tracked tenders for deadline reminders

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-25 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tender_watches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('tender_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('sent_days', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['tender_id'], ['tenders.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'tender_id'),
    )
    op.create_index(op.f('ix_tender_watches_tender_id'), 'tender_watches', ['tender_id'], unique=False)
    op.create_index(op.f('ix_tender_watches_user_id'), 'tender_watches', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_tender_watches_user_id'), table_name='tender_watches')
    op.drop_index(op.f('ix_tender_watches_tender_id'), table_name='tender_watches')
    op.drop_table('tender_watches')
