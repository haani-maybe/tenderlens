"""store embeddings as pgvector vectors on PostgreSQL

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-25 22:00:00

On PostgreSQL the three JSON embedding columns become `vector` (no fixed dimension; the existing numbers are kept).
On SQLite (tests) nothing changes: the models use a JSON-backed type there.
"""
from alembic import op


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

COLUMNS = (("firms", "embedding"), ("tenders", "embedding"), ("tender_chunks", "embedding"))


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    for table, col in COLUMNS:
        # JSON null (an old way of storing "no embedding") becomes SQL NULL; arrays go through their text form.
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN {col} TYPE vector "
            f"USING CASE WHEN {col} IS NULL OR {col}::text = 'null' THEN NULL ELSE ({col}::text)::vector END"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table, col in COLUMNS:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE json USING to_json({col}::real[])")
