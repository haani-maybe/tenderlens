from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class CriterionType(str, Enum):
    min_turnover = "min_turnover"
    min_experience_years = "min_experience_years"
    similar_contracts = "similar_contracts"
    epads_registration = "epads_registration"
    atl_status = "atl_status"
    other = "other"


class Criterion(BaseModel):
    type: CriterionType
    text: str
    quote: str
    page: int
    amount_pkr: int | None = None  # min_turnover; similar_contracts: min value each
    years: int | None = None  # min_turnover: look-back years; min_experience_years: required years
    count: int | None = None  # similar_contracts: number required
    verified: bool = True  # quote found on the cited page


class CitedItem(BaseModel):
    text: str
    quote: str
    page: int
    verified: bool = True


class TenderExtraction(BaseModel):
    title: str = ""
    procuring_agency: str = ""
    procurement_method: str = ""
    bid_security_amount_pkr: int | None = None
    bid_security_forms: list[str] = Field(default_factory=list)
    closing_date: date | None = None
    pre_bid_meeting_date: date | None = None
    required_documents: list[CitedItem] = Field(default_factory=list)
    criteria: list[Criterion] = Field(default_factory=list)


class FirmIn(BaseModel):
    name: str
    sectors: list[str] = []
    ntn: str = ""
    epads_registered: bool = False
    atl_active: bool = False
    years_experience: int = 0
    turnover: dict[str, int] = {}
    past_contracts: list[dict] = []


class IngestIn(BaseModel):
    source: str = "ppra"
    source_id: str = Field(min_length=3, max_length=100)
    pdf_url: str
    detail_url: str = ""
    title: str = ""
    agency: str = ""
    category: str = ""
    sector: str = ""
    closing: str = ""
