from ..ai.gateway import AIGateway
from .extraction import quote_on_page
from .retrieval import search

NOT_STATED = "Not stated in the document."


def ask(question: str, pages: list[str], gateway: AIGateway) -> dict:
    passages = search(question, pages)
    if not passages:
        return {"answer": NOT_STATED, "citations": []}
    try:
        raw = gateway.answer_question(question, passages)
    except Exception:
        return {"answer": "The answer service is unavailable. Showing the closest passages instead.",
                "citations": [], "passages": passages[:3]}
    # Keep only citations whose quote really appears on the cited page.
    cites = [c for c in raw.get("citations", [])
             if isinstance(c.get("page"), int) and quote_on_page(str(c.get("quote", "")), c["page"], pages)]
    answer = str(raw.get("answer", "")).strip()
    if not cites or not answer:
        return {"answer": NOT_STATED, "citations": []}
    return {"answer": answer, "citations": cites}
