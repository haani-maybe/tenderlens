import re

from ..ai.gateway import AIGateway
from ..schemas import CITED_FIELDS, Criterion, CriterionType, TenderExtraction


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


def find_quote_page(quote: str, page: int, pages: list[str]) -> int | None:
    """The page the quote is verbatim on: the cited one, or, since models often miscount pages, the only other page
    that has it. None if no page has it, or several others do."""
    if quote_on_page(quote, page, pages):
        return page
    if not quote:
        return None
    hits = [i + 1 for i in range(len(pages)) if quote_on_page(quote, i + 1, pages)]
    return hits[0] if len(hits) == 1 else None


def verify_citation(item, pages: list[str]) -> None:
    """Set item.verified (the quote is verbatim on item.page), repairing a miscounted page where that is unambiguous."""
    found = find_quote_page(item.quote, item.page, pages)
    item.verified = found is not None
    if item.verified:
        item.page = found


def well_formed(item, *text_keys: str) -> bool:
    """A cited entry with a page number and the given text fields. Used to drop broken extras instead of failing."""
    return (isinstance(item, dict) and isinstance(item.get("page"), int)
            and all(isinstance(item.get(k), str) for k in text_keys))


def _percent(value) -> float | None:
    """2, 2.5 or "2%". Anything else (a range, a sentence) is dropped instead of failing the extraction."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%?\s*", str(value))
    percent = float(m.group(1)) if m else 0
    return percent if 0 < percent <= 100 else None


# The two registrations nearly every tender asks for, in wording that makes them a condition. A bare mention (a portal
# to download from or to ask questions on) does not match.
_EPADS = r"E-?PADS"
_REGISTRATIONS = {
    CriterionType.epads_registration: ("Registration on EPADS", [
        rf"register(?:ed)?\s+(?:themselves\s+)?(?:on|with)\s+(?:the\s+)?{_EPADS}",
        rf"(?:bids?|applications?|proposals?)\b[^.]{{0,100}}?(?:must|shall)\s+be\s+submitted\b[^.]{{0,60}}?"
        rf"(?:through|on|via|using)\s+(?:the\s+)?{_EPADS}",
    ]),
    CriterionType.atl_status: ("On the FBR Active Taxpayers List", [
        r"all\s+active\s+tax\s*-?\s*payers\s+shall\s+be\s+eligible",
        r"(?:must|shall|should)\s+be\s+(?:an?\s+)?(?:on\s+)?(?:the\s+)?active\s+tax\s*-?\s*payers?(?:['’]?s?\s+list)?",
    ]),
}


def add_registrations(ext: TenderExtraction, pages: list[str]) -> None:
    """Add an EPADS or ATL requirement that the document states and the model left out, quoting the document."""
    for kind, (text, patterns) in _REGISTRATIONS.items():
        if any(c.type == kind and c.verified for c in ext.criteria):
            continue
        found = next(((m.group(0), n) for pattern in patterns for n, page in enumerate(pages, 1)
                      if (m := re.search(pattern, page, re.I))), None)
        if found:
            ext.criteria.append(Criterion(type=kind, text=text, quote=found[0], page=found[1]))


def extract_tender(pages: list[str], gateway: AIGateway) -> TenderExtraction:
    raw = _drop_nulls(gateway.extract_requirements(pages))
    known = {c.value for c in CriterionType}
    for c in raw.get("criteria", []):
        if isinstance(c, dict) and c.get("type") not in known:
            c["type"] = CriterionType.other.value  # unknown kinds still show up, as "other"
    raw["bid_security_percent"] = _percent(raw.get("bid_security_percent"))
    # These two are supporting detail: a malformed entry must not cost the person the whole extraction.
    evaluation, citations = raw.get("evaluation_criteria"), raw.get("citations")
    raw["evaluation_criteria"] = [x for x in evaluation if well_formed(x, "text", "quote")] \
        if isinstance(evaluation, list) else []
    raw["citations"] = {k: v for k, v in citations.items() if k in CITED_FIELDS and well_formed(v, "quote")} \
        if isinstance(citations, dict) else {}
    ext = TenderExtraction.model_validate(raw)
    # A citation for a value that was not extracted says nothing.
    ext.citations = {k: v for k, v in ext.citations.items() if getattr(ext, k) not in (None, "", [])}
    # Every extracted item must cite a verbatim quote; unverified ones are flagged, not trusted.
    for item in [*ext.criteria, *ext.required_documents, *ext.evaluation_criteria, *ext.citations.values()]:
        verify_citation(item, pages)
    add_registrations(ext, pages)
    return ext
