"""cache chunk embeddings for hybrid retrieval

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-24 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tender_chunks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('tender_id', sa.Integer(), nullable=False),
        sa.Column('idx', sa.Integer(), nullable=False),
        sa.Column('embedding', sa.JSON(), nullable=False),
        sa.Column('embedding_model', sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(['tender_id'], ['tenders.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tender_id', 'idx'),
    )
    op.create_index(op.f('ix_tender_chunks_tender_id'), 'tender_chunks', ['tender_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_tender_chunks_tender_id'), table_name='tender_chunks')
    op.drop_table('tender_chunks')
