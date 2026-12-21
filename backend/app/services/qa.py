from ..ai.gateway import AIGateway
from ..config import settings
from .extraction import find_quote_page
from .retrieval import BM25_WEIGHT, bm25_search, by_page, chunk_pages, fuse, hybrid_search

# Passages sent to the answer model. 5 missed answers buried on busy pages (hit rate 0.72 vs 0.89 at 8 on our 18 questions).
ANSWER_PASSAGES = 8
NOT_STATED = "Not stated in the document."
# A document this short is sent whole: it is about what ANSWER_PASSAGES passages would send anyway, and picking from it
# only loses text (a one-page notice lost the table holding its bid security).
WHOLE_DOCUMENT_CHARS = 8000


def search_words(question: str, gateway: AIGateway) -> str:
    """The question plus the same thing in the words a tender would use ("raise queries" -> "clarification"): keyword
    search finds nothing when the two share no words. The question alone if rewording is off or fails."""
    if not settings.qa_rewrite:
        return question
    try:
        return f"{question} {gateway.rewrite_question(question)}".strip()
    except Exception:
        return question


def retrieve(question: str, pages: list[str], gateway: AIGateway, chunk_vecs: list[list[float]] | None = None,
             dense=None) -> list[dict]:
    """Hybrid (BM25 + embeddings) when chunk vectors (or a `dense` search function) are given and the query embeds;
    otherwise BM25 alone. `dense(query_vector, k)` returns [(chunk index, similarity)], best first: in the app it is a
    SQL query in the database, so the vectors never have to be loaded into Python. A short document is returned whole."""
    if sum(map(len, pages)) <= WHOLE_DOCUMENT_CHARS:
        return [{"page": n, "text": p.strip(), "score": 1.0} for n, p in enumerate(pages, start=1) if p.strip()]
    chunks = chunk_pages(pages)
    words = search_words(question, gateway)  # for keyword search; embeddings handle rewording by themselves
    if dense is not None:
        try:
            qvec = gateway.embed([question], "query")[0]
            ranked = [{**chunks[i], "score": round(s, 4)} for i, s in dense(qvec, 20) if i < len(chunks)]
            fused = fuse([bm25_search(words, chunks, 20), ranked], 40, weights=[BM25_WEIGHT, 1.0])
            return by_page(fused, chunks, ANSWER_PASSAGES)
        except Exception:
            pass  # embedding service or vector search down: keyword search still works
    elif chunk_vecs and len(chunk_vecs) == len(chunks):
        try:
            qvec = gateway.embed([question], "query")[0]
            return hybrid_search(words, chunks, chunk_vecs, qvec, ANSWER_PASSAGES)
        except Exception:
            pass  # embedding service down: keyword search still works
    return by_page(bm25_search(words, chunks, len(chunks)), chunks, ANSWER_PASSAGES)


def ask(question: str, pages: list[str], gateway: AIGateway, chunk_vecs: list[list[float]] | None = None,
        dense=None) -> dict:
    passages = retrieve(question, pages, gateway, chunk_vecs, dense)
    if not passages:
        return {"answer": NOT_STATED, "citations": []}
    try:
        raw = gateway.answer_question(question, passages)
    except Exception:
        return {"answer": "The answer service is unavailable. Showing the closest passages instead.",
                "citations": [], "passages": passages[:3]}
    # Keep only citations whose quote really appears in the document, correcting a miscounted page number.
    cites = []
    for c in raw.get("citations", []):
        if isinstance(c.get("page"), int):
            page = find_quote_page(str(c.get("quote", "")), c["page"], pages)
            if page is not None:
                cites.append({**c, "page": page})
    answer = str(raw.get("answer", "")).strip()
    if not cites or not answer:
        return {"answer": NOT_STATED, "citations": []}
    return {"answer": answer, "citations": cites}
