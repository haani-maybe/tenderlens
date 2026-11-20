"""Relevance as an LLM task (T3 options c, d, e). The same prompt is used for the API model, the few-shot
small model and the fine-tune's training data, so their results are comparable."""
import re

from ..ai.prompts import RELEVANCE_V1


def firm_summary(firm) -> str:
    return f"Name: {firm.name}\nSectors: {', '.join(firm.sectors or []) or 'not stated'}"


def tender_summary(tender, snippet_chars: int = 600) -> str:
    snippet = re.sub(r"\s+", " ", (tender.pages[0] if tender.pages else ""))[:snippet_chars]
    return (f"Title: {tender.title or tender.filename}\nAgency: {tender.agency}\nSector: {tender.sector}\n"
            f"Category: {tender.category}\nStart of document: {snippet}")


def relevance_prompt(firm, tender) -> str:
    return RELEVANCE_V1.replace("{firm}", firm_summary(firm)).replace("{tender}", tender_summary(tender))


def parse_relevance(raw) -> bool:
    """Strict: anything but a JSON object with a boolean "relevant" is an error, never a guess."""
    if not isinstance(raw, dict) or not isinstance(raw.get("relevant"), bool):
        raise ValueError(f"Unusable relevance answer: {raw!r}")
    return raw["relevant"]
