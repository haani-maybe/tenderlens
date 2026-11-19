import math


def normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b)) / ((math.sqrt(sum(x * x for x in a)) or 1) *
                                               (math.sqrt(sum(y * y for y in b)) or 1))


def tender_text(t) -> str:
    head = ". ".join(x for x in (t.title, t.category, t.sector, t.agency) if x)
    return f"{head}. {' '.join((t.pages or [])[:2])[:2500]}"


def firm_text(f) -> str:
    contracts = "; ".join(c.get("title", "") for c in (f.past_contracts or [])[:10] if c.get("title"))
    return f"Supplier of: {', '.join(f.sectors or [])}. Past work: {contracts}"
