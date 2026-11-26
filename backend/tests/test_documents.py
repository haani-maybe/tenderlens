"""Firm document vault: storage, ownership, and how documents change verdicts and the checklist."""
import os
from datetime import date

import pytest

from test_flow import client, firm, register, upload  # sets the test environment and creates the logged-in client

from app.db import SessionLocal
from app.models import FirmDocument
from app.services import documents, reminders

TODAY = date(2026, 12, 1)  # the uploaded test tender closes 2026-12-15
PDF = b"%PDF-1.4 certificate"
PNG = b"\x89PNG\r\n\x1a\n image"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(reminders, "today_pkt", lambda: TODAY)
    import app.main as main_mod
    monkeypatch.setattr(main_mod, "today_pkt", lambda: TODAY)


def add(fid, doc_type="atl", expires="", content=PDF, name="cert.pdf", title="", c=client):
    return c.post(f"/firms/{fid}/documents", files={"file": (name, content, "application/pdf")},
                  data={"doc_type": doc_type, "title": title, "expires_on": expires})


def view(tid, fid):
    r = client.get(f"/tenders/{tid}/eligibility/{fid}")
    assert r.status_code == 200, r.text
    body = r.json()
    return {v["criterion"]["type"]: v for v in body["verdicts"]}, body["checklist"]


def stored_paths(fid):
    with SessionLocal() as db:
        return [d.path for d in db.query(FirmDocument).filter_by(firm_id=fid)]


def test_upload_list_download_delete():
    fid = firm()
    r = add(fid, "ntn", "2027-06-30", PNG, name="..\\..\\evil/scan.png", title="  NTN scan ")
    assert r.status_code == 200, r.text
    doc = r.json()
    assert (doc["title"], doc["filename"], doc["state"], doc["expires_on"]) == ("NTN scan", "scan.png", "valid", "2027-06-30")
    path = stored_paths(fid)[0]
    assert os.path.basename(path) != "scan.png" and path.endswith(".png")  # stored under a generated name
    listed = client.get(f"/firms/{fid}/documents").json()
    assert [d["id"] for d in listed["documents"]] == [doc["id"]] and {"key": "atl", "label": documents.DOC_TYPES["atl"]} in listed["types"]
    got = client.get(f"/firms/{fid}/documents/{doc['id']}/file")
    assert got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["content-disposition"].startswith("attachment") and got.headers["x-content-type-options"] == "nosniff"
    assert client.delete(f"/firms/{fid}/documents/{doc['id']}").status_code == 200
    assert not os.path.exists(path) and client.get(f"/firms/{fid}/documents").json()["documents"] == []


def test_upload_is_validated(monkeypatch):
    fid = firm()
    assert add(fid, "passport").status_code == 400
    assert add(fid, content=b"MZ not a document", name="x.pdf").status_code == 400  # the name is not trusted
    assert add(fid, expires="30/06/2027").status_code == 400
    monkeypatch.setattr(documents, "MAX_BYTES", 10)
    assert add(fid).status_code == 400
    monkeypatch.setattr(documents, "MAX_BYTES", 1000)
    monkeypatch.setattr(documents, "MAX_PER_FIRM", 1)
    assert add(fid).status_code == 200
    assert add(fid).status_code == 400
    assert len(stored_paths(fid)) == 1


def test_documents_are_private_to_the_firm_owner():
    fid, other_fid = firm(), firm()
    did = add(fid).json()["id"]
    bob = register("bob-docs@example.com")
    for method, path in [("get", f"/firms/{fid}/documents"), ("get", f"/firms/{fid}/documents/{did}/file"),
                         ("delete", f"/firms/{fid}/documents/{did}")]:
        assert getattr(bob, method)(path).status_code == 404, path
    assert add(fid, c=bob).status_code == 404
    bobs = bob.post("/firms", json={"name": "BobCo"}).json()["id"]
    assert bob.get(f"/firms/{bobs}/documents/{did}/file").status_code == 404  # not through a firm of his own either
    assert client.get(f"/firms/{other_fid}/documents/{did}/file").status_code == 404  # nor the owner's other firm
    assert len(stored_paths(fid)) == 1


def test_deleting_a_firm_removes_its_documents():
    fid = firm()
    add(fid)
    add(fid, "ntn")
    paths = stored_paths(fid)
    assert client.delete(f"/firms/{fid}").status_code == 200
    assert stored_paths(fid) == [] and not any(os.path.exists(p) for p in paths)


