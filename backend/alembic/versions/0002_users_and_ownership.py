"""users, firm owner, tender uploader

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-20 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('password_hash', sa.String(length=200), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )
    with op.batch_alter_table('firms') as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_firms_owner_id'), ['owner_id'], unique=False)
        batch_op.create_foreign_key('fk_firms_owner_id_users', 'users', ['owner_id'], ['id'])
    with op.batch_alter_table('tenders') as batch_op:
        batch_op.add_column(sa.Column('uploaded_by', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_tenders_uploaded_by'), ['uploaded_by'], unique=False)
        batch_op.create_foreign_key('fk_tenders_uploaded_by_users', 'users', ['uploaded_by'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('tenders') as batch_op:
        batch_op.drop_constraint('fk_tenders_uploaded_by_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_tenders_uploaded_by'))
        batch_op.drop_column('uploaded_by')
    with op.batch_alter_table('firms') as batch_op:
        batch_op.drop_constraint('fk_firms_owner_id_users', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_firms_owner_id'))
        batch_op.drop_column('owner_id')
    op.drop_table('users')
