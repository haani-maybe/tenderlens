"""Column type for embeddings: a real pgvector `vector` column on PostgreSQL, a plain JSON list elsewhere (the SQLite
used by the tests). No fixed dimension, because local BGE-M3 vectors are 1024-wide and the hosted ones are 768; a column
holds one model's vectors at a time and `embedding_model` records which, so nothing compares vectors of different sizes."""
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import JSON
from sqlalchemy.types import TypeDecorator


class Embedding(TypeDecorator):
    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(VECTOR())
        return dialect.type_descriptor(JSON(none_as_null=True))

    def process_result_value(self, value, dialect):
        return None if value is None else [float(x) for x in value]  # always a plain list, never an array type