@pytest.mark.parametrize("profile, expiries, verdict, words", [
    (True, [], "met", "No supporting document"),
    (False, [], "not_met", "No supporting document"),
    (True, ["2027-01-01"], "met", "valid until 2027-01-01"),
    (True, [""], "met", "no expiry date entered"),
    (True, ["2026-12-15"], "met", "Supported by"),  # good through the closing day itself
    (True, ["2026-11-30"], "not_met", "expired on 2026-11-30"),
    (True, ["2026-12-10"], "needs_review", "before the tender closes"),
    (False, ["2027-01-01"], "needs_review", "profile says no"),
    (False, ["2026-11-30"], "not_met", "expired"),
    (True, ["2026-11-30", "2027-01-01"], "met", "2027-01-01"),  # a renewal replaces the expired one
])
def test_certificate_verdicts(profile, expiries, verdict, words):
    fid = firm(atl_active=profile)
    for e in expiries:
        assert add(fid, "atl", e).status_code == 200
    got = view(upload(), fid)[0]["atl_status"]
    assert got["verdict"] == verdict and words in got["reason"], got
    assert len(got["evidence"]) == (1 if expiries else 0)


def test_supporting_documents_do_not_change_verdicts():
    tid, fid = upload(), firm()
    before = view(tid, fid)[0]
    add(fid, "financial", "2020-01-01")
    add(fid, "experience")
    after = view(tid, fid)[0]
    for kind in ("min_turnover", "min_experience_years", "similar_contracts"):
        assert after[kind]["verdict"] == before[kind]["verdict"] and after[kind]["reason"] == before[kind]["reason"]
        assert len(after[kind]["evidence"]) == 1
    assert after["epads_registration"]["evidence"] == []  # a financial statement says nothing about EPADS


def test_unverified_requirement_is_not_settled_by_a_document():
    verdicts = [{"criterion": {"type": "atl_status", "verified": False}, "verdict": "needs_review", "reason": "r"}]
    doc = FirmDocument(id=1, doc_type="atl", title="t", filename="f", size=1, expires_on=date(2020, 1, 1))
    documents.attach_to_verdicts(verdicts, [doc], TODAY, None)
    assert (verdicts[0]["verdict"], verdicts[0]["reason"], verdicts[0]["evidence"]) == ("needs_review", "r", [])


def test_checklist_shows_what_is_on_file():
    tid, fid = upload(), firm()

    def blacklist_item():
        items = view(tid, fid)[1]["items"]
        bid = next(i for i in items if i["text"].startswith("Bid security"))
        assert bid["status"] is None and bid["matches"] == []  # tender-specific, never matched
        return next(i for i in items if "blacklisting" in i["text"])
    assert blacklist_item()["status"] == "missing"
    add(fid, "non_blacklisting", "2026-12-05")
    assert blacklist_item()["status"] == "expires_before_closing"
    add(fid, "non_blacklisting", "2027-12-05", title="Fresh affidavit")
    item = blacklist_item()
    assert item["status"] == "valid" and item["matches"][0]["document"]["title"] == "Fresh affidavit"


def test_checklist_status_is_the_worst_of_its_types():
    items = [{"text": "FBR (GSTN/NTN)"}]
    ntn = FirmDocument(id=1, doc_type="ntn", title="NTN", filename="f", size=1, expires_on=None)
    documents.attach_to_checklist(items, [ntn], TODAY, None)
    assert items[0]["status"] == "missing"
    assert {m["type"]: m["status"] for m in items[0]["matches"]} == {"ntn": "valid", "gst": "missing"}


@pytest.mark.parametrize("text, types", [
    # wording taken from stored PPRA tenders
    ("Active Tax Payer List (one year)", ["atl"]),
    ("Must be registered on EPADS v2.0", ["epads"]),
    ("FBR (GSTN/NTN)", ["ntn", "gst"]),
    ("Sales Tax certificate", ["gst"]),
    ("Legal registration in Pakistan", ["registration"]),
    ("PEC C-5 certificate", ["pec"]),
    ("Income Tax Returns (FBR) for last 3 years", ["financial"]),
    ("Letter of Awards / Project Completion Certificates", ["experience"]),
    ("OEM Authorization Certificate", ["authorization"]),
    ("Affidavate for not blacklisting", ["non_blacklisting"]),
    ("The bidder shall not have been blacklisted, suspended or debarred by any department", ["non_blacklisting"]),
    ("Valid ISO-18001/ISO-45001 Certificate (Only for Manufacturer)", ["quality"]),
    ("MANNER AND MECHANISM TO BLACKLISTING/ CROSS DEBARRING OF SUPPLIER OR CONTRACTOR", []),
    ("Requirement of PEC registration may be added in case of disposal of civil works.", []),
    ("A bidder not doing business within Pakistan is represented by a PEC registered partner", []),
    ("Bid security or Bid Securing Declaration furnished in accordance with ITB 17", []),
    ("GST Deposit record", []),
    ("Technical specifications of the quoted item", []),
])
def test_requirement_wording_matches_document_types(text, types):
    assert documents.match_types(text) == types
