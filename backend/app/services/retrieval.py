"""Retrieval over page chunks: BM25 keyword search, dense (embedding) search, and hybrid fusion of the two."""
import math
import re
from collections import Counter

STOP = {"the", "a", "an", "of", "to", "in", "is", "are", "be", "for", "and", "or", "on", "by", "this",
        "that", "with", "as", "it", "at", "what", "which", "can", "do", "does", "how", "i", "we", "must"}


def tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in STOP]


def chunk_pages(pages: list[str], size: int = 700) -> list[dict]:
    chunks = []
    for p, text in enumerate(pages, start=1):
        buf = ""
        for para in re.split(r"\n\s*\n|\n", text):
            para = para.strip()
            if not para:
                continue
            if buf and len(buf) + len(para) > size:
                chunks.append({"page": p, "text": buf})
                buf = ""
            buf = f"{buf}\n{para}".strip()
        if buf:
            chunks.append({"page": p, "text": buf})
    return chunks


def search(question: str, pages: list[str], k: int = 5, k1: float = 1.5, b: float = 0.75) -> list[dict]:
    """BM25 over the chunks of `pages`."""
    return bm25_search(question, chunk_pages(pages), k, k1, b)


def bm25_search(question: str, chunks: list[dict], k: int = 5, k1: float = 1.5, b: float = 0.75) -> list[dict]:
    docs = [Counter(tokens(c["text"])) for c in chunks]
    q = set(tokens(question))
    if not chunks or not q:
        return []
    avg = sum(sum(d.values()) for d in docs) / len(docs) or 1
    n = len(docs)
    scored = []
    for c, d in zip(chunks, docs):
        length = sum(d.values())
        score = 0.0
        for t in q:
            if d[t]:
                df = sum(1 for x in docs if x[t])
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                score += idf * d[t] * (k1 + 1) / (d[t] + k1 * (1 - b + b * length / avg))
        if score > 0:
            scored.append({**c, "score": round(score, 3)})
    return sorted(scored, key=lambda c: -c["score"])[:k]


def dense_search(query_vec: list[float], chunks: list[dict], vecs: list[list[float]], k: int = 5) -> list[dict]:
    """Cosine ranking of chunks against a query vector (vecs[i] belongs to chunks[i])."""
    from .embeddings import cosine
    scored = [{**c, "score": round(cosine(query_vec, v), 4)} for c, v in zip(chunks, vecs)]
    return sorted(scored, key=lambda c: -c["score"])[:k]


def fuse(rankings: list[list[dict]], k: int = 5, rrf_k: int = 60) -> list[dict]:
    """Reciprocal rank fusion: a chunk scores sum(1 / (rrf_k + rank)) over the lists it appears in."""
    score: dict[tuple, float] = {}
    keep: dict[tuple, dict] = {}
    for ranking in rankings:
        for rank, c in enumerate(ranking, 1):
            key = (c["page"], c["text"])
            score[key] = score.get(key, 0.0) + 1.0 / (rrf_k + rank)
            keep.setdefault(key, c)
    best = sorted(score, key=lambda key: -score[key])[:k]
    return [{**keep[key], "score": round(score[key], 5)} for key in best]


def hybrid_search(question: str, chunks: list[dict], vecs: list[list[float]], query_vec: list[float],
                  k: int = 5, pool: int = 20) -> list[dict]:
    """BM25 and dense rankings (top `pool` each) merged with reciprocal rank fusion."""
    return fuse([bm25_search(question, chunks, pool), dense_search(query_vec, chunks, vecs, pool)], k)
