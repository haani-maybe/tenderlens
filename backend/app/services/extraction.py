import re

from ..ai.gateway import AIGateway
from ..schemas import CriterionType, TenderExtraction


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_on_page(quote: str, page: int, pages: list[str]) -> bool:
    return 1 <= page <= len(pages) and bool(quote) and _norm(quote) in _norm(pages[page - 1])


def _drop_nulls(x):
    """Models often return null for fields they could not find; treat those as absent so defaults apply."""
    if isinstance(x, dict):
        return {k: _drop_nulls(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_drop_nulls(v) for v in x]
    return x


def extract_tender(pages: list[str], gateway: AIGateway) -> TenderExtraction:
    raw = _drop_nulls(gateway.extract_requirements(pages))
    known = {c.value for c in CriterionType}
    for c in raw.get("criteria", []):
        if isinstance(c, dict) and c.get("type") not in known:
            c["type"] = CriterionType.other.value  # unknown kinds still show up, as "other"
    ext = TenderExtraction.model_validate(raw)
    # Every extracted item must cite a verbatim quote; unverified ones are flagged, not trusted.
    for item in [*ext.criteria, *ext.required_documents]:
        item.verified = quote_on_page(item.quote, item.page, pages)
        if not item.verified and item.quote:
            # Models often miscount pages. If the quote is verbatim on exactly one page, fix the citation.
            hits = [i + 1 for i in range(len(pages)) if quote_on_page(item.quote, i + 1, pages)]
            if len(hits) == 1:
                item.page, item.verified = hits[0], True
    return ext
