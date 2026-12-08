"""Mary's Kitchen: daily sales (orders, cash, UPI, card) and stock transfers from Lily.

Mounted with `current_branch`, so every query on a branched table is already
limited to the request's branch (see app.db.session).
"""

import json
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import current_branch, get_current_user, get_db
from app.core import access, business_day
from app.models.branch_models import DailySales, DailySalesEdit, StockTransfer
from app.models.inventory_models import InventoryItem, InventoryTransaction, TransactionType
from app.schemas import TokenData
from app.utils import price_history, pricing

router = APIRouter()

_CENT = Decimal("0.01")


def _require_branch(branch: str, wanted: str, action: str) -> None:
    if branch != wanted:
        where = "Mary's Kitchen" if wanted == "mk" else "Lily Cafe"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Only {where} can {action}.")


# ---------------------------------------------------------------------------
# Daily sales
# ---------------------------------------------------------------------------

class SalesIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    orders: int = Field(..., ge=0)
    cash: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    upi: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    card: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    # Needed to change a day already entered; kept in the day's history.
    reason: Optional[str] = Field(None, max_length=300)


_FIELDS = ("orders", "cash", "upi", "card")


def sales_maths(orders: int, cash, upi, card) -> dict:
    """Total and average per order, worked out; the average is None with no orders."""
    total = Decimal(cash) + Decimal(upi) + Decimal(card)
    average = (total / orders).quantize(_CENT) if orders else None
    return {"total": total.quantize(_CENT), "average": average}


def _snapshot(s: DailySales) -> dict:
    return {"orders": s.orders, "cash": str(s.cash), "upi": str(s.upi), "card": str(s.card)}


def _sales_out(s: DailySales, edits: list[DailySalesEdit]) -> dict:
    return {
        "day": s.day, **{k: getattr(s, k) for k in _FIELDS},
        **sales_maths(s.orders, s.cash, s.upi, s.card),
        "recorded_by": s.recorded_by,
        "edits": [
            {"old": json.loads(e.old), "new": json.loads(e.new), "reason": e.reason,
             "edited_by": e.edited_by, "created_at": e.created_at}
            for e in edits
        ],
    }


