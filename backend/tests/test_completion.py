"""Evaluation criteria and field citations, checklist ticks, pre-bid reminders, figures from firm documents, and the
similar-work suggestion. All on the offline mock model."""
from datetime import date

import fitz
import pytest

from test_flow import H, ITEM, client, firm, register  # sets the test environment and creates the logged-in client

import app.main as main_mod
from app.ai import gateway as gateway_mod
from app.ai.gateway import MockGateway, get_gateway
from app.db import SessionLocal
from app.models import ChecklistTick
from app.services import doc_facts, reminders
from app.services.eligibility import build_checklist
from app.services.extraction import extract_tender

TODAY = date(2026, 12, 1)
TENDER = """Supply of IT Equipment
Closing date: 2026-12-15
Pre-bid meeting: 2026-12-08
Average annual turnover of Rs. 50 million in the last 3 years.
Completed two similar contracts for laptops above Rs. 10 million.
Bid security of Rs. 500,000 by pay order.
Technical proposal carries 70 marks.
- Affidavit of non-blacklisting
"""


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(reminders, "today_pkt", lambda: TODAY)
    monkeypatch.setattr(main_mod, "today_pkt", lambda: TODAY)
    yield
    main_mod.app.dependency_overrides.clear()


def pdf(*pages: str) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((40, 60), text, fontsize=9)
    return doc.tobytes()


