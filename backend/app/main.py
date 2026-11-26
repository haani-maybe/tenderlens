import hmac
import json
import os
import threading
import uuid
from datetime import date
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, defer

from sqlalchemy import or_

from . import ratelimit
from .ai.usage import BudgetExceeded, usage_ref
from .ai.usage import summary as usage_summary
from .ai.gateway import AIGateway, get_gateway
from .auth import current_user, hash_password, make_token, owned_firm, verify_password
from .config import settings
from .db import get_db
from .migrate import run_migrations
from .models import ChecklistTick, Firm, FirmDocument, Tender, TenderWatch, User
from .schemas import CriterionType, FirmIn, IngestIn, TenderExtraction
from .services.eligibility import build_checklist, check_tender
from .services.extraction import extract_tender
from .services.ingest import fetch_pdf
from .services.parsing import parse_pdf
from .services.embeddings import firm_text, tender_text
from .services.relevance import score_tender, with_similarity
from .services.chunk_vectors import ensure_chunk_vectors
from .services.vectors import nearest_chunks, tender_similarities
from .services.qa import ask
from .services import doc_facts, documents
from .services.reminders import (closing_date_of, days_left, due_reminders, is_closed, mark_sent, parse_closing_text,
                                 pre_bid_date_of, today_pkt, update_closing)
from .services.screening import ensure_extracted, extract_now, wants_extraction_on_ingest

run_migrations()
app = FastAPI(title="TenderLens")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"ok": True}


# ---- firms ----
class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