@router.get("/sales")
def list_sales(
    start: date,
    end: date,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """The branch's sales days from start to end (both included), newest first, with each day's edits."""
    if not access.is_owner(current_user) and (start, end) != (access.business_today(),) * 2:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Owner login required to see other days' sales.")
    rows = db.query(DailySales).filter(DailySales.day >= start, DailySales.day <= end).order_by(DailySales.day.desc()).all()
    edits: dict[int, list] = {}
    for e in db.query(DailySalesEdit).filter(DailySalesEdit.sales_id.in_([r.id for r in rows])).order_by(DailySalesEdit.id):
        edits.setdefault(e.sales_id, []).append(e)
    return [_sales_out(r, edits.get(r.id, [])) for r in rows]


@router.put("/sales/{day}")
def save_sales(
    day: date,
    body: SalesIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Enter a day's sales; changing a day already entered needs a reason and is kept in its history.

    Admin works on today only, the owner on any day (as the daily sheet).
    """
    _require_branch(branch, "mk", "enter daily sales")
    if day > access.business_today():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Date cannot be in the future.")
    if not access.is_owner(current_user) and day != access.business_today():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Owner login required to enter sales for another day.")

    values = body.model_dump(include=set(_FIELDS))
    sales = db.query(DailySales).filter(DailySales.day == day).first()
    if sales is None:
        sales = DailySales(day=day, recorded_by=current_user.username, **values)
        db.add(sales)
    else:
        reason = (body.reason or "").strip()
        if not reason:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Say why the day's sales are changing.")
        before = _snapshot(sales)
        for k, v in values.items():
            setattr(sales, k, v)
        db.add(DailySalesEdit(
            sales_id=sales.id, old=json.dumps(before), new=json.dumps(_snapshot(sales)),
            reason=reason, edited_by=current_user.username,
        ))
    db.commit()
    edits = db.query(DailySalesEdit).filter(DailySalesEdit.sales_id == sales.id).order_by(DailySalesEdit.id).all()
    return _sales_out(sales, edits)


def sales_cash(db: Session, day: date) -> Decimal:
    """Cash taken at the branch on `day`, from its daily sales record (0 if not entered)."""
    s = db.query(DailySales).filter(DailySales.day == day).first()
    return Decimal(s.cash) if s else Decimal(0)


# ---------------------------------------------------------------------------
# Transfers Lily -> Mary's
# ---------------------------------------------------------------------------

class TransferIn(BaseModel):
    item_id: int
    quantity: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=300)


class ReceiveIn(BaseModel):
    # Leave out to receive what was sent.
    quantity: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=300)


def _send_price(db: Session, item: InventoryItem) -> Optional[Decimal]:
    """Lily's price per unit now: a made item's costed rate, else the purchase or typed price."""
    if item.recipe is not None:
        from app.api.v1.endpoints.costing import _made_unit_price
        price, _ = _made_unit_price(item, None, {}, ())
    else:
        price = pricing.resolve_one(db, item).price
    return None if price is None else Decimal(price).quantize(Decimal("0.0001"))


def _move(db: Session, item: InventoryItem, change: Decimal, user: str, note: str, value=None) -> None:
    before = item.current_quantity
    item.current_quantity = before + change
    db.add(InventoryTransaction(
        item_id=item.id, transaction_type=TransactionType.TRANSFER, quantity=item.current_quantity - before,
        notes=note, recorded_by=user, previous_quantity=before, new_quantity=item.current_quantity,
        # On the sheet: `change` of 1 unit each at the sent rate, worth `value`.
        total_amount=value, pack_count=None if value is None else change,
    ))


def _transfer_out(t: StockTransfer) -> dict:
    return {c.name: getattr(t, c.name) for c in StockTransfer.__table__.columns}


@router.get("/transfers")
def list_transfers(
    limit: int = 200,
    db: Session = Depends(get_db),
    _: TokenData = Depends(get_current_user),
):
    """The transfer log, newest first: both branches see the same rows."""
    return [_transfer_out(t) for t in db.query(StockTransfer).order_by(StockTransfer.id.desc()).limit(limit)]


@router.post("/transfers", status_code=status.HTTP_201_CREATED)
def send_transfer(
    body: TransferIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Lily sends stock to Mary's: stock goes out at Lily now, priced at Lily's rate today."""
    _require_branch(branch, "lily", "send a transfer")
    item = db.get(InventoryItem, body.item_id)
    if item is None or not item.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found.")
    if body.quantity > (item.current_quantity or 0):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Lily has only {item.current_quantity} {item.unit} of {item.name}.")
    t = StockTransfer(
        from_item_id=item.id, name=item.name, unit=item.unit, count_mode=item.count_mode,
        pack_size=item.pack_size, pack_unit=item.pack_unit, category_id=item.category_id, brand=item.brand,
        unit_price=_send_price(db, item), quantity_sent=body.quantity, status="sent",
        note=body.note, sent_by=current_user.username,
    )
    db.add(t)
    db.flush()
    _move(db, item, -body.quantity, current_user.username, f"To Mary's Kitchen (transfer #{t.id})")
    db.commit()
    return _transfer_out(t)


@router.post("/transfers/{transfer_id}/receive")
def receive_transfer(
    transfer_id: int,
    body: ReceiveIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Mary's confirms what arrived. Stock goes in at Mary's, at the price it was sent at.

    The first transfer of an item creates Mary's copy of it, linked to the Lily item.
    """
    _require_branch(branch, "mk", "receive a transfer")
    t = db.get(StockTransfer, transfer_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transfer not found.")
    if t.status != "sent":
        raise HTTPException(status.HTTP_409_CONFLICT, "This transfer was already received.")
    received = t.quantity_sent if body.quantity is None else body.quantity
    if received > t.quantity_sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Only {t.quantity_sent} {t.unit} was sent; more can't arrive than left Lily.")
    note = (body.note or "").strip() or None
    if received != t.quantity_sent and not note:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Say what happened when the quantity is different.")
    # Claim the transfer atomically, so two receipts at once can't both add stock.
    claimed = db.query(StockTransfer).filter(StockTransfer.id == t.id, StockTransfer.status == "sent") \
        .update({"status": "received" if received == t.quantity_sent else "adjusted"}, synchronize_session="fetch")
    if claimed != 1:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This transfer was already received.")

    item = db.query(InventoryItem).filter(InventoryItem.source_item_id == t.from_item_id).first()
    if item is None:
        item = InventoryItem(
            name=t.name, unit=t.unit, count_mode=t.count_mode, pack_size=t.pack_size, pack_unit=t.pack_unit,
            category_id=t.category_id, brand=t.brand, source_item_id=t.from_item_id,
            current_quantity=0, min_threshold=0,
        )
        db.add(item)
        db.flush()
    if t.unit_price is not None:
        # Typed in the unit it was sent in; the item's own unit is worked out from that.
        item.price_amount, item.price_qty, item.price_unit = t.unit_price, Decimal(1), t.unit
    # Its value at the sent price: Mary's daily sheet shows it as that day's In.
    value = None if t.unit_price is None else (received * t.unit_price).quantize(_CENT)
    _move(db, item, received, current_user.username, f"From Lily Cafe (transfer #{t.id})", value)

    t.to_item_id = item.id
    t.quantity_received = received
    t.receive_note = note
    t.received_by = current_user.username
    t.received_at = business_day.utcnow()
    db.commit()
    price_history.record(db, "typed_price", current_user.username, detail=f"Transfer #{t.id} received")
    return _transfer_out(t)
