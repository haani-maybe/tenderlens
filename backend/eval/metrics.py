"""Pure metric functions (no database, no network) so they can be unit tested."""
from collections import Counter


def confusion(y_true: list[int], y_pred: list[int]) -> dict:
    c = Counter(zip(y_true, y_pred))
    return {"tp": c[(1, 1)], "fp": c[(0, 1)], "fn": c[(1, 0)], "tn": c[(0, 0)]}


def _div(a: float, b: float) -> float:
    return a / b if b else 0.0


def prf(y_true: list[int], y_pred: list[int]) -> dict:
    c = confusion(y_true, y_pred)
    p, r = _div(c["tp"], c["tp"] + c["fp"]), _div(c["tp"], c["tp"] + c["fn"])
    f1 = _div(2 * p * r, p + r)
    # F1 of the negative class, for macro-F1
    pn, rn = _div(c["tn"], c["tn"] + c["fn"]), _div(c["tn"], c["tn"] + c["fp"])
    f1n = _div(2 * pn * rn, pn + rn)
    return {**c, "precision": p, "recall": r, "f1": f1, "macro_f1": (f1 + f1n) / 2}


def kappa(a: list, b: list) -> float:
    """Cohen's kappa between two labelings of the same items."""
    n = len(a)
    if n == 0 or n != len(b):
        raise ValueError("need two non-empty labelings of equal length")
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def sweep_threshold(y: list[int], rule_pos: list[bool], sims: list[float | None], thresholds: list[float]) -> list[dict]:
    """Positive if the keyword rules say so OR similarity >= t. Missing similarity counts as no signal."""
    rows = []
    for t in thresholds:
        pred = [int(rp or (s is not None and s >= t)) for rp, s in zip(rule_pos, sims)]
        rows.append({"threshold": t, **prf(y, pred)})
    return rows


def pick_threshold(rows: list[dict], min_recall: float = 0.9) -> dict | None:
    """Proposal rule: best macro-F1 among options whose recall is at least min_recall."""
    ok = [r for r in rows if r["recall"] >= min_recall]
    return max(ok, key=lambda r: (r["macro_f1"], r["threshold"])) if ok else None


def recall_at_k(hit_ranks: list[int | None], k: int) -> float:
    """hit_ranks: 1-based rank of the first correct result per query, or None if never found."""
    return _div(sum(1 for r in hit_ranks if r is not None and r <= k), len(hit_ranks))


def mrr(hit_ranks: list[int | None]) -> float:
    return _div(sum(1 / r for r in hit_ranks if r), len(hit_ranks))