@app.post("/auth/register")
def register(body: Credentials, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return {"token": make_token(user.id), "email": user.email}


@app.post("/auth/login")
def login(body: Credentials, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if ratelimit.is_blocked(email):
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    user = db.query(User).filter_by(email=email).first()
    # Same error for unknown email and wrong password.
    if not user or not verify_password(body.password, user.password_hash):
        ratelimit.record_failure(email)
        raise HTTPException(401, "Wrong email or password")
    ratelimit.clear(email)
    return {"token": make_token(user.id), "email": user.email}


@app.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email}


# ---- firms (private: each belongs to one user) ----
@app.post("/firms")
def create_firm(body: FirmIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    firm = Firm(**body.model_dump(), owner_id=user.id)
    db.add(firm)
    db.commit()
    return {"id": firm.id}


@app.put("/firms/{firm_id}")
def update_firm(body: FirmIn, firm: Firm = Depends(owned_firm), db: Session = Depends(get_db)):
    for k, v in body.model_dump().items():
        setattr(firm, k, v)
    firm.embedding, firm.embedding_model = None, None  # sectors may have changed; re-embedded on next shortlist
    db.commit()
    return {"id": firm.id}


@app.delete("/firms/{firm_id}")
def delete_firm(firm: Firm = Depends(owned_firm), db: Session = Depends(get_db)):
    firm_id = firm.id
    db.query(ChecklistTick).filter_by(firm_id=firm_id).delete()
    docs = db.query(FirmDocument).filter_by(firm_id=firm_id).all()
    paths = [d.path for d in docs]
    for d in docs:
        db.delete(d)
    db.flush()  # documents go first: they reference the firm
    db.delete(firm)
    db.commit()
    documents.remove_files(paths)  # only once the rows are really gone
    return {"deleted": firm_id}


# ---- document vault (private to the firm's owner) ----
def _document(doc_id: int, firm: Firm = Depends(owned_firm), db: Session = Depends(get_db)) -> FirmDocument:
    doc = db.get(FirmDocument, doc_id)
    if not doc or doc.firm_id != firm.id:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/firms/{firm_id}/documents")
def list_documents(firm: Firm = Depends(owned_firm), db: Session = Depends(get_db)):
    today = today_pkt()
    rows = db.query(FirmDocument).filter_by(firm_id=firm.id).order_by(FirmDocument.id.desc()).all()
    return {"types": [{"key": k, "label": v} for k, v in documents.DOC_TYPES.items()],
            "documents": [documents.public(d, today) for d in rows]}


@app.post("/firms/{firm_id}/documents")
def add_document(
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    title: str = Form(""),
    expires_on: str = Form(""),
    firm: Firm = Depends(owned_firm),
    db: Session = Depends(get_db),
):
    try:
        expiry = date.fromisoformat(expires_on) if expires_on.strip() else None
    except ValueError:
        raise HTTPException(400, "Expiry date should look like 2027-06-30")
    try:
        doc = documents.store(db, firm.id, file.file.read(documents.MAX_BYTES + 1), file.filename or "", doc_type,
                              title, expiry)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return documents.public(doc, today_pkt())


@app.get("/firms/{firm_id}/documents/{doc_id}/file")
def download_document(doc: FirmDocument = Depends(_document)):
    if not os.path.exists(doc.path):
        raise HTTPException(404, "The file is missing")
    return FileResponse(doc.path, media_type=doc.content_type, filename=doc.filename,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@app.post("/firms/{firm_id}/documents/{doc_id}/read")
def read_document(doc: FirmDocument = Depends(_document), db: Session = Depends(get_db),
                  gateway: AIGateway = Depends(get_gateway)):
    """Send this file's text to the AI provider and store the figures it finds, unconfirmed."""
    try:
        with usage_ref(f"firm:{doc.firm_id}"):
            facts = doc_facts.read_facts(doc, gateway)
    except json.JSONDecodeError:  # a ValueError too, but the provider's fault
        raise HTTPException(502, "The AI provider returned an unreadable answer; try again")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except BudgetExceeded as e:
        raise HTTPException(402, str(e))
    except Exception:
        raise HTTPException(502, "Could not read the document with the AI provider; try again")
    doc.facts = facts
    db.commit()
    return documents.public(doc, today_pkt())


class Confirm(BaseModel):
    keep: list[int]  # positions of the figures the owner says are right; the others are discarded


@app.put("/firms/{firm_id}/documents/{doc_id}/facts")
def confirm_facts(body: Confirm, doc: FirmDocument = Depends(_document), db: Session = Depends(get_db)):
    if not doc.facts:
        raise HTTPException(409, "Read the document first")
    items = doc.facts["items"]
    if any(not 0 <= i < len(items) or not items[i]["verified"] for i in body.keep):
        raise HTTPException(400, "Only figures whose quote was found in the document can be confirmed")
    kept = [items[i] for i in sorted(set(body.keep))]
    doc.facts = {"items": kept, "confirmed": True} if kept else None
    db.commit()
    return documents.public(doc, today_pkt())


@app.delete("/firms/{firm_id}/documents/{doc_id}/facts")
def forget_facts(doc: FirmDocument = Depends(_document), db: Session = Depends(get_db)):
    doc.facts = None
    db.commit()
    return documents.public(doc, today_pkt())


@app.delete("/firms/{firm_id}/documents/{doc_id}")
def delete_document(doc: FirmDocument = Depends(_document), db: Session = Depends(get_db)):
    doc_id, path = doc.id, doc.path
    db.delete(doc)
    db.commit()
    documents.remove_files([path])
    return {"deleted": doc_id}


@app.get("/firms")
def list_firms(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Firm).filter_by(owner_id=user.id).order_by(Firm.id).all()
    return [{"id": f.id, "name": f.name, "sectors": f.sectors} for f in rows]


@app.get("/firms/{firm_id}")
def get_firm(firm: Firm = Depends(owned_firm)):
    return {c.name: getattr(firm, c.name) for c in Firm.__table__.columns if c.name != "owner_id"}


# ---- tenders ----
def store_tender(db: Session, gateway: AIGateway, content: bytes, filename: str, extract: bool = True, **meta) -> Tender:
    """Save PDF bytes, parse pages, embed, and (if `extract`) extract requirements. Raises ValueError if unreadable.
    With extract=False the tender is stored as "ingested" and read later (see services/screening.py)."""
    os.makedirs(settings.upload_dir, exist_ok=True)
    path = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}.pdf")
    with open(path, "wb") as f:
        f.write(content)
    try:
        pages = parse_pdf(path)
    except Exception:
        os.remove(path)
        raise ValueError("Could not read this PDF")
    tender = Tender(filename=filename, pdf_path=path, pages=pages, **meta)
    if extract:
        try:
            tender.extraction = extract_tender(pages, gateway).model_dump(mode="json")
            tender.status = "extracted"
        except BudgetExceeded:
            os.remove(path)
            raise
        except Exception:
            tender.status = "extraction_failed"  # shown as "read manually" in the UI
    else:
        tender.status = "ingested"
    try:
        tender.embedding = gateway.embed([tender_text(tender)], "document")[0]
        tender.embedding_model = gateway.embed_model_id
    except Exception:
        tender.embedding = None  # rules-only until embedded by /admin/embed-missing
        tender.embedding_model = None
    db.add(tender)
    db.commit()
    return tender


def visible_to(user: User):
    """Public PPRA tenders plus the user's own uploads."""
    return or_(Tender.uploaded_by.is_(None), Tender.uploaded_by == user.id)


@app.post("/tenders")
def upload_tender(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    gateway: AIGateway = Depends(get_gateway),
):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")
    try:
        tender = store_tender(db, gateway, file.file.read(), file.filename, uploaded_by=user.id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except BudgetExceeded as e:
        raise HTTPException(402, str(e))
    return {"id": tender.id, "status": tender.status}


@app.get("/tenders")
def list_tenders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Tender).filter(visible_to(user)).order_by(Tender.id.desc()).limit(100).all()
    return [{"id": t.id, "title": t.title or t.filename, "agency": t.agency, "source_id": t.source_id,
             "closing": t.closing_text, "status": t.status} for t in rows]


def require_token(token: str) -> None:
    if not settings.ingest_token:
        raise HTTPException(503, "Ingestion is disabled: INGEST_TOKEN is not set")
    if not hmac.compare_digest(token, settings.ingest_token):
        raise HTTPException(401, "Bad ingest token")


@app.post("/admin/embed-missing")
def embed_missing(x_ingest_token: str = Header(default=""), db: Session = Depends(get_db),
                  gateway: AIGateway = Depends(get_gateway)):
    require_token(x_ingest_token)
    done = failed = 0
    mid = gateway.embed_model_id
    # Also re-embeds tenders made by a different model, so switching EMBED_BACKEND is just a re-run.
    stale = Tender.embedding.is_(None) | Tender.embedding_model.is_(None) | (Tender.embedding_model != mid)
    for t in db.query(Tender).filter(stale).all():
        try:
            t.embedding = gateway.embed([tender_text(t)], "document")[0]
            t.embedding_model = mid
            done += 1
        except Exception:
            failed += 1
    db.commit()
    return {"embedded": done, "failed": failed}


# Each ingest downloads a PDF while holding a database connection. If a client sends many at once, extra ones wait
# here instead of exhausting the connection pool (seen on the first full n8n run: 24 of 150 failed that way).
_ingest_slots = threading.Semaphore(3)


@app.post("/ingest/tenders")
def ingest_tender(
    body: IngestIn,
    x_ingest_token: str = Header(default=""),
    db: Session = Depends(get_db),
    gateway: AIGateway = Depends(get_gateway),
):
    require_token(x_ingest_token)
    with _ingest_slots:
        return _ingest_one(body, db, gateway)


def _ingest_one(body: IngestIn, db: Session, gateway: AIGateway):
    existing = db.query(Tender).filter_by(source=body.source, source_id=body.source_id).first()
    if existing:
        # Not downloaded or read again, but an extended (or shortened) deadline on the listing is picked up.
        moved = update_closing(db, existing, body.closing)
        return {"id": existing.id, "status": existing.status, "duplicate": True, "closing_changed": moved}
    try:
        content = fetch_pdf(body.pdf_url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(502, "Could not download the tender document")  # n8n alerts; next run retries
    try:
        tender = store_tender(db, gateway, content, f"{body.source_id}.pdf", extract=False, source=body.source,
                              source_id=body.source_id, source_url=body.detail_url, title=body.title,
                              agency=body.agency, category=body.category, sector=body.sector,
                              closing_text=body.closing)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if wants_extraction_on_ingest(db, tender):
        try:
            extract_now(db, tender, gateway)
        except BudgetExceeded:
            pass  # stays "ingested"; read on first open once the cap allows it
    return {"id": tender.id, "status": tender.status, "duplicate": False}


def _tender(tender_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Tender:
    tender = db.get(Tender, tender_id)
    if not tender or (tender.uploaded_by is not None and tender.uploaded_by != user.id):
        raise HTTPException(404, "Tender not found")
    return tender


@app.get("/tenders/{tender_id}")
def get_tender(t: Tender = Depends(_tender)):
    return {"id": t.id, "filename": t.filename, "status": t.status, "page_count": len(t.pages),
            "extraction": t.extraction}


@app.get("/tenders/{tender_id}/pages/{page}")
def get_page(page: int, t: Tender = Depends(_tender)):
    if not 1 <= page <= len(t.pages):
        raise HTTPException(404, "Page not found")
    return {"page": page, "text": t.pages[page - 1]}


# ---- tracking and deadline reminders ----
@app.post("/tenders/{tender_id}/watch")
def watch_tender(t: Tender = Depends(_tender), user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.query(TenderWatch).filter_by(user_id=user.id, tender_id=t.id).first():
        db.add(TenderWatch(user_id=user.id, tender_id=t.id, sent_days=[]))
        db.commit()
    cd = closing_date_of(t)
    return {"watching": True, "closing_date": cd, "days_left": days_left(t),
            "note": None if cd else "No closing date is known for this tender, so no reminders can be sent."}


@app.delete("/tenders/{tender_id}/watch")
def unwatch_tender(t: Tender = Depends(_tender), user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.query(TenderWatch).filter_by(user_id=user.id, tender_id=t.id).delete()
    db.commit()
    return {"watching": False}


@app.get("/watches")
def list_watches(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(TenderWatch, Tender).join(Tender, TenderWatch.tender_id == Tender.id) \
        .filter(TenderWatch.user_id == user.id).all()
    out = [{"tender_id": t.id, "title": t.title or t.filename, "agency": t.agency, "url": t.source_url,
            "closing_date": closing_date_of(t), "days_left": days_left(t), "reminders_sent": w.sent_days or [],
            "pre_bid_date": pre_bid_date_of(t),
            "days_to_pre_bid": (pre_bid_date_of(t) - today_pkt()).days if pre_bid_date_of(t) else None}
           for w, t in rows]
    # soonest deadline first; tenders with no known date last
    return sorted(out, key=lambda x: (x["days_left"] is None, x["days_left"] if x["days_left"] is not None else 0))


@app.get("/admin/reminders/due")
def reminders_due(x_ingest_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Emails that should go out now; the n8n reminder workflow sends them and then calls /admin/reminders/sent."""
    require_token(x_ingest_token)
    return due_reminders(db)


@app.get("/admin/usage")
def usage(days: int = 30, x_ingest_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Model usage and estimated spend (see app/ai/usage.py)."""
    require_token(x_ingest_token)
    return usage_summary(db, max(1, min(days, 365)))


class ReminderSent(BaseModel):
    watch_id: int
    days_left: int
    kind: Literal["closing", "pre_bid"] = "closing"


@app.post("/admin/reminders/sent")
def reminders_sent(body: ReminderSent, x_ingest_token: str = Header(default=""), db: Session = Depends(get_db)):
    require_token(x_ingest_token)
    if not mark_sent(db, body.watch_id, body.days_left, body.kind):
        raise HTTPException(404, "Watch not found")
    return {"ok": True}


@app.get("/firms/{firm_id}/shortlist")
def shortlist(include_borderline: bool = True, firm: Firm = Depends(owned_firm),
              user: User = Depends(current_user), db: Session = Depends(get_db),
              gateway: AIGateway = Depends(get_gateway)):
    if (firm.embedding is None or firm.embedding_model != gateway.embed_model_id) and firm.sectors:
        try:
            firm.embedding = gateway.embed([firm_text(firm)], "query")[0]
            firm.embedding_model = gateway.embed_model_id
            db.commit()
        except Exception:
            pass  # rules-only
    out = []
    # Closed tenders are dropped before the limit, so they cannot crowd out open ones.
    dates = (db.query(Tender.id, Tender.closing_text, Tender.extraction)
             .filter(visible_to(user)).order_by(Tender.id.desc()).all())
    open_ids = [row.id for row in dates if not is_closed(row)][:500]
    tenders = (db.query(Tender).options(defer(Tender.embedding))  # similarities come from the database, not Python
               .filter(Tender.id.in_(open_ids)).order_by(Tender.id.desc()).all())
    sims = tender_similarities(db, firm.embedding, firm.embedding_model, [t.id for t in tenders])
    for t in tenders:
        r = with_similarity(score_tender(t, firm), sims.get(t.id))
        if r["level"] == "relevant" or (include_borderline and r["level"] == "borderline"):
            out.append({"id": t.id, "title": t.title or t.filename, "agency": t.agency, "closing": t.closing_text,
                        "source_id": t.source_id, "url": t.source_url, "status": t.status, **r})
    return sorted(out, key=lambda x: -x["score"])


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/tenders/{tender_id}/ask")
def ask_tender(body: Question, t: Tender = Depends(_tender), gateway: AIGateway = Depends(get_gateway),
               db: Session = Depends(get_db)):
    dense = None
    if settings.qa_retrieval == "hybrid" and ensure_chunk_vectors(db, t, gateway):
        mid = gateway.embed_model_id
        dense = lambda qvec, k: nearest_chunks(db, t.id, mid, qvec, k)  # noqa: E731 - runs in the database
    with usage_ref(f"tender:{t.id}"):
        return ask(body.question, t.pages, gateway, None, dense)


def _extraction_of(db: Session, t: Tender, gateway: AIGateway) -> TenderExtraction:
    try:
        ensure_extracted(db, t, gateway)  # PPRA tenders are read the first time someone opens them
    except BudgetExceeded as e:
        raise HTTPException(402, str(e))
    if not t.extraction:
        raise HTTPException(409, "Tender has no extracted requirements")
    return TenderExtraction.model_validate(t.extraction)


@app.get("/tenders/{tender_id}/eligibility/{firm_id}")
def eligibility(t: Tender = Depends(_tender), firm: Firm = Depends(owned_firm), db: Session = Depends(get_db),
                gateway: AIGateway = Depends(get_gateway)):
    ext = _extraction_of(db, t, gateway)
    verdicts = check_tender(ext, firm)
    checklist = build_checklist(ext, parse_closing_text(t.closing_text))
    docs = db.query(FirmDocument).filter_by(firm_id=firm.id).all()
    today, closing = today_pkt(), checklist["closing_date"]
    documents.attach_to_verdicts(verdicts, docs, today, closing)
    doc_facts.attach_facts(verdicts, firm, docs)
    documents.attach_to_checklist(checklist["items"], docs, today, closing)
    done = {row.item_key for row in db.query(ChecklistTick).filter_by(firm_id=firm.id, tender_id=t.id)}
    for item in checklist["items"]:
        item["done"] = item["key"] in done
    return {"tender": {"title": t.title or ext.title or t.filename, "url": t.source_url},
            "verdicts": verdicts, "checklist": checklist}


class Tick(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    done: bool


@app.put("/tenders/{tender_id}/checklist/{firm_id}")
def tick_item(body: Tick, t: Tender = Depends(_tender), firm: Firm = Depends(owned_firm), db: Session = Depends(get_db)):
    if not t.extraction:
        raise HTTPException(409, "Tender has no extracted requirements")
    items = build_checklist(TenderExtraction.model_validate(t.extraction))["items"]
    if body.key not in {i["key"] for i in items}:
        raise HTTPException(404, "No such checklist item")
    mine = db.query(ChecklistTick).filter_by(firm_id=firm.id, tender_id=t.id, item_key=body.key)
    if body.done and not mine.first():
        db.add(ChecklistTick(firm_id=firm.id, tender_id=t.id, item_key=body.key))
    elif not body.done:
        mine.delete()
    db.commit()
    return {"key": body.key, "done": body.done}


class Compare(BaseModel):
    index: int = Field(ge=0)  # position of the similar-contracts criterion, as given in the eligibility response


@app.post("/tenders/{tender_id}/eligibility/{firm_id}/similar")
def compare_contracts(body: Compare, t: Tender = Depends(_tender), firm: Firm = Depends(owned_firm),
                      db: Session = Depends(get_db), gateway: AIGateway = Depends(get_gateway)):
    """Which of the firm's contracts look similar to what the tender asks for: a suggestion, never a verdict."""
    ext = _extraction_of(db, t, gateway)
    criterion = ext.criteria[body.index] if body.index < len(ext.criteria) else None
    if not criterion or criterion.type != CriterionType.similar_contracts or not criterion.verified:
        raise HTTPException(400, "Not a similar-contracts requirement with a confirmed quote")
    docs = db.query(FirmDocument).filter_by(firm_id=firm.id).all()
    contracts = doc_facts.contracts_of(firm, docs)[:40]
    try:
        with usage_ref(f"tender:{t.id}"):
            found = doc_facts.similar_contracts(criterion.model_dump(), contracts, gateway)
    except BudgetExceeded as e:
        raise HTTPException(402, str(e))
    except Exception:
        raise HTTPException(502, "Could not compare the contracts with the AI provider; try again")
    return {"contracts": found, "required": criterion.count}
