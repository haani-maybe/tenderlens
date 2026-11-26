"""Deadlines and reminders. Dates are computed in code, never by the LLM: the closing date comes from PPRA's own
listing (which moves when a deadline is extended), otherwise from the extraction of the document."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import Tender, TenderWatch, User

REMIND_DAYS = (7, 3, 1)  # days before closing at which a tracked tender triggers an email
PKT = timezone(timedelta(hours=5))
_FORMATS = ("%b %d, %Y %I:%M %p", "%b %d, %Y", "%B %d, %Y %I:%M %p", "%B %d, %Y")


def today_pkt() -> date:
    return datetime.now(PKT).date()


def parse_closing_text(text: str | None) -> date | None:
    """PPRA's listing format, e.g. "Dec 22, 2026 11:00 AM"."""
    for fmt in _FORMATS:
        try:
            return datetime.strptime((text or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def closing_date_of(t: Tender) -> date | None:
    listed = parse_closing_text(t.closing_text)
    if listed:
        return listed
    try:
        return date.fromisoformat(str((t.extraction or {}).get("closing_date"))[:10])
    except ValueError:
        return None


def days_left(t: Tender, today: date | None = None) -> int | None:
    cd = closing_date_of(t)
    return (cd - (today or today_pkt())).days if cd else None


def is_closed(t: Tender, today: date | None = None) -> bool:
    """True only when a closing date is known and has passed; an unknown date counts as open."""
    dl = days_left(t, today)
    return dl is not None and dl < 0


def update_closing(db: Session, t: Tender, text: str) -> bool:
    """Take a newer closing text from the listing. Returns True if the closing date moved, in which case reminders
    already sent for the old date are forgotten so they go out again for the new one. Unreadable text is ignored."""
    if not parse_closing_text(text) or text == t.closing_text:
        return False
    before = closing_date_of(t)
    t.closing_text = text
    moved = closing_date_of(t) != before
    if moved:
        for w in db.query(TenderWatch).filter_by(tender_id=t.id):
            w.sent_days = []
    db.commit()
    return moved


def thresholds_to_send(dl: int, sent: list) -> list[int]:
    """Reminder thresholds that apply now and were not sent yet (a late-added tender may skip earlier ones)."""
    if dl < 0:
        return []
    return [d for d in REMIND_DAYS if dl <= d and d not in sent]


def due_reminders(db: Session, today: date | None = None, base_url: str = "") -> list[dict]:
    today = today or today_pkt()
    out = []
    rows = db.query(TenderWatch, Tender, User).join(Tender, TenderWatch.tender_id == Tender.id) \
        .join(User, TenderWatch.user_id == User.id).all()
    for w, t, u in rows:
        dl = days_left(t, today)
        if dl is None or not thresholds_to_send(dl, w.sent_days or []):
            continue
        title = t.title or t.filename
        when = "today" if dl == 0 else "tomorrow" if dl == 1 else f"in {dl} days"
        cd = closing_date_of(t)
        out.append({
            "watch_id": w.id, "to": u.email, "days_left": dl,
            "subject": f"TenderLens: {title[:80]} closes {when}",
            "body": f"The tender you are tracking closes {when} ({cd.isoformat()}):\n\n{title}\n"
                    f"{t.agency or ''}\n{t.source_url or ''}\n\nTenderLens is decision support only. "
                    f"You submit bids yourself on EPADS.",
        })
    return out


def mark_sent(db: Session, watch_id: int, dl: int) -> bool:
    w = db.get(TenderWatch, watch_id)
    if not w:
        return False
    w.sent_days = sorted({*(w.sent_days or []), *[d for d in REMIND_DAYS if d >= dl]}, reverse=True)
    db.commit()
    return True
