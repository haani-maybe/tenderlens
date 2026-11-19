from datetime import datetime

from sqlalchemy import JSON, UniqueConstraint, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Firm(Base):
    __tablename__ = "firms"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    sectors: Mapped[list] = mapped_column(JSON, default=list)
    ntn: Mapped[str] = mapped_column(String(50), default="")
    epads_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    atl_active: Mapped[bool] = mapped_column(Boolean, default=False)
    years_experience: Mapped[int] = mapped_column(Integer, default=0)
    # {"2023": 60000000, ...} in PKR
    turnover: Mapped[dict] = mapped_column(JSON, default=dict)
    # [{"title": str, "value_pkr": int, "year": int, "sector": str}]
    past_contracts: Mapped[list] = mapped_column(JSON, default=list)
    embedding: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)


class Tender(Base):
    __tablename__ = "tenders"
    __table_args__ = (UniqueConstraint("source", "source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(300))
    pdf_path: Mapped[str] = mapped_column(String(500))
    pages: Mapped[list] = mapped_column(JSON, default=list)  # page texts, index 0 = page 1
    extraction: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    agency: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    sector: Mapped[str] = mapped_column(String(100), default="")
    closing_text: Mapped[str] = mapped_column(String(100), default="")
    embedding: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
