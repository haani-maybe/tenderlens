from ..ai.gateway import AIGateway
from .extraction import quote_on_page
from .retrieval import bm25_search, chunk_pages, hybrid_search

NOT_STATED = "Not stated in the document."


def retrieve(question: str, pages: list[str], gateway: AIGateway, chunk_vecs: list[list[float]] | None = None) -> list[dict]:
    """Hybrid (BM25 + embeddings) when chunk vectors are given and the query embeds; otherwise BM25 alone."""
    chunks = chunk_pages(pages)
    if chunk_vecs and len(chunk_vecs) == len(chunks):
        try:
            qvec = gateway.embed([question], "query")[0]
            return hybrid_search(question, chunks, chunk_vecs, qvec)
        except Exception:
            pass  # embedding service down: keyword search still works
    return bm25_search(question, chunks)


def ask(question: str, pages: list[str], gateway: AIGateway, chunk_vecs: list[list[float]] | None = None) -> dict:
    passages = retrieve(question, pages, gateway, chunk_vecs)
    if not passages:
        return {"answer": NOT_STATED, "citations": []}
    try:
        raw = gateway.answer_question(question, passages)
    except Exception:
        return {"answer": "The answer service is unavailable. Showing the closest passages instead.",
                "citations": [], "passages": passages[:3]}
    # Keep only citations whose quote really appears on the cited page.
    cites = [c for c in raw.get("citations", [])
             if isinstance(c.get("page"), int) and quote_on_page(str(c.get("quote", "")), c["page"], pages)]
    answer = str(raw.get("answer", "")).strip()
    if not cites or not answer:
        return {"answer": NOT_STATED, "citations": []}
    return {"answer": answer, "citations": cites}
