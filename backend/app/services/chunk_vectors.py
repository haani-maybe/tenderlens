"""Per-tender chunk embeddings, computed once on first use and cached in the tender_chunks table."""
from sqlalchemy.orm import Session

from ..ai.gateway import AIGateway
from ..models import Tender, TenderChunk
from .retrieval import chunk_pages

BATCH = 64


def ensure_chunk_vectors(db: Session, tender: Tender, gateway: AIGateway) -> bool:
    """Make sure tender_chunks holds this tender's current chunk vectors (embedding them once if not).
    False if they cannot be had (no embedding model, API down). Does not load the vectors: search them with
    services.vectors.nearest_chunks, which runs inside the database."""
    mid = gateway.embed_model_id
    if not mid:
        return False
    n = len(chunk_pages(tender.pages or []))
    if not n:
        return False
    if db.query(TenderChunk).filter_by(tender_id=tender.id, embedding_model=mid).count() == n:
        return True
    return _embed_and_store(db, tender, gateway, mid) is not None


def chunk_vectors(db: Session, tender: Tender, gateway: AIGateway) -> list[list[float]] | None:
    """Vectors for chunk_pages(tender.pages) as Python lists, or None if they cannot be had."""
    mid = gateway.embed_model_id
    if not ensure_chunk_vectors(db, tender, gateway):
        return None
    rows = (db.query(TenderChunk).filter_by(tender_id=tender.id, embedding_model=mid)
            .order_by(TenderChunk.idx).all())
    return [r.embedding for r in rows]


def _embed_and_store(db: Session, tender: Tender, gateway: AIGateway, mid: str) -> list[list[float]] | None:
    chunks = chunk_pages(tender.pages or [])
    try:
        vecs: list[list[float]] = []
        for i in range(0, len(chunks), BATCH):
            vecs += gateway.embed([c["text"] for c in chunks[i:i + BATCH]], "document")
    except Exception:
        return None
    if len(vecs) != len(chunks):
        return None
    db.query(TenderChunk).filter_by(tender_id=tender.id).delete()  # drop vectors from an older model
    db.add_all(TenderChunk(tender_id=tender.id, idx=i, embedding=v, embedding_model=mid) for i, v in enumerate(vecs))
    db.commit()
    return vecs
