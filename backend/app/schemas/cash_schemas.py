from typing import Optional
import datetime as dt
from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, Field

class DailyCashCounterBase(BaseModel):
    date: date
    notes: Optional[str] = Field(None, max_length=500)

class DailyCashCounterOpen(DailyCashCounterBase):
    # Optional: left out, the server opens its own business day.
    date: Optional[dt.date] = None
    # v0.2 Patch - Denomination counting replaces single balance input
    opening_500s: int = Field(..., ge=0)
    opening_200s: int = Field(..., ge=0)
    opening_100s: int = Field(..., ge=0)
    opening_50s: int = Field(..., ge=0)
    opening_20s: int = Field(..., ge=0)
    opening_10s: int = Field(..., ge=0)
    # Coins default to none, so a client from before coins still opens the day.
    opening_coin_20s: int = Field(0, ge=0)
    opening_coin_10s: int = Field(0, ge=0)
    opening_5s: int = Field(0, ge=0)
    opening_2s: int = Field(0, ge=0)
    opening_1s: int = Field(0, ge=0)

class DailyCashCounterClose(BaseModel):
    date: date
    # v0.2 Patch - Denomination counting replaces single balance input
    closing_500s: int = Field(..., ge=0)
    closing_200s: int = Field(..., ge=0)
    closing_100s: int = Field(..., ge=0)
    closing_50s: int = Field(..., ge=0)
    closing_20s: int = Field(..., ge=0)
    closing_10s: int = Field(..., ge=0)
    closing_coin_20s: int = Field(0, ge=0)
    closing_coin_10s: int = Field(0, ge=0)
    closing_5s: int = Field(0, ge=0)
    closing_2s: int = Field(0, ge=0)
    closing_1s: int = Field(0, ge=0)
    notes: Optional[str] = Field(None, max_length=500)

class DailyCashCounterVerify(BaseModel):
    owner_password: str = Field(..., max_length=72)


class DailyCashCounterReopen(BaseModel):
    owner_password: Optional[str] = Field(None, max_length=72)

class DailyCashCounter(DailyCashCounterBase):
    id: int
    opening_balance: Decimal
    closing_balance: Optional[Decimal] = None
    expected_closing: Optional[Decimal] = None
    variance: Optional[Decimal] = None
    opened_by: str
    closed_by: Optional[str] = None
    verified_by: Optional[str] = None
    opened_at: datetime
    closed_at: Optional[datetime] = None
    verified_at: Optional[datetime] = None
    is_verified: bool
    status: str # Computed property
    cash_payments_total: Optional[Decimal] = None # Computed for response

    # v0.2 Patch - Denomination counts
    opening_500s: int
    opening_200s: int
    opening_100s: int
    opening_50s: int
    opening_20s: int
    opening_10s: int
    opening_coin_20s: int = 0
    opening_coin_10s: int = 0
    opening_5s: int = 0
    opening_2s: int = 0
    opening_1s: int = 0
    closing_500s: Optional[int] = None
    closing_200s: Optional[int] = None
    closing_100s: Optional[int] = None
    closing_50s: Optional[int] = None
    closing_20s: Optional[int] = None
    closing_10s: Optional[int] = None
    closing_coin_20s: Optional[int] = None
    closing_coin_10s: Optional[int] = None
    closing_5s: Optional[int] = None
    closing_2s: Optional[int] = None
    closing_1s: Optional[int] = None

    class Config:
        from_attributes = True  # Pydantic v2 syntax (was orm_mode in v1)

class CashCounterSummary(BaseModel):
    total_variance: Decimal
    average_variance: Decimal
    unverified_count: int

class CashCounterHistory(BaseModel):
    counters: list[DailyCashCounter]
    total: int
    limit: int
    offset: int
    summary: CashCounterSummary
