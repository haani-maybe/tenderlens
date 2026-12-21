"""Figures from a firm's own documents, used as evidence for turnover and past contracts.

Reading a file sends its text to the AI provider, so it happens only when the owner asks. What comes back is checked
(each figure needs a quote that is verbatim on its page) and then used only after the owner confirms it. Every comparison
with a tender's thresholds is done in code."""
import re

from ..ai.gateway import AIGateway
from ..models import Firm, FirmDocument
from .eligibility import judge_turnover
from .extraction import verify_citation, well_formed
from .parsing import parse_pdf

READABLE = ("financial", "experience")
MAX_CHARS = 120_000  # roughly 40 dense pages
MIN_YEAR, MAX_YEAR = 1950, 2100


class _Cited:
    def __init__(self, entry: dict):
        self.quote, self.page, self.verified = entry.get("quote") or "", entry["page"], False


def _year(value) -> str | None:
    m = re.fullmatch(r"\s*(\d{4})\s*", str(value))
    return m.group(1) if m and MIN_YEAR <= int(m.group(1)) <= MAX_YEAR else None


def _amount(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def read_facts(doc: FirmDocument, gateway: AIGateway) -> dict:
    """{"items": [...], "confirmed": False}. Raises ValueError with a message for the user."""
    if doc.doc_type not in READABLE:
        raise ValueError("Only financial statements and experience certificates can be read")
    if doc.content_type != "application/pdf":
        raise ValueError("Only PDF files with selectable text can be read; images and scans cannot")
    try:
        pages = parse_pdf(doc.path)
    except Exception:
        raise ValueError("Could not read this PDF")
    length = sum(len(p.strip()) for p in pages)
    if not length:
        raise ValueError("This PDF has no selectable text (it looks like a scan), so it cannot be read")
    if length > MAX_CHARS:
        raise ValueError("This document is too long to read; upload only the pages with the figures")
    raw = gateway.read_document(doc.doc_type, pages)
    key = "turnover" if doc.doc_type == "financial" else "contracts"
    entries = raw.get(key) if isinstance(raw, dict) else None
    items = []
    for e in entries if isinstance(entries, list) else []:
        if not well_formed(e, "quote"):
            continue
        cited = _Cited(e)
        verify_citation(cited, pages)
        base = {"quote": cited.quote, "page": cited.page, "verified": cited.verified}
        if doc.doc_type == "financial":
            year, amount = _year(e.get("year")), _amount(e.get("amount_pkr"))
            if year and amount:
                items.append({"year": year, "amount_pkr": amount, **base})
        else:
            title = str(e.get("title") or "").strip()[:300]
            if title:
                items.append({"title": title, "value_pkr": _amount(e.get("value_pkr")),
                              "year": _year(e.get("year")), **base})
    return {"items": items, "confirmed": False}


def _confirmed(docs: list[FirmDocument], doc_type: str) -> list[tuple[FirmDocument, dict]]:
    """(document, figure) pairs the owner has confirmed and whose quote was found."""
    return [(d, item) for d in docs if d.doc_type == doc_type and (d.facts or {}).get("confirmed")
            for item in d.facts["items"] if item.get("verified")]


def contracts_of(firm: Firm, docs: list[FirmDocument]) -> list[dict]:
    """Profile contracts plus confirmed document contracts, without listing the same title and value twice."""
    out, seen = [], set()
    listed = [{**c, "source": "profile"} for c in firm.past_contracts or []]
    listed += [{**item, "source": d.title} for d, item in _confirmed(docs, "experience")]
    for c in listed:
        key = (str(c.get("title", "")).strip().lower(), c.get("value_pkr"))
        if c.get("title") and key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _check_turnover(verdict: dict, firm: Firm, docs: list[FirmDocument]) -> None:
    c = verdict["criterion"]
    pairs = _confirmed(docs, "financial")
    if c.get("amount_pkr") is None or not pairs:
        return
    need, minimum = c.get("years") or 1, c["amount_pkr"]
    from_docs: dict[str, set[int]] = {}
    for _, item in pairs:
        from_docs.setdefault(item["year"], set()).add(item["amount_pkr"])
    profile = firm.turnover or {}
    years = sorted(set(profile) | set(from_docs), reverse=True)[:need]
    clashes, values = [], []
    for y in years:
        figures = set(from_docs.get(y, ())) | ({profile[y]} if y in profile else set())
        if max(figures) - min(figures) > 0.01 * max(figures):  # rounding in statements is tolerated
            clashes.append(f"{y}: " + " vs ".join(f"Rs. {v:,}" for v in sorted(figures)))
        values.append(min(figures))
    backed = [y for y in years if y in from_docs]
    if clashes:
        verdict.update(verdict="needs_review", reason="Turnover figures disagree between your profile and documents ("
                       + "; ".join(clashes) + ").")
    elif not backed:
        verdict["reason"] += " Your confirmed documents cover other years."
    elif len(years) < need:
        verdict.update(verdict="needs_review", reason=f"Only {len(years)} of {need} years of turnover are known.")
    else:
        verdict["verdict"], reason = judge_turnover(values, need, minimum, c.get("turnover_basis", "each_year"),
                                                    c.get("specific_income", False))
        verdict["reason"] = f"{reason} Your documents show {', '.join(sorted(backed))} ({len(backed)} of {need} years)."


def _check_contracts(verdict: dict, firm: Firm, docs: list[FirmDocument]) -> None:
    c = verdict["criterion"]
    if not c.get("count") or not _confirmed(docs, "experience"):
        return

    def big(contracts: list[dict]) -> int:
        return sum((x.get("value_pkr") or 0) >= (c.get("amount_pkr") or 0) for x in contracts)
    together = contracts_of(firm, docs)
    if verdict["verdict"] == "not_met" and big(together) >= c["count"]:
        # Two wordings of one contract would be counted twice, so this asks for a look rather than saying "met".
        verdict.update(verdict="needs_review", reason=f"Your profile and documents together list {big(together)} "
                       f"contract(s) meeting the value; {c['count']} required. Check they are different contracts of "
                       "similar nature, and add any missing ones to the profile.")
    else:
        verdict["reason"] += f" Your documents show {big([i for i in together if i['source'] != 'profile'])} further " \
                             "contract(s) meeting the value."


def attach_facts(verdicts: list[dict], firm: Firm, docs: list[FirmDocument]) -> None:
    """Revise turnover and contract verdicts with confirmed document figures. A requirement whose quote was not found,
    or which only earns marks, is left alone, and a similar-contracts requirement never becomes "met" here: similarity is for a person to decide."""
    for v in verdicts:
        if not v["criterion"].get("verified", True) or v["criterion"].get("scoring"):
            continue
        if v["criterion"]["type"] == "min_turnover":
            _check_turnover(v, firm, docs)
        elif v["criterion"]["type"] == "similar_contracts":
            _check_contracts(v, firm, docs)


def similar_contracts(criterion: dict, contracts: list[dict], gateway: AIGateway) -> list[dict]:
    """The model's opinion on similarity, beside the value check done in code. Advice only; nothing is stored."""
    if not contracts:
        return []
    raw = gateway.judge_similarity(f"{criterion['text']}\n{criterion['quote']}", [c["title"] for c in contracts])
    matches = raw.get("matches") if isinstance(raw, dict) else None
    said = {m["n"]: m for m in matches or [] if isinstance(m, dict) and isinstance(m.get("n"), int)}
    minimum = criterion.get("amount_pkr")
    out = []
    for n, c in enumerate(contracts, start=1):
        m = said.get(n, {})
        value = c.get("value_pkr")
        out.append({"title": c["title"], "value_pkr": value, "year": c.get("year"), "source": c["source"],
                    "meets_value": None if minimum is None else (value or 0) >= minimum,
                    "similar": m.get("similar") if isinstance(m.get("similar"), bool) else None,
                    "reason": str(m.get("reason") or "No opinion was returned.")[:300]})
    return out
