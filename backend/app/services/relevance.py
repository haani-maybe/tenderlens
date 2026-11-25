"""Rule-based relevance of a tender to a firm (stage 1). Tuned for recall: a missed tender is worse
than an extra one, so weak matches are returned as "borderline" rather than dropped."""
import re

# Terms that signal each kind of business. A firm's own sector words always count too.
SYNONYMS = {
    "it": ["computer", "laptop", "desktop", "software", "hardware", "server", "network", "networking", "ict",
           "information technology", "printer", "scanner", "ups", "cctv", "cloud", "website", "erp", "cyber",
           "data center", "licence", "license", "firewall", "switch", "router"],
    "construction": ["construction", "civil works", "road", "building", "bridge", "renovation", "rehabilitation",
                     "repair", "boundary wall", "pavement", "canal", "drainage", "sewerage"],
    "medical": ["medical", "medicine", "surgical", "hospital", "pharmaceutical", "drug", "diagnostic",
                "laboratory", "reagent", "syringe", "vaccine", "equipment for hospital"],
    "stationery": ["stationery", "paper", "printing", "office supplies", "toner", "cartridge", "furniture"],
    "consultancy": ["consultancy", "consultant", "consulting", "advisory", "feasibility", "survey", "study",
                    "audit", "design supervision"],
}
ALIASES = {"information technology": "it", "ict": "it", "computers": "it", "it equipment": "it",
           "civil": "construction", "works": "construction", "health": "medical", "medical supplies": "medical",
           "office": "stationery", "consulting": "consultancy"}

STRONG = 3   # hit in the title
LABEL = 2    # hit in the PPRA category / sector label: noisy (vehicle repairs filed under "Consultancy"), so alone it is only borderline
WEAK = 1     # hit in the agency name or the first pages of the PDF
# Words that are too generic to count as a strong signal on their own (they only ever score WEAK).
WEAK_ONLY = {"hardware", "furniture", "paper"}
# Phrases where an IT-sounding word means something else.
COMPOUNDS = {"computer stationery": "stationery"}
RELEVANT_AT = 3
BORDERLINE_AT = 1


def _has(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}s?(?![a-z0-9])", text) is not None


def firm_terms(sectors: list[str]) -> list[str]:
    terms: list[str] = []
    for s in sectors:
        s = s.strip().lower()
        if not s:
            continue
        terms.append(s)
        key = ALIASES.get(s, s)
        terms.extend(SYNONYMS.get(key, []))
    return list(dict.fromkeys(terms))


def score_tender(tender, firm) -> dict:
    terms = firm_terms(firm.sectors or [])
    if not terms:
        return {"score": 0, "level": "unknown", "reasons": ["Firm has no sectors set."]}
    def clean(x: str) -> str:
        x = x.lower()
        for k, v in COMPOUNDS.items():
            x = x.replace(k, v)
        return x

    title = clean(tender.title or "")
    label = clean(" ".join([tender.category or "", tender.sector or ""]))
    body = clean(" ".join([tender.agency or "", *(tender.pages or [])[:2]])[:4000])
    own = {x.strip().lower() for x in firm.sectors or []}  # a firm that lists "furniture" itself gets full credit for it
    score, reasons = 0, []
    for t in terms:
        weak_only = t in WEAK_ONLY and t not in own
        if not weak_only and _has(t, title):
            score += STRONG
            reasons.append(f'"{t}" in title')
        elif not weak_only and _has(t, label):
            score += LABEL
            reasons.append(f'"{t}" in category/sector')
        elif _has(t, title) or _has(t, label) or _has(t, body):
            score += WEAK
            reasons.append(f'"{t}" in tender document')
    level = "relevant" if score >= RELEVANT_AT else "borderline" if score >= BORDERLINE_AT else "not_relevant"
    return {"score": score, "level": level, "reasons": reasons[:6]}


def with_similarity(rule: dict, sim: float | None) -> dict:
    """Stage 2: lift a tender the keyword rules missed if it is semantically close to the firm."""
    from ..config import settings

    out = {**rule, "similarity": None if sim is None else round(sim, 3)}
    if sim is None:
        return out
    if sim >= settings.sim_relevant:
        out["level"] = "relevant"
        out["score"] = max(out["score"], RELEVANT_AT)
    elif sim >= settings.sim_borderline and out["level"] in ("not_relevant", "unknown"):
        out["level"] = "borderline"
        out["score"] = max(out["score"], BORDERLINE_AT)
    else:
        return out
    out["reasons"] = [*out["reasons"], f"semantic similarity {sim:.2f}"][:7]
    return out
