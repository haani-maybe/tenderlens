"""Deterministic eligibility checks. All number/date comparisons live here, never in the LLM."""
from datetime import date

from ..models import Firm
from ..schemas import Criterion, CriterionType, TenderExtraction
from . import reminders


def check_criterion(c: Criterion, firm: Firm) -> dict:
    verdict, reason = "needs_review", "Cannot be decided automatically."
    if not c.verified:
        reason = "Quote could not be found on the cited page."
    elif c.type == CriterionType.epads_registration:
        verdict = "met" if firm.epads_registered else "not_met"
        reason = f"Firm EPADS registration: {firm.epads_registered}."
    elif c.type == CriterionType.atl_status:
        verdict = "met" if firm.atl_active else "not_met"
        reason = f"Firm on Active Taxpayers List: {firm.atl_active}."
    elif c.type == CriterionType.min_experience_years and c.years is not None:
        verdict = "met" if firm.years_experience >= c.years else "not_met"
        reason = f"Firm has {firm.years_experience} years; {c.years} required."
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
    return [check_criterion(c, firm) for c in ext.criteria]


def build_checklist(ext: TenderExtraction, listed_closing: date | None = None, today: date | None = None) -> dict:
    """`listed_closing` is the date on PPRA's listing; it wins over the document's, which is reported when it differs."""
    today = today or reminders.today_pkt()
    closing = listed_closing or ext.closing_date

    def days(d: date | None) -> int | None:
        return (d - today).days if d else None

    items = [{"text": d.text, "page": d.page, "verified": d.verified} for d in ext.required_documents]
    if ext.bid_security_amount_pkr:
        forms = ", ".join(ext.bid_security_forms) or "form not stated"
        items.append({"text": f"Bid security Rs. {ext.bid_security_amount_pkr:,} ({forms})",
                      "page": None, "verified": True})
    return {
        "items": items,
        "closing_date": closing,
        "days_to_close": days(closing),
        "document_closing_date": ext.closing_date if ext.closing_date != closing else None,
        "procurement_method": ext.procurement_method,
        "pre_bid_meeting_date": ext.pre_bid_meeting_date,
        "days_to_pre_bid": days(ext.pre_bid_meeting_date),
    }
