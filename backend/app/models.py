from datetime import date, datetime

from sqlalchemy import JSON, ForeignKey, UniqueConstraint, Boolean, Date, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .vector_type import Embedding


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Firm(Base):
    __tablename__ = "firms"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Null for firms made by the eval tooling; those are unreachable through the API.
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    sectors: Mapped[list] = mapped_column(JSON, default=list)
    ntn: Mapped[str] = mapped_column(String(50), default="")
    epads_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    atl_active: Mapped[bool] = mapped_column(Boolean, default=False)
    years_experience: Mapped[int] = mapped_column(Integer, default=0)
    staff_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # {"2023": 60000000, ...} in PKR
    turnover: Mapped[dict] = mapped_column(JSON, default=dict)
    # [{"title": str, "value_pkr": int, "year": int, "sector": str}]
    past_contracts: Mapped[list] = mapped_column(JSON, default=list)
    embedding: Mapped[list | None] = mapped_column(Embedding, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)  # which model made `embedding`


class FirmDocument(Base):
    """A certificate, statement or other file a firm keeps on record (see services/documents.py). Private to the firm's
    owner and never sent to a model."""
    __tablename__ = "firm_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(30))  # a key of documents.DOC_TYPES
    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(300))  # as uploaded, used only for downloading
    path: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(50))
    size: Mapped[int] = mapped_column(Integer)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # entered by the user; null = does not expire
    # Figures read from the file when the owner asks (see services/doc_facts.py); used only once the owner confirms them.
    facts: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ChecklistTick(Base):
    """A checklist item a firm has marked as prepared. Items are identified by a hash of their text."""
    __tablename__ = "checklist_ticks"
    __table_args__ = (UniqueConstraint("firm_id", "tender_id", "item_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id"))
    item_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Tender(Base):
    __tablename__ = "tenders"
    __table_args__ = (UniqueConstraint("source", "source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(300))
    pdf_path: Mapped[str] = mapped_column(String(500))
    pages: Mapped[list] = mapped_column(JSON, default=list)  # page texts, index 0 = page 1
    extraction: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    # Null = public PPRA tender; set = a PDF a user uploaded, visible only to them.
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    agency: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    sector: Mapped[str] = mapped_column(String(100), default="")
    closing_text: Mapped[str] = mapped_column(String(100), default="")
    embedding: Mapped[list | None] = mapped_column(Embedding, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)  # which model made `embedding`
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class TenderChunk(Base):
    """Cached embedding of one text chunk of a tender (chunks come from retrieval.chunk_pages, in order)."""
    __tablename__ = "tender_chunks"
    __table_args__ = (UniqueConstraint("tender_id", "idx"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list] = mapped_column(Embedding)
    embedding_model: Mapped[str] = mapped_column(String(100))


class TenderWatch(Base):
    """A tender a user is tracking; they are emailed as its closing date approaches (see services/reminders.py)."""
    __tablename__ = "tender_watches"
    __table_args__ = (UniqueConstraint("user_id", "tender_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    sent_days: Mapped[list] = mapped_column(JSON, default=list)  # reminder thresholds already emailed, e.g. [7, 3]
    sent_pre_bid: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # same, for the pre-bid meeting


class LLMCall(Base):
    """One paid model call (see app/ai/usage.py). Prompts and outputs are never stored here."""
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(30))  # extract | qa | relevance | embed | document | similar
    ref: Mapped[str] = mapped_column(String(60), default="")  # what it was for, e.g. "tender:26"
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)  # estimate; null when the price is unknown
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(String(200), default="")
