"""Where an inventory item's price comes from.

One order of precedence, no blending:

1. The unit price of the item's most recent purchase that was paid for
   (total_amount > 0) and whose price the owner has approved: total ÷ quantity, in the item's own unit.
2. Otherwise the typed price ("₹58 / 400 g", read at full precision), if it is above 0.
3. Otherwise no price. A stored 0 is a placeholder, not "free" — 98 live
   items were created at 0.00.

A purchase is read in the item's unit as it is now, not as it was: a line
recorded as 4000 g stays 4 kg after the item moves to kg, so its price is
₹120/kg rather than ₹0.12. A line in a unit the item can no longer convert
from (pcs, now kg) says nothing about today's price and is passed over.

A ₹0 purchase is a gift ("the vendor threw in coriander"). It raises stock
but says nothing about what the item costs, so it never becomes the price.

Nothing here is stored: the price is derived from the purchase log on read,
so it cannot drift from it.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.inventory_models import InventoryItem, InventoryTransaction, TransactionType
from app.utils.units import IncompatibleUnitError, convert

# A new purchase more than this far from the current price is worth a
# "chicken was ₹320/kg, this is ₹520/kg — right?" at entry.
PRICE_JUMP_THRESHOLD = Decimal("0.30")

SOURCE_PURCHASE = "purchase"
SOURCE_TYPED = "typed"

# A purchase's price_status. NULL (rows from before approval) reads as approved.
PRICE_PENDING = "pending"
PRICE_APPROVED = "approved"
PRICE_REJECTED = "rejected"

_PRICE_PLACES = Decimal("0.0001")


def unit_price(total_amount, quantity, exact: bool = False) -> Optional[Decimal]:
    """What one unit cost on this purchase line.

    None when no total was entered, or when the quantity is not positive
    (a yes/no item bought while already in stock records a 0 movement).
    A ₹0 gift gives 0 — true for the line, though never used as the price.
    """
    if total_amount is None or quantity is None:
        return None
    quantity = Decimal(quantity)
    if quantity <= 0:
        return None
    price = Decimal(total_amount) / quantity
    return price if exact else price.quantize(_PRICE_PLACES)


def quantity_in(t: InventoryTransaction, item_unit: str) -> Optional[Decimal]:
    """A movement's quantity in the item's current unit, or None if it can't be read in it."""
    recorded = (t.unit or "").strip()
    if t.quantity is None:
        return None
    if not recorded or recorded.lower() == (item_unit or "").strip().lower():
        return Decimal(t.quantity)
    try:
        return convert(t.quantity, recorded, item_unit)
    except IncompatibleUnitError:
        return None


@dataclass(frozen=True)
class ResolvedPrice:
    price: Optional[Decimal]
    source: Optional[str]           # "purchase", "typed" or None
    as_of: Optional[datetime]       # when the purchase was made; None for typed
    bill: Optional[dict] = None     # a purchase price as billed: total, quantity, unit, pack_count

    def as_dict(self) -> dict:
        return {"current_price": self.price, "price_source": self.source, "price_as_of": self.as_of, "price_bill": self.bill}


NO_PRICE = ResolvedPrice(None, None, None)


def _typed(item: InventoryItem) -> ResolvedPrice:
    rate = item.price_per_unit()
    if rate is not None and rate > 0:
        return ResolvedPrice(rate, SOURCE_TYPED, None)
    return NO_PRICE


def _priced_purchases(db: Session):
    return db.query(InventoryTransaction).filter(
        InventoryTransaction.transaction_type == TransactionType.PURCHASE,
        InventoryTransaction.total_amount > 0,
        InventoryTransaction.quantity > 0,
        # Awaiting the owner, or turned down: stock moved, the price did not.
        or_(InventoryTransaction.price_status.is_(None), InventoryTransaction.price_status == PRICE_APPROVED),
    )


def latest_priced_purchases(db: Session, item_ids: Iterable[int], as_of: Optional[datetime] = None) -> dict[int, InventoryTransaction]:
    """The most recent paid purchase per item, in one query.

    With ``as_of``, only purchases that were the price by then: approved on or
    before it (created, for rows from before approval existed).

    "Most recent" is the highest id: ids are assigned in insert order, and
    unlike created_at (second resolution in SQLite) they never tie when the
    same item appears twice on one sheet.
    """
    ids = list(set(item_ids))
    if not ids:
        return {}
    purchases = _priced_purchases(db)
    if as_of is not None:
        purchases = purchases.filter(
            func.coalesce(InventoryTransaction.price_reviewed_at, InventoryTransaction.created_at) <= as_of
        )
    latest_ids = (
        purchases
        .filter(InventoryTransaction.item_id.in_(ids))
        .with_entities(func.max(InventoryTransaction.id))
        .group_by(InventoryTransaction.item_id)
        .subquery()
    )
    rows = db.query(InventoryTransaction).filter(InventoryTransaction.id.in_(latest_ids.select())).all()
    return {t.item_id: t for t in rows}


def resolve(item: InventoryItem, latest_purchase: Optional[InventoryTransaction]) -> ResolvedPrice:
    """Apply the precedence to an item and its latest paid purchase (if any)."""
    if item.is_presence:
        return NO_PRICE  # a yes/no item has no quantity to price against
    if latest_purchase is not None:
        # Costing reads it unrounded; displays round their own copy.
        price = unit_price(latest_purchase.total_amount, quantity_in(latest_purchase, item.unit), exact=True)
        if price is not None and price > 0:
            bill = {
                "total": latest_purchase.total_amount, "quantity": latest_purchase.quantity,
                "unit": latest_purchase.unit or item.unit, "pack_count": latest_purchase.pack_count,
            }
            return ResolvedPrice(price, SOURCE_PURCHASE, latest_purchase.created_at, bill)
    return _typed(item)


def resolve_many(db: Session, items: Iterable[InventoryItem], as_of: Optional[datetime] = None) -> dict[int, ResolvedPrice]:
    items = list(items)
    latest = latest_priced_purchases(db, (i.id for i in items), as_of)
    return {i.id: resolve(i, latest.get(i.id)) for i in items}


def resolve_one(db: Session, item: InventoryItem) -> ResolvedPrice:
    return resolve_many(db, [item])[item.id]


def price_change(previous: Optional[Decimal], new: Optional[Decimal]) -> Optional[Decimal]:
    """Fractional change from previous to new (0.625 = 62.5% up), or None."""
    if previous is None or new is None or previous <= 0:
        return None
    return ((new - previous) / previous).quantize(_PRICE_PLACES)


def is_price_jump(previous: Optional[Decimal], new: Optional[Decimal]) -> bool:
    change = price_change(previous, new)
    return change is not None and abs(change) > PRICE_JUMP_THRESHOLD
