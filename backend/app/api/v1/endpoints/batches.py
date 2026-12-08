"""Made a batch: a made item's recipe lines out of stock, its actual yield in.

Admin and owner. No prices here, so an admin can log a batch without seeing costing.
"""

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.business_day import count_night, night_utc_bounds
from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.batch_models import Batch
from app.models.costing_models import DishCosting
from app.models.inventory_models import InventoryItem, InventoryTransaction, TransactionType
from app.schemas import TokenData, UserRole
from app.utils.units import IncompatibleUnitError, to_item_unit

router = APIRouter()


class BatchIn(BaseModel):
    made_item_id: int
    batches: Decimal = Field(gt=0)
    # Defaults to batches × the recipe's yield.
    actual_yield: Optional[Decimal] = Field(None, ge=0)


def _move(item: InventoryItem, change: Decimal, user: str, batch: Batch, note: str) -> InventoryTransaction:
    before = item.current_quantity
    item.current_quantity = before + change
    after = item.current_quantity  # read back: a yes/no item stays at 1
    return InventoryTransaction(
        item_id=item.id, transaction_type=TransactionType.BATCH, quantity=after - before,
        notes=note, recorded_by=user, previous_quantity=before, new_quantity=after, batch=batch,
    )


def _batch_dict(batch: Batch) -> dict:
    expected, actual = Decimal(batch.expected_yield), Decimal(batch.actual_yield)
    return {
        "id": batch.id,
        "made_item_id": batch.made_item_id,
        "name": batch.made_item.name,
        "unit": batch.unit,
        "batches": batch.batches,
        "expected_yield": expected,
        "actual_yield": actual,
        "yield_loss": max(expected - actual, Decimal(0)),
        "recorded_by": batch.recorded_by,
        "created_at": batch.created_at,
        "lines": [
            {"item_id": t.item_id, "name": t.item.name, "quantity": -t.quantity, "unit": t.unit}
            for t in batch.moves if t.item_id != batch.made_item_id
        ],
    }


@router.get("/made-items")
def made_items(db: Session = Depends(get_db), current_user: TokenData = Depends(get_current_user)):
    """Active made items with a recipe, and what one batch makes. No costs."""
    rows = (
        db.query(InventoryItem, DishCosting.yield_units)
        .join(DishCosting, DishCosting.inventory_item_id == InventoryItem.id)
        .filter(InventoryItem.is_active)
        .order_by(InventoryItem.name)
        .all()
    )
    return [{"id": i.id, "name": i.name, "unit": i.unit, "yield_per_batch": y} for i, y in rows]


@router.post("", status_code=201)
def make_batch(body: BatchIn, db: Session = Depends(get_db), current_user: TokenData = Depends(get_current_user)):
    """Ingredients out per the recipe × batches, actual yield in, in one transaction.

    Units convert as sales usage does (to_item_unit, pack size bridging).
    Yes/no lines aren't counted in amounts, so they aren't deducted. A line
    that can't be converted refuses the whole batch, before anything moves.
    """
    made = db.get(InventoryItem, body.made_item_id)
    recipe = made.recipe if made else None
    if recipe is None:
        raise HTTPException(status_code=404, detail="No recipe for that made item")

    outs, unconvertible = [], []
    for line in recipe.ingredients:
        item = line.inventory_item
        if item.is_presence:
            continue
        try:
            outs.append((item, to_item_unit(Decimal(line.quantity) * body.batches, line.unit, item.unit, item.pack_size, item.pack_unit)))
        except IncompatibleUnitError:
            unconvertible.append(f"{item.name} ({line.unit} → {item.unit})")
    if unconvertible:
        raise HTTPException(status_code=422, detail="Set a pack size first: " + ", ".join(unconvertible))

    expected = Decimal(recipe.yield_units) * body.batches
    batch = Batch(
        made_item_id=made.id, batches=body.batches, expected_yield=expected,
        actual_yield=expected if body.actual_yield is None else body.actual_yield,
        unit=made.unit, recorded_by=current_user.username,
    )
    note = f"Batch: {body.batches.normalize():f} × {made.name}"
    db.add(batch)
    # ponytail: stock and moves are Numeric(10, 2), so 15 g out of a kg item reads 0.01 kg;
    # widen those shared columns if spices stay counted in kg.
    for item, quantity in outs:
        db.add(_move(item, -quantity, current_user.username, batch, note))
    db.add(_move(made, Decimal(batch.actual_yield), current_user.username, batch, note))
    db.commit()
    db.refresh(batch)
    return _batch_dict(batch)


@router.get("")
def list_batches(
    business_date: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
):
    """One count night's batches (default tonight), oldest first. Other days: owner only, as the sheet."""
    today = count_night()
    day = business_date or today
    if day != today and current_user.role != UserRole.OWNER:
        raise HTTPException(status_code=403, detail="Only the owner can open other days' sheets")
    start, end = night_utc_bounds(day)
    rows = db.query(Batch).filter(Batch.created_at >= start, Batch.created_at < end).order_by(Batch.id).all()
    return [_batch_dict(b) for b in rows]


def batch_out(db: Session, day: date, item_ids, kind: TransactionType = TransactionType.BATCH) -> dict[int, Decimal]:
    """What batches (or moves of another `kind`) took out of each item over one count night."""
    start, end = night_utc_bounds(day)
    rows = (
        db.query(InventoryTransaction.item_id, InventoryTransaction.quantity)
        .filter(
            InventoryTransaction.transaction_type == kind,
            InventoryTransaction.quantity < 0,
            InventoryTransaction.item_id.in_(list(item_ids)),
            InventoryTransaction.created_at >= start,
            InventoryTransaction.created_at < end,
        )
    )
    out: dict[int, Decimal] = {}
    for item_id, quantity in rows:
        out[item_id] = out.get(item_id, Decimal(0)) - quantity
    return out
