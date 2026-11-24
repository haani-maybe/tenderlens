"""Per-tender chunk embeddings, computed once on first use and cached in the tender_chunks table."""
from sqlalchemy.orm import Session

from ..ai.gateway import AIGateway
from ..models import Tender, TenderChunk
from .retrieval import chunk_pages

BATCH = 64


def chunk_vectors(db: Session, tender: Tender, gateway: AIGateway) -> list[list[float]] | None:
    """Vectors for chunk_pages(tender.pages), or None if they cannot be had (no embedding model, API down)."""
    mid = gateway.embed_model_id
    if not mid:
        return None
    chunks = chunk_pages(tender.pages or [])
    if not chunks:
        return None
    rows = (db.query(TenderChunk).filter_by(tender_id=tender.id, embedding_model=mid)
            .order_by(TenderChunk.idx).all())
    if len(rows) == len(chunks):
        return [r.embedding for r in rows]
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
