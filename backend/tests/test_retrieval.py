from app.services.qa import ask, retrieve
from app.services.retrieval import bm25_search, chunk_pages, dense_search, fuse, hybrid_search

PAGES = ["Annual turnover of the bidder must exceed Rs. 50 million.",
         "Bid security is payable by pay order.",
         "Delivery within 30 days of the purchase order."]


def vec_for(text: str) -> list[float]:
    """Toy embedding: axis 0 = money/finance idea, axis 1 = delivery idea, axis 2 = other."""
    t = text.lower()
    return [1.0 if any(w in t for w in ("turnover", "revenue", "income")) else 0.0,
            1.0 if any(w in t for w in ("delivery", "deliver")) else 0.0, 0.2]


def test_fuse_rewards_agreement_between_rankings():
    a = [{"page": 1, "text": "x"}, {"page": 2, "text": "y"}]
    b = [{"page": 2, "text": "y"}, {"page": 3, "text": "z"}]
    out = fuse([a, b], k=3)
    assert out[0]["text"] == "y"  # in both lists
    assert {c["text"] for c in out} == {"x", "y", "z"}


def test_dense_finds_paraphrase_that_bm25_misses():
    chunks = chunk_pages(PAGES)
    vecs = [vec_for(c["text"]) for c in chunks]
    q = "What yearly revenue is required?"
    assert not [c for c in bm25_search(q, chunks) if c["page"] == 1]
    assert dense_search(vec_for(q), chunks, vecs, 1)[0]["page"] == 1
    assert hybrid_search(q, chunks, vecs, vec_for(q), k=2)[0]["page"] == 1


class Embedder:
    embed_model_id = "toy:1"

    def embed(self, texts, kind="document"):
        return [vec_for(t) for t in texts]

    def answer_question(self, question, passages):
        top = passages[0]
        return {"answer": "see page", "citations": [{"page": top["page"], "quote": top["text"]}]}


def test_ask_uses_chunk_vectors_when_given():
    gw = Embedder()
    vecs = [vec_for(c["text"]) for c in chunk_pages(PAGES)]
    res = ask("What yearly revenue is required?", PAGES, gw, vecs)
    assert res["citations"][0]["page"] == 1
    assert ask("What yearly revenue is required?", PAGES, gw)["answer"] == "Not stated in the document."  # BM25 alone misses


def test_retrieve_falls_back_to_bm25_when_query_embedding_fails():
    class Down(Embedder):
        def embed(self, texts, kind="document"):
            raise RuntimeError("down")
    vecs = [vec_for(c["text"]) for c in chunk_pages(PAGES)]
    got = retrieve("bid security pay order", PAGES, Down(), vecs)
    assert got and got[0]["page"] == 2


def test_retrieval_ignores_repeated_footers_and_handles_wording():
    from app.services.retrieval import search
    footer = "e-Pak Acquisition and Disposal System (EPADS) generated document | Page"
    pages = [f"intro text {i}\n{footer} {i}" for i in range(7)]
    pages.append("Bid Validity period shall be: 120 Days\nsomething else")
    assert search("For how long is the offer valid?", pages)[0]["page"] == 8  # valid~validity, offer~bid


def test_relevance_label_agency_and_generic_terms_are_weaker():
    from types import SimpleNamespace as NS
    from app.services.relevance import score_tender
    it = NS(sectors=["IT equipment"])
    def tender(**kw):
        base = dict(title="", category="", sector="", agency="", pages=[])
        return NS(**{**base, **kw})
    assert score_tender(tender(title="Procurement of laptops"), it)["level"] == "relevant"
    assert score_tender(tender(title="Road repair", sector="Computer"), it)["level"] == "borderline"  # label alone
    assert score_tender(tender(title="Hardware Material (Store Stock)"), it)["level"] == "borderline"  # generic word
    assert score_tender(tender(title="Computer Stationery, Other Stores"), it)["level"] != "relevant"
    hospital_fire = tender(title="Fire extinguishers", agency="Services Hospital")
    assert score_tender(hospital_fire, NS(sectors=["medical"]))["level"] == "borderline"  # agency name only
    assert score_tender(tender(title="Furniture supply"), NS(sectors=["furniture"]))["level"] == "relevant"  # own sector


def test_data_sheet_outranks_standard_instructions_that_repeat_the_words():
    from app.services.retrieval import search
    pages = ["Bid validity: the bid validity period is explained here. A bid with shorter bid validity is rejected.",
             "BDS Clause Number 10\nITB Number 17.1\nThe Bid Validity period shall be: 90 Days",
             "Delivery within 30 days."]
    assert search("What is the bid validity period?", pages)[0]["page"] == 2


def test_neighbouring_chunks_join_without_a_gap_mark():
    from app.services.extraction import quote_on_page
    from app.services.retrieval import by_page
    pages = ["turnover of not less than Rs. 50 million\nduring the last three years"]
    chunks = [{"page": 1, "text": t} for t in pages[0].split("\n")]
    got = by_page([{**c, "score": 1} for c in chunks], chunks, 5)
    assert quote_on_page(got[0]["text"], 1, pages)


def test_one_passage_per_page_keeps_page_order():
    from app.services.retrieval import by_page
    chunks = [{"page": 1, "text": t} for t in ("a", "b", "c")] + [{"page": 2, "text": "d"}]
    ranked = [{**chunks[i], "score": s} for i, s in ((2, 9), (0, 8), (1, 7), (3, 6))]
    out = by_page(ranked, chunks, 5)
    assert [p["page"] for p in out] == [1, 2]
    assert out[0]["text"] == "a\n...\nc" and out[0]["score"] == 9  # two best chunks, as ordered on the page


def test_ask_corrects_a_miscounted_page_but_not_an_ambiguous_one():
    class Model:
        def __init__(self, page, quote):
            self.cite = {"page": page, "quote": quote}

        def answer_question(self, question, passages):
            return {"answer": "yes", "citations": [self.cite]}

    q = "How is bid security payable?"
    assert ask(q, PAGES, Model(3, "payable by pay order"))["citations"] == [{"page": 2, "quote": "payable by pay order"}]
    twice = PAGES + [PAGES[1]]
    assert ask(q, twice, Model(1, "payable by pay order"))["citations"] == []  # on two other pages: which one?
    assert ask(q, PAGES, Model(2, "payable by cheque"))["answer"] == "Not stated in the document."
