"""Deadlines and reminders. Dates are computed in code, never by the LLM: the closing date comes from PPRA's own
listing (which moves when a deadline is extended), otherwise from the extraction of the document."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import Tender, TenderWatch, User

REMIND_DAYS = (7, 3, 1)  # days before closing at which a tracked tender triggers an email
PRE_BID_DAYS = (3, 1)  # the same for its pre-bid meeting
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


def pre_bid_date_of(t: Tender) -> date | None:
    """Only the document states a pre-bid meeting; PPRA's listing has no such field."""
    try:
        return date.fromisoformat(str((t.extraction or {}).get("pre_bid_meeting_date"))[:10])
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


def thresholds_to_send(dl: int, sent: list, days: tuple = REMIND_DAYS) -> list[int]:
    """Reminder thresholds that apply now and were not sent yet (a late-added tender may skip earlier ones)."""
    if dl < 0:
        return []
    return [d for d in days if dl <= d and d not in sent]


def due_reminders(db: Session, today: date | None = None, base_url: str = "") -> list[dict]:
    today = today or today_pkt()
    out = []
    rows = db.query(TenderWatch, Tender, User).join(Tender, TenderWatch.tender_id == Tender.id) \
        .join(User, TenderWatch.user_id == User.id).all()
    for w, t, u in rows:
        dl = days_left(t, today)
        if dl is not None and thresholds_to_send(dl, w.sent_days or []):
            out.append(_email(w, t, u, "closing", dl, closing_date_of(t)))
        meeting = pre_bid_date_of(t)
        if meeting and not (dl is not None and dl < 0):
            until = (meeting - today).days
            if until >= 0 and thresholds_to_send(until, w.sent_pre_bid or [], PRE_BID_DAYS):
                out.append(_email(w, t, u, "pre_bid", until, meeting))
    return out


def _email(w: TenderWatch, t: Tender, u: User, kind: str, dl: int, on: date) -> dict:
    title = t.title or t.filename
    when = "today" if dl == 0 else "tomorrow" if dl == 1 else f"in {dl} days"
    if kind == "closing":
        subject, lead, note = f"closes {when}", f"The tender you are tracking closes {when}", ""
    else:
        subject, lead = f"pre-bid meeting {when}", f"The pre-bid meeting of a tender you are tracking is {when}"
        note = "The date was read from the tender document; confirm the time and venue there.\n"
    return {
        "watch_id": w.id, "kind": kind, "to": u.email, "days_left": dl,
        "subject": f"TenderLens: {title[:80]} {subject}",
        "body": f"{lead} ({on.isoformat()}):\n\n{title}\n{t.agency or ''}\n{t.source_url or ''}\n\n{note}"
                f"TenderLens is decision support only. You submit bids yourself on EPADS.",
    }


def mark_sent(db: Session, watch_id: int, dl: int, kind: str = "closing") -> bool:
    w = db.get(TenderWatch, watch_id)
    if not w:
        return False
    field, days = ("sent_pre_bid", PRE_BID_DAYS) if kind == "pre_bid" else ("sent_days", REMIND_DAYS)
    setattr(w, field, sorted({*(getattr(w, field) or []), *[d for d in days if d >= dl]}, reverse=True))
    db.commit()
    return True