def tender(text=TENDER) -> int:
    r = client.post("/tenders", files={"file": ("t.pdf", pdf(text), "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def view(tid, fid):
    r = client.get(f"/tenders/{tid}/eligibility/{fid}")
    assert r.status_code == 200, r.text
    return {v["criterion"]["type"]: v for v in r.json()["verdicts"]}, r.json()


def add_doc(fid, doc_type, content, name="d.pdf"):
    r = client.post(f"/firms/{fid}/documents", files={"file": (name, content, "application/pdf")},
                    data={"doc_type": doc_type})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def read(fid, did):
    return client.post(f"/firms/{fid}/documents/{did}/read")


def confirm(fid, did, keep):
    return client.put(f"/firms/{fid}/documents/{did}/facts", json={"keep": keep})


def turnover_doc(fid, **by_year):
    text = "\n".join(f"Turnover {y[1:]}: Rs. {v:,}" for y, v in by_year.items())
    did = add_doc(fid, "financial", pdf(text))
    assert read(fid, did).status_code == 200
    assert confirm(fid, did, list(range(len(by_year)))).status_code == 200
    return did


# ---- extraction: evaluation criteria and citations ----
def test_prompt_adds_evaluation_and_citations_without_changing_the_criteria_rules():
    from app.ai.prompts import EXTRACT_V2, EXTRACT_V3
    assert '"evaluation_criteria"' in EXTRACT_V3 and '"citations"' in EXTRACT_V3 and "{document}" in EXTRACT_V3
    assert all(line in EXTRACT_V3 for line in EXTRACT_V2.splitlines() if line.startswith("- "))


def test_evaluation_criteria_and_citations_reach_the_tender_view():
    _, body = view(tender(), firm())
    c = body["checklist"]
    assert [(e["page"], e["verified"]) for e in c["evaluation_criteria"]] == [(1, True)]
    assert {"closing_date", "pre_bid_meeting_date", "bid_security_amount_pkr"} <= set(c["citations"])
    assert all(x["verified"] for x in c["citations"].values())
    assert next(i for i in c["items"] if i["text"].startswith("Bid security"))["page"] == 1


def test_broken_extras_do_not_cost_the_extraction():
    pages = ["Closing date: 2026-12-15", "Bids are ranked on price."]

    class Messy(MockGateway):
        def extract_requirements(self, p):
            return {"closing_date": "2026-12-15", "evaluation_criteria": [
                        {"text": "Lowest price", "quote": "ranked on price", "page": 1}, {"text": "no page"}, "junk"],
                    "citations": {"closing_date": {"quote": "Closing date: 2026-12-15", "page": 2},
                                  "pre_bid_meeting_date": {"quote": "Closing", "page": 1},  # nothing extracted
                                  "title": {"quote": "x", "page": 1}, "procurement_method": "junk"}}
    ext = extract_tender(pages, Messy())
    assert [(e.page, e.verified) for e in ext.evaluation_criteria] == [(2, True)]  # miscounted page repaired
    assert set(ext.citations) == {"closing_date"} and ext.citations["closing_date"].page == 1

    class WorseShape(MockGateway):
        def extract_requirements(self, p):
            return {"evaluation_criteria": "none", "citations": []}
    assert extract_tender(pages, WorseShape()).citations == {}


def test_v4_prompt_adds_percentage_bid_security_to_v3():
    from app.ai.prompts import EXTRACT_V3, EXTRACT_V4
    assert '"bid_security_percent": number|null' in EXTRACT_V4 and '"bid_security_forms" |' in EXTRACT_V4
    changed = {line for line in EXTRACT_V3.splitlines() if line not in EXTRACT_V4.splitlines()}
    assert all("citations" in x or "named fields" in x or "set to null" in x or "closing_date" in x for x in changed)
    assert "four named" not in EXTRACT_V4 and "{document}" in EXTRACT_V4


def bid_checklist(pages=("Bid security: 2% of the bid price, as a bank guarantee.",), **fields):
    class Reads(MockGateway):
        def extract_requirements(self, p):
            return dict(fields)
    return build_checklist(extract_tender(list(pages), Reads()), today=TODAY)


QUOTE = {"quote": "2% of the bid price", "page": 1}


@pytest.mark.parametrize("fields, text", [
    ({"bid_security_amount_pkr": 500_000, "bid_security_forms": ["pay order"]},
     "Bid security Rs. 500,000 (pay order)"),  # unchanged wording keeps existing ticks
    ({"bid_security_percent": "2%", "bid_security_forms": ["bank guarantee"]}, "Bid security 2% (bank guarantee)"),
    ({"bid_security_percent": 2.5}, "Bid security 2.5% (form not stated)"),
    ({"bid_security_forms": ["pay order"]}, "Bid security (pay order): amount not read, check the document"),
])
def test_bid_security_is_listed_with_whatever_was_read(fields, text):
    c = bid_checklist(**fields)
    assert c["bid_security_found"] and [i["text"] for i in c["items"]] == [text]


@pytest.mark.parametrize("percent", [None, "", "2-5%", "two percent", 0, 250, True])
def test_unusable_percentage_is_dropped_without_failing(percent):
    c = bid_checklist(bid_security_percent=percent, citations={"bid_security_percent": QUOTE})
    assert not c["bid_security_found"] and c["items"] == [] and c["citations"] == {}


@pytest.mark.parametrize("field, value", [("bid_security_percent", 2), ("bid_security_forms", ["bank guarantee"])])
def test_bid_security_source_page_and_whether_it_was_confirmed(field, value):
    def item(**extra):
        return bid_checklist(**{field: value}, **extra)["items"][0]
    good = item(citations={field: QUOTE})
    assert (good["page"], good["verified"]) == (1, True)
    bad = item(citations={field: {"quote": "not in the document", "page": 1}})
    assert (bad["page"], bad["verified"]) == (1, False)
    none = item()
    assert (none["page"], none["verified"]) == (None, None)


def test_unconfirmed_required_document_is_flagged():
    c = bid_checklist(required_documents=[{"text": "Affidavit", "quote": "not in the document", "page": 1}])
    assert c["items"][0]["verified"] is False


def test_profile_keeps_ntn_and_staff():
    fid = firm(ntn="1234567-8", staff_count=14)
    got = client.get(f"/firms/{fid}").json()
    assert (got["ntn"], got["staff_count"]) == ("1234567-8", 14)
    assert client.post("/firms", json={"name": "x", "staff_count": -1}).status_code == 422


# ---- checklist ticks ----
def test_checklist_ticks_are_per_firm_and_private():
    tid, fid, other = tender(), firm(), firm()
    key = view(tid, fid)[1]["checklist"]["items"][0]["key"]

    def done(f):
        return {i["key"]: i["done"] for i in view(tid, f)[1]["checklist"]["items"]}[key]
    assert done(fid) is False
    for _ in range(2):  # idempotent
        assert client.put(f"/tenders/{tid}/checklist/{fid}", json={"key": key, "done": True}).status_code == 200
    assert done(fid) is True and done(other) is False
    assert client.put(f"/tenders/{tid}/checklist/{fid}", json={"key": "nope", "done": True}).status_code == 404
    bob = register("bob-ticks@example.com")
    assert bob.put(f"/tenders/{tid}/checklist/{fid}", json={"key": key, "done": False}).status_code == 404
    assert client.put(f"/tenders/{tid}/checklist/{fid}", json={"key": key, "done": False}).status_code == 200
    assert done(fid) is False
    client.put(f"/tenders/{tid}/checklist/{fid}", json={"key": key, "done": True})
    assert client.delete(f"/firms/{fid}").status_code == 200
    with SessionLocal() as db:
        assert db.query(ChecklistTick).filter_by(firm_id=fid).count() == 0


# ---- pre-bid reminders ----
def test_pre_bid_meeting_reminders_are_separate_from_closing_ones(monkeypatch):
    c = register("prebid@example.com")
    tid = c.post("/tenders", files={"file": ("t.pdf", pdf(TENDER), "application/pdf")}).json()["id"]
    c.post(f"/tenders/{tid}/watch")

    def due(day):
        monkeypatch.setattr(reminders, "today_pkt", lambda: date(2026, 12, day))
        return {d["kind"]: d for d in client.get("/admin/reminders/due", headers=H).json()
                if d["to"] == "prebid@example.com"}

    def sent(d, **extra):
        body = {"watch_id": d["watch_id"], "days_left": d["days_left"], **extra}
        assert client.post("/admin/reminders/sent", headers=H, json=body).status_code == 200
    assert due(1) == {}  # meeting in 7 days, closing in 14
    got = due(5)
    assert set(got) == {"pre_bid"} and got["pre_bid"]["days_left"] == 3
    assert "pre-bid meeting in 3 days" in got["pre_bid"]["subject"] and "2026-12-08" in got["pre_bid"]["body"]
    sent(got["pre_bid"], kind="pre_bid")
    assert due(5) == {}
    got = due(8)  # meeting today, and the 7-day closing reminder
    assert got["pre_bid"]["days_left"] == 0 and got["closing"]["days_left"] == 7
    sent(got["closing"])  # a body without "kind" means the closing reminder
    assert set(due(8)) == {"pre_bid"}
    assert set(due(9)) == set()  # the meeting is over
    assert client.post("/admin/reminders/sent", headers=H,
                       json={"watch_id": got["closing"]["watch_id"], "days_left": 1, "kind": "other"}).status_code == 422
    watch = c.get("/watches").json()[0]
    assert watch["pre_bid_date"] == "2026-12-08"


def test_no_pre_bid_reminder_for_a_closed_tender(monkeypatch):
    monkeypatch.setattr(main_mod.settings, "extract_on_ingest", "all")
    monkeypatch.setattr(main_mod.settings, "max_eager_extractions_per_day", 0)
    monkeypatch.setattr(main_mod, "fetch_pdf", lambda url: pdf(TENDER))
    c = register("prebid-closed@example.com")
    item = {**ITEM, "source_id": "PB1", "closing": "Nov 30, 2026 11:00 AM"}  # listing says it already closed
    tid = client.post("/ingest/tenders", json=item, headers=H).json()["id"]
    c.post(f"/tenders/{tid}/watch")
    monkeypatch.setattr(reminders, "today_pkt", lambda: date(2026, 12, 7))
    assert not [d for d in client.get("/admin/reminders/due", headers=H).json() if d["to"] == "prebid-closed@example.com"]


# ---- figures read from firm documents ----
def test_figures_count_only_after_confirmation():
    tid, fid = tender(), firm()
    before = view(tid, fid)[0]["min_turnover"]
    did = add_doc(fid, "financial", pdf("Turnover 2025: Rs. 40,000,000"))
    r = read(fid, did)
    assert r.status_code == 200 and r.json()["facts"]["confirmed"] is False
    assert r.json()["facts"]["items"] == [{"year": "2025", "amount_pkr": 40_000_000, "page": 1, "verified": True,
                                           "quote": "Turnover 2025: Rs. 40,000,000"}]
    assert view(tid, fid)[0]["min_turnover"]["reason"] == before["reason"]
    assert confirm(fid, did, [0]).json()["facts"]["confirmed"] is True
    after = view(tid, fid)[0]["min_turnover"]
    assert after["verdict"] == "needs_review" and "disagree" in after["reason"] and "40,000,000" in after["reason"]
    assert client.delete(f"/firms/{fid}/documents/{did}/facts").json()["facts"] is None
    assert view(tid, fid)[0]["min_turnover"]["verdict"] == "met"


@pytest.mark.parametrize("profile, documents, verdict, words", [
    ({"2023": 80_000_000, "2024": 70_000_000, "2025": 90_000_000}, {"y2025": 90_000_000}, "met", "(1 of 3 years)"),
    ({"2025": 90_000_000}, {"y2023": 80_000_000, "y2024": 70_000_000}, "met", "2023, 2024"),
    ({"2025": 90_000_000}, {"y2023": 80_000_000, "y2024": 20_000_000}, "not_met", "Rs. 20,000,000"),
    ({"2025": 90_000_000}, {"y2024": 70_000_000}, "needs_review", "Only 2 of 3"),
    ({"2023": 80_000_000, "2024": 70_000_000, "2025": 90_000_000}, {"y2025": 90_400_000}, "met", "1 of 3"),  # rounding
    ({"2023": 80_000_000, "2024": 70_000_000, "2025": 90_000_000}, {"y2019": 5_000_000}, "met", "other years"),
])
def test_turnover_with_documents(profile, documents, verdict, words):
    fid = firm(turnover=profile)
    turnover_doc(fid, **documents)
    got = view(tender(), fid)[0]["min_turnover"]
    assert got["verdict"] == verdict and words in got["reason"], got


def test_two_documents_that_disagree_need_review():
    fid = firm(turnover={})
    turnover_doc(fid, y2023=80_000_000, y2024=70_000_000, y2025=90_000_000)
    turnover_doc(fid, y2025=60_000_000)
    got = view(tender(), fid)[0]["min_turnover"]
    assert got["verdict"] == "needs_review" and "2025" in got["reason"]


def test_experience_documents_never_make_similar_work_met():
    fid = firm(past_contracts=[])
    tid = tender()
    assert view(tid, fid)[0]["similar_contracts"]["verdict"] == "not_met"
    did = add_doc(fid, "experience", pdf("Contract: Supply of laptops, Rs. 12,000,000, 2024\n"
                                         "Contract: Laptops for schools, Rs. 15,000,000, 2025"))
    assert read(fid, did).status_code == 200 and confirm(fid, did, [0, 1]).status_code == 200
    got = view(tid, fid)[0]["similar_contracts"]
    assert got["verdict"] == "needs_review" and "2 contract(s)" in got["reason"]
    confirm(fid, did, [0])  # only one kept: not enough again
    assert view(tid, fid)[0]["similar_contracts"]["verdict"] == "not_met"


def test_profile_and_document_contracts_are_counted_together():
    fid = firm(past_contracts=[{"title": "Laptops for a college", "value_pkr": 20_000_000}])
    tid = tender()
    did = add_doc(fid, "experience", pdf("Contract: Supply of laptops, Rs. 12,000,000, 2024"))
    read(fid, did)
    assert view(tid, fid)[0]["similar_contracts"]["verdict"] == "not_met"  # unconfirmed figures do not count
    confirm(fid, did, [0])
    got = view(tid, fid)[0]["similar_contracts"]
    assert got["verdict"] == "needs_review" and "together list 2 contract(s)" in got["reason"]


def test_reading_is_limited_and_checked(monkeypatch):
    fid = firm()
    assert read(fid, add_doc(fid, "ntn", pdf("x"))).status_code == 400  # not a readable type
    assert read(fid, add_doc(fid, "financial", b"\x89PNG\r\n\x1a\n scan", "scan.png")).status_code == 400
    r = read(fid, add_doc(fid, "financial", pdf("")))
    assert r.status_code == 400 and "no selectable text" in r.json()["detail"]
    assert read(fid, add_doc(fid, "financial", b"%PDF-1.4 broken")).status_code == 400
    did = add_doc(fid, "financial", pdf("Turnover 2025: Rs. 40,000,000"))
    assert confirm(fid, did, [0]).status_code == 409  # not read yet
    monkeypatch.setattr(doc_facts, "MAX_CHARS", 5)
    assert read(fid, did).status_code == 400
    monkeypatch.setattr(doc_facts, "MAX_CHARS", 120_000)
    bob = register("bob-read@example.com")
    assert bob.post(f"/firms/{fid}/documents/{did}/read").status_code == 404
    assert bob.put(f"/firms/{fid}/documents/{did}/facts", json={"keep": []}).status_code == 404


def test_invented_figures_cannot_be_confirmed_and_provider_errors_are_reported():
    fid = firm()
    did = add_doc(fid, "financial", pdf("Turnover 2025: Rs. 40,000,000"))

    class Inventor(MockGateway):
        def read_document(self, kind, pages):
            return {"turnover": [{"year": "2025", "amount_pkr": 999, "quote": "Turnover was enormous", "page": 1},
                                 {"year": "last", "amount_pkr": 5, "quote": "Turnover", "page": 1},
                                 {"year": "2024", "amount_pkr": -1, "quote": "Turnover", "page": 1}, "junk"]}
    main_mod.app.dependency_overrides[get_gateway] = lambda: Inventor()
    items = read(fid, did).json()["facts"]["items"]
    assert [(i["amount_pkr"], i["verified"]) for i in items] == [(999, False)]
    assert confirm(fid, did, [0]).status_code == 400 and confirm(fid, did, [5]).status_code == 400

    class Down(MockGateway):
        def read_document(self, kind, pages):
            raise RuntimeError("down")

    class Garbled(MockGateway):
        def read_document(self, kind, pages):
            import json
            return json.loads("{")
    for broken in (Down, Garbled):
        main_mod.app.dependency_overrides[get_gateway] = lambda: broken()
        assert read(fid, did).status_code == 502


def test_document_text_is_kept_out_of_traces(monkeypatch):
    import json

    import httpx
    from app.ai.gateway import OpenAIGateway
    seen = []
    real = gateway_mod.track

    def spy(provider, model, purpose, prompt=None):
        seen.append((purpose, prompt))
        return real(provider, model, purpose, prompt)
    reply = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"turnover": []})}}]}
    monkeypatch.setattr(gateway_mod, "track", spy)
    monkeypatch.setattr(httpx, "post", lambda url, headers, json, timeout: httpx.Response(
        200, json=reply, request=httpx.Request("POST", url)))
    gw = OpenAIGateway()
    gw.read_document("financial", ["SECRET FIGURES"])
    gw.judge_similarity("laptops", ["SECRET CONTRACT"])
    assert seen == [("document", None), ("similar", None)]


