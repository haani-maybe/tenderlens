"""staff count, pre-bid reminders, checklist ticks, figures read from firm documents

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-27 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('firms') as batch:
        batch.add_column(sa.Column('staff_count', sa.Integer(), nullable=False, server_default='0'))
    with op.batch_alter_table('tender_watches') as batch:
        batch.add_column(sa.Column('sent_pre_bid', sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    with op.batch_alter_table('firm_documents') as batch:
        batch.add_column(sa.Column('facts', sa.JSON(), nullable=True))
    op.create_table(
        'checklist_ticks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('firm_id', sa.Integer(), nullable=False),
        sa.Column('tender_id', sa.Integer(), nullable=False),
        sa.Column('item_key', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['firm_id'], ['firms.id']),
        sa.ForeignKeyConstraint(['tender_id'], ['tenders.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('firm_id', 'tender_id', 'item_key'),
    )
    op.create_index(op.f('ix_checklist_ticks_firm_id'), 'checklist_ticks', ['firm_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_checklist_ticks_firm_id'), table_name='checklist_ticks')
    op.drop_table('checklist_ticks')
    with op.batch_alter_table('firm_documents') as batch:
        batch.drop_column('facts')
    with op.batch_alter_table('tender_watches') as batch:
        batch.drop_column('sent_pre_bid')
    with op.batch_alter_table('firms') as batch:
        batch.drop_column('staff_count')
