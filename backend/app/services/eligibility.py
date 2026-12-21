"""Deterministic eligibility checks. All number/date comparisons live here, never in the LLM."""
import hashlib
from datetime import date

from ..models import Firm
from ..schemas import BID_SECURITY_FIELDS, Criterion, CriterionType, TenderExtraction
from . import reminders


def check_criterion(c: Criterion, firm: Firm) -> dict:
    verdict, reason = "needs_review", "Cannot be decided automatically."
    if not c.verified:
        reason = "Quote could not be found on the cited page."
    elif c.scoring:
        reason = "Earns marks in evaluation; it is not a pass/fail requirement."
    elif c.type == CriterionType.epads_registration:
        verdict = "met" if firm.epads_registered else "not_met"
        reason = f"Firm EPADS registration: {firm.epads_registered}."
    elif c.type == CriterionType.atl_status:
        verdict = "met" if firm.atl_active else "not_met"
        reason = f"Firm on Active Taxpayers List: {firm.atl_active}."
    elif c.type == CriterionType.min_experience_years and c.years is not None:
        # Too few years in business rules out any kind of experience; enough years only proves the general kind.
        reason = f"Firm has {firm.years_experience} years; {c.years} required."
        if firm.years_experience < c.years:
            verdict = "not_met"
        elif c.general_experience:
            verdict = "met"
        else:
            reason += " Confirm the experience is of the kind the tender asks for."
    elif c.type == CriterionType.min_turnover and c.amount_pkr is not None:
        need = c.years or 1
        years = sorted(firm.turnover, reverse=True)[:need]
        if len(years) < need:
            reason = "Firm has not entered enough years of turnover."
        else:
            low = min(firm.turnover[y] for y in years)
            verdict = "met" if low >= c.amount_pkr else "not_met"
            reason = f"Lowest turnover in last {need} yr(s) is Rs. {low:,}; Rs. {c.amount_pkr:,} required."
    elif c.type == CriterionType.similar_contracts and c.count:
        # Value and count are checked in code; "similar nature" is a judgement call -> human review.
        big = [p for p in firm.past_contracts if p.get("value_pkr", 0) >= (c.amount_pkr or 0)]
        if len(big) < c.count:
            verdict, reason = "not_met", f"Only {len(big)} contract(s) meet the value; {c.count} required."
        else:
            reason = f"{len(big)} contract(s) meet the value; confirm they are of similar nature."
    return {"criterion": c.model_dump(), "verdict": verdict, "reason": reason}


def check_tender(ext: TenderExtraction, firm: Firm) -> list[dict]:
    """One verdict per criterion, in extraction order; "index" lets a client refer to one after sorting."""
    return [{**check_criterion(c, firm), "index": i} for i, c in enumerate(ext.criteria)]


def item_key(text: str) -> str:
    """Identifies a checklist item across requests by its wording."""
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:32]


def _bid_security_item(ext: TenderExtraction) -> dict | None:
    """Whatever was read about the bid security, so that a missing amount never hides it."""
    sums = []
    if ext.bid_security_amount_pkr:
        sums.append(f"Rs. {ext.bid_security_amount_pkr:,}")
    if ext.bid_security_percent:
        sums.append(f"{ext.bid_security_percent:g}%")
    if not sums and not ext.bid_security_forms:
        return None
    forms = ", ".join(ext.bid_security_forms) or "form not stated"
    text = (f"Bid security {', '.join(sums)} ({forms})" if sums
            else f"Bid security ({forms}): amount not read, check the document")
    found = [ext.citations[f] for f in BID_SECURITY_FIELDS if f in ext.citations]
    cited = next((c for c in found if c.verified), found[0] if found else None)
    # verified is None when no source was recorded (tenders read before citations existed).
    return {"text": text, "page": cited.page if cited else None, "verified": cited.verified if cited else None}


def build_checklist(ext: TenderExtraction, listed_closing: date | None = None, today: date | None = None) -> dict:
    """`listed_closing` is the date on PPRA's listing; it wins over the document's, which is reported when it differs."""
    today = today or reminders.today_pkt()
    closing = listed_closing or ext.closing_date

    def days(d: date | None) -> int | None:
        return (d - today).days if d else None

    items = [{"text": d.text, "page": d.page, "verified": d.verified} for d in ext.required_documents]
    bid_security = _bid_security_item(ext)
    if bid_security:
        items.append(bid_security)
    for item in items:
        item["key"] = item_key(item["text"])
    return {
        "items": items,
        "bid_security_found": bid_security is not None,
        "closing_date": closing,
        "days_to_close": days(closing),
        "document_closing_date": ext.closing_date if ext.closing_date != closing else None,
        "procurement_method": ext.procurement_method,
        "evaluation_criteria": [x.model_dump() for x in ext.evaluation_criteria],
        "citations": {k: v.model_dump() for k, v in ext.citations.items()},
        "pre_bid_meeting_date": ext.pre_bid_meeting_date,
        "days_to_pre_bid": days(ext.pre_bid_meeting_date),
    }