# ---- similar-work suggestion ----
def test_similar_contracts_are_suggested_not_decided():
    tid = tender()
    fid = firm(past_contracts=[{"title": "Laptops for a university", "value_pkr": 20_000_000},
                               {"title": "Road repair", "value_pkr": 30_000_000},
                               {"title": "Small laptops order", "value_pkr": 1_000}])
    verdicts, _ = view(tid, fid)
    index = verdicts["similar_contracts"]["index"]
    r = client.post(f"/tenders/{tid}/eligibility/{fid}/similar", json={"index": index})
    assert r.status_code == 200, r.text
    got = {c["title"]: (c["similar"], c["meets_value"]) for c in r.json()["contracts"]}
    assert got == {"Laptops for a university": (True, True), "Road repair": (False, True),
                   "Small laptops order": (True, False)}
    assert r.json()["required"] == 2
    assert view(tid, fid)[0]["similar_contracts"]["verdict"] == "needs_review"
    wrong = verdicts["min_turnover"]["index"]
    for body in ({"index": wrong}, {"index": 99}):
        assert client.post(f"/tenders/{tid}/eligibility/{fid}/similar", json=body).status_code == 400
    bob = register("bob-similar@example.com")
    assert bob.post(f"/tenders/{tid}/eligibility/{fid}/similar", json={"index": index}).status_code == 404


def test_contracts_from_profile_and_documents_are_not_listed_twice():
    from app.models import Firm, FirmDocument
    f = Firm(past_contracts=[{"title": "Laptops", "value_pkr": 5}])
    doc = FirmDocument(doc_type="experience", title="Certificate", facts={"confirmed": True, "items": [
        {"title": "laptops ", "value_pkr": 5, "verified": True}, {"title": "Printers", "value_pkr": 7, "verified": True},
        {"title": "Invented", "value_pkr": 9, "verified": False}]})
    assert [(c["title"], c["source"]) for c in doc_facts.contracts_of(f, [doc])] == [
        ("Laptops", "profile"), ("Printers", "Certificate")]
