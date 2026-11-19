import hmac
import os
import uuid

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .ai.gateway import AIGateway, get_gateway
from .config import settings
from .db import get_db
from .migrate import run_migrations
from .models import Firm, Tender
from .schemas import FirmIn, IngestIn, TenderExtraction
from .services.eligibility import build_checklist, check_tender
from .services.extraction import extract_tender
from .services.ingest import fetch_pdf
from .services.parsing import parse_pdf
from .services.embeddings import cosine, firm_text, tender_text
from .services.relevance import score_tender, with_similarity
from .services.qa import ask

run_migrations()
app = FastAPI(title="TenderLens")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"ok": True}


# ---- firms ----
@app.post("/firms")
def create_firm(body: FirmIn, db: Session = Depends(get_db)):
    firm = Firm(**body.model_dump())
    db.add(firm)
    db.commit()
    return {"id": firm.id}


@app.get("/firms")
def list_firms(db: Session = Depends(get_db)):
    return [{"id": f.id, "name": f.name, "sectors": f.sectors} for f in db.query(Firm).order_by(Firm.id).all()]


@app.get("/firms/{firm_id}")
def get_firm(firm_id: int, db: Session = Depends(get_db)):
    firm = db.get(Firm, firm_id)
    if not firm:
        raise HTTPException(404, "Firm not found")
    return {c.name: getattr(firm, c.name) for c in Firm.__table__.columns}


# ---- tenders ----
def store_tender(db: Session, gateway: AIGateway, content: bytes, filename: str, **meta) -> Tender:
    """Save PDF bytes, parse pages and extract requirements. Raises ValueError if unreadable."""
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
    try:
        tender.extraction = extract_tender(pages, gateway).model_dump(mode="json")
        tender.status = "extracted"
    except Exception:
        tender.status = "extraction_failed"  # shown as "read manually" in the UI
    try:
        tender.embedding = gateway.embed([tender_text(tender)], "document")[0]
    except Exception:
        tender.embedding = None  # rules-only until embedded by /admin/embed-missing
    db.add(tender)
    db.commit()
    return tender


@app.post("/tenders")
def upload_tender(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    gateway: AIGateway = Depends(get_gateway),
):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")
    try:
        tender = store_tender(db, gateway, file.file.read(), file.filename)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": tender.id, "status": tender.status}


@app.get("/tenders")
def list_tenders(db: Session = Depends(get_db)):
    rows = db.query(Tender).order_by(Tender.id.desc()).limit(100).all()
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
    for t in db.query(Tender).filter(Tender.embedding.is_(None)).all():
        try:
            t.embedding = gateway.embed([tender_text(t)], "document")[0]
            done += 1
        except Exception:
            failed += 1
    db.commit()
    return {"embedded": done, "failed": failed}


@app.post("/ingest/tenders")
def ingest_tender(
    body: IngestIn,
    x_ingest_token: str = Header(default=""),
    db: Session = Depends(get_db),
    gateway: AIGateway = Depends(get_gateway),
):
    require_token(x_ingest_token)
    existing = db.query(Tender).filter_by(source=body.source, source_id=body.source_id).first()
    if existing:
        return {"id": existing.id, "status": existing.status, "duplicate": True}
    try:
        content = fetch_pdf(body.pdf_url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(502, "Could not download the tender document")  # n8n alerts; next run retries
    try:
        tender = store_tender(db, gateway, content, f"{body.source_id}.pdf", source=body.source,
                              source_id=body.source_id, source_url=body.detail_url, title=body.title,
                              agency=body.agency, category=body.category, sector=body.sector,
                              closing_text=body.closing)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"id": tender.id, "status": tender.status, "duplicate": False}


def _tender(db: Session, tender_id: int) -> Tender:
    tender = db.get(Tender, tender_id)
    if not tender:
        raise HTTPException(404, "Tender not found")
    return tender


@app.get("/tenders/{tender_id}")
def get_tender(tender_id: int, db: Session = Depends(get_db)):
    t = _tender(db, tender_id)
    return {"id": t.id, "filename": t.filename, "status": t.status, "page_count": len(t.pages),
            "extraction": t.extraction}


@app.get("/tenders/{tender_id}/pages/{page}")
def get_page(tender_id: int, page: int, db: Session = Depends(get_db)):
    t = _tender(db, tender_id)
    if not 1 <= page <= len(t.pages):
        raise HTTPException(404, "Page not found")
    return {"page": page, "text": t.pages[page - 1]}


@app.get("/firms/{firm_id}/shortlist")
def shortlist(firm_id: int, include_borderline: bool = True, db: Session = Depends(get_db),
              gateway: AIGateway = Depends(get_gateway)):
    firm = db.get(Firm, firm_id)
    if not firm:
        raise HTTPException(404, "Firm not found")
    if firm.embedding is None and firm.sectors:
        try:
            firm.embedding = gateway.embed([firm_text(firm)], "query")[0]
            db.commit()
        except Exception:
            pass  # rules-only
    out = []
    for t in db.query(Tender).order_by(Tender.id.desc()).limit(500).all():
        sim = cosine(firm.embedding, t.embedding) if firm.embedding and t.embedding else None
        r = with_similarity(score_tender(t, firm), sim)
        if r["level"] == "relevant" or (include_borderline and r["level"] == "borderline"):
            out.append({"id": t.id, "title": t.title or t.filename, "agency": t.agency, "closing": t.closing_text,
                        "source_id": t.source_id, "url": t.source_url, "status": t.status, **r})
    return sorted(out, key=lambda x: -x["score"])


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/tenders/{tender_id}/ask")
def ask_tender(tender_id: int, body: Question, db: Session = Depends(get_db),
               gateway: AIGateway = Depends(get_gateway)):
    return ask(body.question, _tender(db, tender_id).pages, gateway)


@app.get("/tenders/{tender_id}/eligibility/{firm_id}")
def eligibility(tender_id: int, firm_id: int, db: Session = Depends(get_db)):
    t = _tender(db, tender_id)
    firm = db.get(Firm, firm_id)
    if not firm:
        raise HTTPException(404, "Firm not found")
    if not t.extraction:
        raise HTTPException(409, "Tender has no extracted requirements")
    ext = TenderExtraction.model_validate(t.extraction)
    return {"verdicts": check_tender(ext, firm), "checklist": build_checklist(ext)}
