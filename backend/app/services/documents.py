"""Firm document vault: what a firm has on file, and how that bears on a tender.

Everything here is code, with no model calls: the person says what each document is and when it expires, and documents are
matched to tender requirements by type. The contents are never read, so a match means "you have a document of this kind",
not "this document satisfies the clause"."""
import os
import re
import uuid
from datetime import date

from sqlalchemy.orm import Session

from ..config import settings
from ..models import FirmDocument
from .doc_facts import READABLE

DOC_TYPES = {
    "atl": "Active Taxpayer (ATL) proof",
    "epads": "EPADS registration",
    "ntn": "NTN certificate",
    "gst": "Sales tax (GST) registration",
    "registration": "Company or firm registration",
    "pec": "PEC licence",
    "financial": "Financial statement, audit report or tax return",
    "experience": "Experience or completion certificate",
    "authorization": "Manufacturer or dealer authorisation",
    "non_blacklisting": "Non-blacklisting affidavit",
    "quality": "ISO or quality certificate",
    "other": "Other",
}
MAX_BYTES = 10 * 1024 * 1024
MAX_PER_FIRM = 50
# Accepted files, recognised by their first bytes (the name and the browser's content type are not trusted).
_SIGNATURES = ((b"%PDF", "pdf", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
               (b"\xff\xd8\xff", "jpg", "image/jpeg"))

# Wording in a tender's required-document entry -> document type. Deliberately narrow: an unmatched entry is left for the
# person to read, while a wrong match would tell them something is missing (or on file) when it is not.
_PATTERNS = {
    "atl": r"active\s+tax\s*payer|\bATL\b",
    "epads": r"\be-?pads\b.{0,40}regist|regist\w*.{0,40}\be-?pads\b",
    "ntn": r"\bNTN\b|national\s+tax\s+number",
    "gst": r"\b(GSTN|STRN)\b|(sales\s+tax|\bGST\b).{0,30}(regist|certificate|number)|regist\w*.{0,30}(sales\s+tax|\bGST\b)",
    "registration": r"regist(rar|ration)\s+of\s+firms|certificate\s+of\s+(incorporation|registration)|\bSECP\b"
                    r"|incorporation\s+certificate|(firm|company)('s|’s)?\s+registration|legal(ly)?\s+regist",
    "pec": r"(?-i:\bPEC\b)|pakistan\s+engineering\s+council",
    "financial": r"\baudit(ed)?\s+(report|accounts|financial|profit)|financial\s+(statement|soundness)|balance\s+sheet"
                 r"|bank\s+statement|tax\s+(returns?|fil+ing)",
    "experience": r"completion\s+certificate|experience\s+certificate|(past|relevant|similar)\s+experience"
                  r"|completed\s+(contracts|assignments|projects)|proof\s+of.{0,60}\bexperience",
    "authorization": r"(manufacturer|principal|\bOEM\b).{0,40}(authori[sz]|dealership)|authori[sz]\w*.{0,40}"
                     r"(manufacturer|principal|\bOEM\b|dealer)",
    # A statement that the firm is clean, not any mention of blacklisting (tenders also describe the procedure).
    "non_blacklisting": r"\b(non|no|not|never)\b[\s\-]*(\w+\s+){0,2}(black\s*-?\s*list|debar)"
                        r"|(affidavit|declaration|undertaking).{0,120}(black\s*-?\s*list|debar)",
    "quality": r"\bISO[\s\-]?\d{4,5}|quality\s+certifi",
}
_COMPILED = {k: re.compile(v, re.I) for k, v in _PATTERNS.items()}
# Standard-form wording that names a document without asking this bidder for it.
_FOREIGN_BIDDER = re.compile(r"not\s+doing\s+business\s+within\s+Pakistan", re.I)
_OPTIONAL_NOTE = re.compile(r"[^.;()]*\bmay\s+be\s+added\b[^.;()]*", re.I)

# Criteria that a document of one type can settle (it either is or is not current)...
_DECIDING = {"atl_status": "atl", "epads_registration": "epads"}
# ...and criteria where documents are only shown as support, because their contents decide and are not read.
_SUPPORTING = {"min_turnover": "financial", "min_experience_years": "experience", "similar_contracts": "experience"}

_RANK = {"valid": 0, "expires_before_closing": 1, "expired": 2}


def match_types(text: str) -> list[str]:
    text = text or ""
    if _FOREIGN_BIDDER.search(text):
        return []
    text = _OPTIONAL_NOTE.sub("", text)
    return [k for k, pattern in _COMPILED.items() if pattern.search(text)]


def state_of(expires_on: date | None, today: date, closing: date | None = None) -> str:
    """A document is good through its expiry date. No expiry date means it does not expire."""
    if expires_on is None:
        return "valid"
    if expires_on < today:
        return "expired"
    if closing and expires_on < closing:
        return "expires_before_closing"
    return "valid"


def public(doc: FirmDocument, today: date, closing: date | None = None) -> dict:
    return {"readable": doc.doc_type in READABLE and doc.content_type == "application/pdf", "facts": doc.facts,
            "id": doc.id, "type": doc.doc_type, "type_label": DOC_TYPES.get(doc.doc_type, doc.doc_type),
            "title": doc.title, "filename": doc.filename, "size": doc.size, "expires_on": doc.expires_on,
            "state": state_of(doc.expires_on, today, closing)}


def _ranked(docs: list[FirmDocument], doc_type: str, today: date, closing: date | None) -> list[dict]:
    """Documents of one type, most useful first: valid before expiring before expired, then the latest expiry."""
    found = [public(d, today, closing) for d in docs if d.doc_type == doc_type]
    return sorted(found, key=lambda d: (_RANK[d["state"]], -(d["expires_on"] or date.max).toordinal()))


def _judge(verdict: dict, doc: dict, closing: date | None) -> None:
    """Revise a profile-based yes/no verdict in the light of the best document on file."""
    name, until = doc["title"], doc["expires_on"]
    if doc["state"] == "expired":
        verdict.update(verdict="not_met", reason=f"\"{name}\" expired on {until}.")
    elif doc["state"] == "expires_before_closing":
        verdict.update(verdict="needs_review",
                       reason=f"\"{name}\" expires on {until}, before the tender closes on {closing}. Renew it.")
    elif verdict["verdict"] == "met":
        valid = f"valid until {until}" if until else "no expiry date entered"
        verdict["reason"] += f" Supported by \"{name}\" ({valid})."
    else:
        verdict.update(verdict="needs_review", reason=f"Your profile says no, but \"{name}\" is on file. Check which is right.")


def attach_to_verdicts(verdicts: list[dict], docs: list[FirmDocument], today: date, closing: date | None) -> None:
    for v in verdicts:
        v["evidence"] = []
        c = v["criterion"]
        if not c.get("verified", True):
            continue  # the requirement itself is unconfirmed; a document cannot settle it
        kind = _DECIDING.get(c["type"])
        if kind:
            found = _ranked(docs, kind, today, closing)
            if found:
                v["evidence"] = found[:1]
                if v["verdict"] != "needs_review":  # marks only, or not this registration: a document cannot settle it
                    _judge(v, found[0], closing)
            else:
                v["reason"] += " No supporting document on file."
        elif c["type"] in _SUPPORTING:
            v["evidence"] = _ranked(docs, _SUPPORTING[c["type"]], today, closing)[:5]


def attach_to_checklist(items: list[dict], docs: list[FirmDocument], today: date, closing: date | None) -> None:
    """Each item gets `matches` (one per document type it mentions) and a `status`: the worst of them, or None when the
    wording matches no type."""
    worst = ("missing", "expired", "expires_before_closing", "valid")
    for item in items:
        matches = []
        for kind in match_types(item["text"]):
            found = _ranked(docs, kind, today, closing)
            matches.append({"type": kind, "type_label": DOC_TYPES[kind],
                            "status": found[0]["state"] if found else "missing",
                            "document": found[0] if found else None})
        item["matches"] = matches
        item["status"] = next((s for s in worst if any(m["status"] == s for m in matches)), None)


# ---- storage ----
def sniff(content: bytes) -> tuple[str, str] | None:
    """(extension, content type) for an accepted file, else None."""
    return next(((ext, mime) for magic, ext, mime in _SIGNATURES if content.startswith(magic)), None)


def store(db: Session, firm_id: int, content: bytes, filename: str, doc_type: str, title: str,
          expires_on: date | None) -> FirmDocument:
    """Validate and save one document. Raises ValueError with a message for the user."""
    if doc_type not in DOC_TYPES:
        raise ValueError("Unknown document type")
    if len(content) > MAX_BYTES:
        raise ValueError(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB")
    kind = sniff(content)
    if not kind:
        raise ValueError("Only PDF, PNG and JPEG files are accepted")
    if db.query(FirmDocument).filter_by(firm_id=firm_id).count() >= MAX_PER_FIRM:
        raise ValueError(f"A firm can hold at most {MAX_PER_FIRM} documents; delete one first")
    folder = os.path.join(settings.upload_dir, "firm_docs")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}.{kind[0]}")  # never the user's file name
    with open(path, "wb") as f:
        f.write(content)
    name = os.path.basename((filename or "").replace("\\", "/"))[:300] or f"document.{kind[0]}"
    doc = FirmDocument(firm_id=firm_id, doc_type=doc_type, title=(title.strip() or DOC_TYPES[doc_type])[:200],
                       filename=name, path=path, content_type=kind[1], size=len(content), expires_on=expires_on)
    try:
        db.add(doc)
        db.commit()
    except Exception:
        os.remove(path)
        raise
    return doc


def remove_files(paths: list[str]) -> None:
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
