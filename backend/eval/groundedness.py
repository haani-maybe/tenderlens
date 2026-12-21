"""Tender Q&A quality: generate answers once (paid), label them by reading them, score the labels in code.

An item is *answered* when the app showed an answer with at least one citation; otherwise it *refused*
("Not stated in the document."). A label, added to each answered item, is:

    "label": {"claims": [{"claim": str, "supported": true|false}], "correct": true|false}

`supported`: the passage(s) from the cited page(s) say this. `correct`: the answer is right and complete enough to act on,
judged against the whole document, so an answer can be fully grounded and still wrong.
"""
from app.services.qa import NOT_STATED, ask


class _Recorder:
    """Passes calls to the real gateway and keeps what was sent and what came back, before ask() filters it."""

    def __init__(self, gateway):
        self.gateway = gateway
        self.passages, self.raw, self.error = [], None, None

    def rewrite_question(self, question):
        return self.gateway.rewrite_question(question)

    def answer_question(self, question, passages):
        self.passages = passages
        try:
            self.raw = self.gateway.answer_question(question, passages)
        except Exception as e:
            self.error = e
            raise
        return self.raw


def item_id(q: dict) -> str:
    return f"{q['tender']}: {q['question']}"


def answer_one(q: dict, pages: list[str], gateway) -> dict:
    """Run the app's own Q&A on one question. Raises the model call's error, so failures are never stored as answers."""
    rec = _Recorder(gateway)
    shown = ask(q["question"], pages, rec)
    if rec.error:
        raise rec.error
    cited = {c["page"] for c in shown["citations"]}
    return {"id": item_id(q), "tender": q["tender"], "question": q["question"], "answerable": "absent" not in q,
            "answer": shown["answer"], "citations": shown["citations"],
            # A corrected citation can point at a page that was not among the passages: show that whole page.
            "cited_passages": [{"page": p["page"], "text": p["text"]} for p in rec.passages if p["page"] in cited]
            + [{"page": n, "text": pages[n - 1]} for n in sorted(cited - {p["page"] for p in rec.passages})],
            "raw": rec.raw}


def answered(item: dict) -> bool:
    return bool(item["citations"]) and item["answer"] != NOT_STATED


def _rate(hits: int, total: int) -> float | None:
    return hits / total if total else None


def score_groundedness(items: list[dict]) -> dict:
    shown = [i for i in items if answered(i)]
    unlabelled = [i["id"] for i in shown if not (i.get("label") or {}).get("claims")]
    if unlabelled:
        raise ValueError(f"{len(unlabelled)} answered items have no label, e.g. {unlabelled[0]!r}")
    claims = [c["supported"] for i in shown for c in i["label"]["claims"]]
    grounded = [all(c["supported"] for c in i["label"]["claims"]) for i in shown]
    answerable = [i for i in items if i["answerable"]]
    unanswerable = [i for i in items if not i["answerable"]]
    # Made something up: shows a claim its citation does not support, or presents an answer the document cannot give.
    invented = [i for i in shown if not all(c["supported"] for c in i["label"]["claims"])
                or (not i["answerable"] and not i["label"]["correct"])]
    # The app drops an answer whose quotes are not on the cited page.
    dropped = [i for i in items if not answered(i) and (i.get("raw") or {}).get("citations")]
    return {
        "questions": len(items), "answered": len(shown), "claims": len(claims),
        "groundedness": _rate(sum(claims), len(claims)),
        "fully_grounded_answers": _rate(sum(grounded), len(grounded)),
        "correct_of_answerable": _rate(sum(answered(i) and i["label"]["correct"] for i in answerable), len(answerable)),
        "correct_of_answered": _rate(sum(i["label"]["correct"] for i in shown), len(shown)),
        "refused_answerable": _rate(sum(not answered(i) for i in answerable), len(answerable)),
        "refused_unanswerable": _rate(sum(not answered(i) for i in unanswerable), len(unanswerable)),
        "hallucination_rate": _rate(len(invented), len(items)),
        "dropped_by_quote_check": len(dropped),
    }
