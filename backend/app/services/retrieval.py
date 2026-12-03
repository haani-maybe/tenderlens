"""Retrieval over page chunks: BM25 keyword search, dense (embedding) search, and hybrid fusion of the two."""
import math
import re
from collections import Counter

STOP = {"the", "a", "an", "of", "to", "in", "is", "are", "be", "for", "and", "or", "on", "by", "this",
        "that", "with", "as", "it", "at", "what", "which", "can", "do", "does", "how", "i", "we", "must"}


# Procurement wording differs between questions and documents ("offer" vs "bid", "last day" vs "deadline").
SYNONYMS = {"proposal": "bid", "offer": "bid", "quotation": "bid", "tender": "bid", "application": "bid",
            "last": "deadline", "closing": "deadline", "close": "deadline", "submit": "submission",
            "valid": "validity", "hold": "registration", "registered": "registration", "fee": "fee"}


def _stem(t: str) -> str:
    for suf in ("ations", "ation", "ities", "ity", "ings", "ing", "ies", "es", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def tokens(s: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in STOP]


def query_tokens(question: str) -> set[str]:
    out = set()
    for t in re.findall(r"[a-z0-9]+", question.lower()):
        if t not in STOP:
            out.add(_stem(t))
            if t in SYNONYMS:
                out.add(_stem(SYNONYMS[t]))
    return out


def _boilerplate(pages: list[str]) -> set[str]:
    """Lines repeated on many pages (EPADS footers, officer names): noise for retrieval."""
    if len(pages) < 8:
        return set()
    count: Counter = Counter()
    for text in pages:
        count.update({ln.strip() for ln in text.split("\n") if ln.strip()})
    return {ln for ln, c in count.items() if c >= max(4, len(pages) * 0.25) and len(ln) > 12}


# Bidding documents have a data sheet (Bid / Framework / Prequalification Data Sheet) holding this tender's own values:
# deadlines, validity, security. The long standard instructions repeat the same words and otherwise outrank it.
DATA_SHEET = re.compile(r"[BPF]DS\s+Clause\s+(?:Number|No)|IT[BA]\s+(?:Number|No)\.?\s*\d")
SHEET_BOOST = 2.0  # chosen on eval/qa_pairs.json
PER_PAGE = 2       # chunks of one page that share a passage, so one busy page cannot fill every place


def chunk_pages(pages: list[str], size: int = 500) -> list[dict]:
    chunks = []
    noise = _boilerplate(pages)
    for p, text in enumerate(pages, start=1):
        sheet = bool(DATA_SHEET.search(text))
        buf = ""
        for para in re.split(r"\n\s*\n|\n", text):
            para = para.strip()
            if not para or para in noise:
                continue
            if buf and len(buf) + len(para) > size:
                chunks.append({"page": p, "text": buf, "sheet": sheet})
                buf = ""
            buf = f"{buf}\n{para}".strip()
        if buf:
            chunks.append({"page": p, "text": buf, "sheet": sheet})
    return chunks


def search(question: str, pages: list[str], k: int = 5, k1: float = 1.5, b: float = 0.75) -> list[dict]:
    """The k best passages (one per page) by BM25 over the chunks of `pages`."""
    chunks = chunk_pages(pages)
    return by_page(bm25_search(question, chunks, len(chunks), k1, b), chunks, k)


def by_page(ranked: list[dict], chunks: list[dict], k: int) -> list[dict]:
    """Turn a chunk ranking into at most k passages, one per page, in ranking order. A passage holds the page's
    PER_PAGE best chunks, in the order they appear on the page."""
    position = {(c["page"], c["text"]): i for i, c in enumerate(chunks)}
    best: dict[int, list[dict]] = {}
    for c in ranked:
        group = best.setdefault(c["page"], [])
        if len(group) < PER_PAGE:
            group.append(c)
    out = []
    for page, group in list(best.items())[:k]:
        parts = sorted(group, key=lambda c: position[(c["page"], c["text"])])
        text, last = "", None
        for c in parts:
            at = position[(page, c["text"])]
            if last is not None:
                # Neighbouring chunks are continuous page text: a gap mark there would break quotes that span them.
                text += "\n" if at == last + 1 else "\n...\n"
            text, last = text + c["text"], at
        out.append({"page": page, "text": text, "score": group[0]["score"]})
    return out


def bm25_search(question: str, chunks: list[dict], k: int = 5, k1: float = 1.5, b: float = 0.75) -> list[dict]:
    docs = [Counter(tokens(c["text"])) for c in chunks]
    q = query_tokens(question)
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
        if c.get("sheet"):
            score *= SHEET_BOOST
        if score > 0:
            scored.append({**c, "score": round(score, 3)})
    return sorted(scored, key=lambda c: -c["score"])[:k]


def dense_search(query_vec: list[float], chunks: list[dict], vecs: list[list[float]], k: int = 5) -> list[dict]:
    """Cosine ranking of chunks against a query vector (vecs[i] belongs to chunks[i])."""
    from .embeddings import cosine
    scored = [{**c, "score": round(cosine(query_vec, v), 4)} for c, v in zip(chunks, vecs)]
    return sorted(scored, key=lambda c: -c["score"])[:k]


def fuse(rankings: list[list[dict]], k: int = 5, rrf_k: int = 60, weights: list[float] | None = None) -> list[dict]:
    """Reciprocal rank fusion: a chunk scores sum(1 / (rrf_k + rank)) over the lists it appears in."""
    score: dict[tuple, float] = {}
    keep: dict[tuple, dict] = {}
    weights = weights or [1.0] * len(rankings)
    for w, ranking in zip(weights, rankings):
        for rank, c in enumerate(ranking, 1):
            key = (c["page"], c["text"])
            score[key] = score.get(key, 0.0) + w / (rrf_k + rank)
            keep.setdefault(key, c)
    best = sorted(score, key=lambda key: -score[key])[:k]
    return [{**keep[key], "score": round(score[key], 5)} for key in best]


BM25_WEIGHT = 2.0  # keyword matching beats embeddings on exact procurement terms (see eval/README, 2026-11-25)


def hybrid_search(question: str, chunks: list[dict], vecs: list[list[float]], query_vec: list[float],
                  k: int = 5, pool: int = 20) -> list[dict]:
    """BM25 and dense rankings (top `pool` chunks each) merged with reciprocal rank fusion, as passages."""
    fused = fuse([bm25_search(question, chunks, pool), dense_search(query_vec, chunks, vecs, pool)], 2 * pool,
                 weights=[BM25_WEIGHT, 1.0])
    return by_page(fused, chunks, k)
