"""Keyword retrieval (BM25) over page chunks. Dense/hybrid search slots in beside this later."""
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
    chunks = chunk_pages(pages)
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
