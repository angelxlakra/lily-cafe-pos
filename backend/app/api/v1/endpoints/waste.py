"""Waste log: admin and owner add and read. No edit or delete; a correction is a new row."""

from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, aliased

from app.api.deps import get_current_user, get_db
from app.core.business_day import business_today
from app.models.waste_models import WasteEntry
from app.schemas import TokenData

router = APIRouter()


class WasteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    day: Optional[date] = None  # the business day when left out
    item: str = Field(..., min_length=1, max_length=200)
    quantity: str = Field(..., min_length=1, max_length=100)
    consumed_by: Optional[str] = Field(None, max_length=100)
    made_by: Optional[str] = Field(None, max_length=100)
    corrects_id: Optional[int] = None


class WasteOut(BaseModel):
    id: int
    day: date
    item: str
    quantity: str
    consumed_by: Optional[str]
    made_by: Optional[str]
    recorded_by: str
    created_at: datetime
    corrects_id: Optional[int]
    corrected_by_id: Optional[int]


def _out(entry: WasteEntry, corrected_by_id: Optional[int]) -> WasteOut:
    return WasteOut(
        **{c: getattr(entry, c) for c in WasteOut.model_fields if c != "corrected_by_id"},
        corrected_by_id=corrected_by_id,
    )


@router.get("", response_model=list[WasteOut])
def list_waste(
    start: Optional[date] = None,
    end: Optional[date] = None,
    db: Session = Depends(get_db),
    _: TokenData = Depends(get_current_user),
):
    """The log newest first, optionally limited to days from `start` to `end` (both included)."""
    fix = aliased(WasteEntry)
    q = db.query(WasteEntry, fix.id).outerjoin(fix, fix.corrects_id == WasteEntry.id)
    if start:
        q = q.filter(WasteEntry.day >= start)
    if end:
        q = q.filter(WasteEntry.day <= end)
    rows = q.order_by(WasteEntry.day.desc(), WasteEntry.id.desc()).all()
    return [_out(e, fix_id) for e, fix_id in rows]


@router.post("", response_model=WasteOut, status_code=201)
def add_waste(body: WasteIn, db: Session = Depends(get_db), user: TokenData = Depends(get_current_user)):
    if body.corrects_id is not None:
        if not db.get(WasteEntry, body.corrects_id):
            raise HTTPException(404, f"No waste entry #{body.corrects_id}")
        done = db.query(WasteEntry.id).filter(WasteEntry.corrects_id == body.corrects_id).scalar()
        if done:
            raise HTTPException(409, f"#{body.corrects_id} is already corrected by #{done}; correct that one instead")
    entry = WasteEntry(
        **body.model_dump(exclude={"day"}),
        day=body.day or business_today(),
        recorded_by=user.username or (user.role.value if user.role else "unknown"),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _out(entry, None)
