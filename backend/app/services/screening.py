"""Screen-first extraction: reading a tender with the LLM costs money, so ingested tenders are only extracted
when a real user's firm looks relevant to them (or when someone opens one). See settings.extract_on_ingest."""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..ai.gateway import AIGateway
from ..ai.usage import BudgetExceeded, usage_ref
from ..config import settings
from ..models import Firm, Tender
from .extraction import extract_tender
from .relevance import score_tender


def extract_now(db: Session, tender: Tender, gateway: AIGateway) -> None:
    """Run extraction and store the result; a failure is recorded, not raised.
    BudgetExceeded is the exception: the spend cap says "not now", so the tender stays as it was and can be read later."""
    try:
        with usage_ref(f"tender:{tender.id}"):
            tender.extraction = extract_tender(tender.pages, gateway).model_dump(mode="json")
        tender.status = "extracted"
    except BudgetExceeded:
        raise
    except Exception:
        tender.extraction = None
        tender.status = "extraction_failed"  # shown as "read manually" in the UI
    db.commit()


def _over_daily_cap(db: Session) -> bool:
    cap = settings.max_eager_extractions_per_day
    if cap <= 0:
        return False
    since = datetime.utcnow() - timedelta(hours=24)
    done = (db.query(Tender).filter(Tender.uploaded_by.is_(None), Tender.created_at >= since,
                                    Tender.status.in_(["extracted", "extraction_failed"])).count())
    return done >= cap


def wants_extraction_on_ingest(db: Session, tender: Tender) -> bool:
    mode = settings.extract_on_ingest
    if mode not in ("all", "relevant") or _over_daily_cap(db):
        return False
    if mode == "all":
        return True
    # Only firms that belong to a real user count (the synthetic eval firms have no owner).
    for firm in db.query(Firm).filter(Firm.owner_id.isnot(None)):
        if score_tender(tender, firm)["level"] == "relevant":
            return True
    return False


def ensure_extracted(db: Session, tender: Tender, gateway: AIGateway) -> None:
    """Called when someone opens a tender that was ingested but not yet read."""
    if tender.status == "ingested":
        extract_now(db, tender, gateway)
