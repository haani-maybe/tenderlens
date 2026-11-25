"""Screen-first extraction: reading a tender with the LLM costs money, so ingested tenders are only extracted
when a real user's firm looks relevant to them (or when someone opens one). See settings.extract_on_ingest."""
from sqlalchemy.orm import Session

from ..ai.gateway import AIGateway
from ..config import settings
from ..models import Firm, Tender
from .extraction import extract_tender
from .relevance import score_tender


def extract_now(db: Session, tender: Tender, gateway: AIGateway) -> None:
    """Run extraction and store the result; a failure is recorded, not raised."""
    try:
        tender.extraction = extract_tender(tender.pages, gateway).model_dump(mode="json")
        tender.status = "extracted"
    except Exception:
        tender.extraction = None
        tender.status = "extraction_failed"  # shown as "read manually" in the UI
    db.commit()


def wants_extraction_on_ingest(db: Session, tender: Tender) -> bool:
    mode = settings.extract_on_ingest
    if mode == "all":
        return True
    if mode != "relevant":
        return False
    # Only firms that belong to a real user count (the synthetic eval firms have no owner).
    for firm in db.query(Firm).filter(Firm.owner_id.isnot(None)):
        if score_tender(tender, firm)["level"] == "relevant":
            return True
    return False


def ensure_extracted(db: Session, tender: Tender, gateway: AIGateway) -> None:
    """Called when someone opens a tender that was ingested but not yet read."""
    if tender.status == "ingested":
        extract_now(db, tender, gateway)
