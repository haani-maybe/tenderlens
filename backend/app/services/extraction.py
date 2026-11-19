import re

from ..ai.gateway import AIGateway
from ..schemas import TenderExtraction


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_on_page(quote: str, page: int, pages: list[str]) -> bool:
    return 1 <= page <= len(pages) and bool(quote) and _norm(quote) in _norm(pages[page - 1])


def extract_tender(pages: list[str], gateway: AIGateway) -> TenderExtraction:
    raw = gateway.extract_requirements(pages)
    ext = TenderExtraction.model_validate(raw)
    # Every extracted item must cite a verbatim quote; unverified ones are flagged, not trusted.
    for item in [*ext.criteria, *ext.required_documents]:
        item.verified = quote_on_page(item.quote, item.page, pages)
    return ext
