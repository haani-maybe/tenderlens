"""Similarity search over stored embeddings. On PostgreSQL the cosine distance is computed inside the database with
pgvector's `<=>` operator; on SQLite (the tests) the same answers are computed in Python. Vectors from different
embedding models are never compared: every query filters on `embedding_model` first."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models import Tender, TenderChunk
from .embeddings import cosine


def _is_postgres(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def _literal(vec: list[float]) -> str:
    """pgvector's text form, bound as a parameter and cast in the query: '[0.1,0.2,...]'."""
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def tender_similarities(db: Session, vec: list[float] | None, model: str | None, tender_ids: list[int]) -> dict[int, float]:
    """Cosine similarity between `vec` and each tender's embedding, for tenders embedded by the same `model` (a missing
    model tag only matches another missing tag, as before).
    Tenders with no (or another model's) embedding are simply absent from the result."""
    if not vec or not tender_ids:
        return {}
    if _is_postgres(db):
        rows = db.execute(
            text("SELECT id, 1 - (embedding <=> CAST(:q AS vector)) FROM tenders "
                 "WHERE embedding IS NOT NULL AND embedding_model IS NOT DISTINCT FROM :m AND id = ANY(:ids)"),
            {"q": _literal(vec), "m": model, "ids": list(tender_ids)}).all()
        return {int(i): float(s) for i, s in rows}
    same_model = Tender.embedding_model.is_(None) if model is None else Tender.embedding_model == model
    rows = db.query(Tender.id, Tender.embedding).filter(Tender.id.in_(tender_ids), same_model,
                                                        Tender.embedding.isnot(None)).all()
    return {i: cosine(vec, e) for i, e in rows if e}


def nearest_chunks(db: Session, tender_id: int, model: str, vec: list[float], k: int) -> list[tuple[int, float]]:
    """The `k` chunks of one tender closest to `vec`, as (chunk index, cosine similarity), best first."""
    if _is_postgres(db):
        rows = db.execute(
            text("SELECT idx, 1 - (embedding <=> CAST(:q AS vector)) AS sim FROM tender_chunks "
                 "WHERE tender_id = :t AND embedding_model = :m ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"),
            {"q": _literal(vec), "t": tender_id, "m": model, "k": k}).all()
        return [(int(i), float(s)) for i, s in rows]
    rows = db.query(TenderChunk.idx, TenderChunk.embedding).filter_by(tender_id=tender_id, embedding_model=model).all()
    scored = sorted(((i, cosine(vec, e)) for i, e in rows), key=lambda x: -x[1])
    return scored[:k]
