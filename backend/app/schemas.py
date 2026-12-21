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
    scoring: bool = False  # only earns marks; missing it does not reject a bid
    general_experience: bool = False  # min_experience_years: any business counts, not a particular kind of work
    turnover_basis: str = "each_year"  # min_turnover over `years`: each_year | average | total | any_year
    specific_income: bool = False  # min_turnover: only income from a particular kind of work counts


class CitedItem(BaseModel):
    text: str
    quote: str
    page: int
    verified: bool = True


class Citation(BaseModel):
    quote: str
    page: int
    verified: bool = True


# Single-value fields that carry their own citation in TenderExtraction.citations.
BID_SECURITY_FIELDS = ("bid_security_amount_pkr", "bid_security_percent", "bid_security_forms")
CITED_FIELDS = ("procurement_method", *BID_SECURITY_FIELDS, "closing_date", "pre_bid_meeting_date")


class TenderExtraction(BaseModel):
    title: str = ""
    procuring_agency: str = ""
    procurement_method: str = ""
    bid_security_amount_pkr: int | None = None
    bid_security_percent: float | None = None  # when stated as a share of the price instead
    bid_security_forms: list[str] = Field(default_factory=list)
    closing_date: date | None = None
    pre_bid_meeting_date: date | None = None
    required_documents: list[CitedItem] = Field(default_factory=list)
    criteria: list[Criterion] = Field(default_factory=list)
    evaluation_criteria: list[CitedItem] = Field(default_factory=list)  # how bids are scored and the winner chosen
    citations: dict[str, Citation] = Field(default_factory=dict)  # field name (see CITED_FIELDS) -> where it is stated


class FirmIn(BaseModel):
    name: str
    sectors: list[str] = []
    ntn: str = ""
    epads_registered: bool = False
    atl_active: bool = False
    years_experience: int = 0
    staff_count: int = Field(0, ge=0, le=1_000_000)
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
