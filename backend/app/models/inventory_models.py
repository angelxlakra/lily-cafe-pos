from sqlalchemy import Column, Integer, String, Numeric, Boolean, ForeignKey, DateTime, Date, Enum, event, inspect, select
from decimal import Decimal

from sqlalchemy.orm import relationship, validates
from sqlalchemy.sql import func
import enum
from app.db.session import Base
from app.utils.units import compatible, pack_rate


PRESENCE = "presence"


def presence_quantity(value) -> Decimal:
    """A yes/no item holds exactly 1 (have it) or 0 (out)."""
    return Decimal(1) if value > 0 else Decimal(0)

class InventoryCategory(Base):
    __tablename__ = "inventory_categories"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    # Owner-set position in the nightly count (ties fall back to id, i.e.
    # the order the WhatsApp checklist was imported in).
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    items = relationship("InventoryItem", back_populates="category")

class InventoryItem(Base):
    __tablename__ = "inventory_items"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    unit = Column(String(20), nullable=False)  # "L", "kg", "pcs", "g", "ml"
    current_quantity = Column(Numeric(10, 2), nullable=False, default=0)
    min_threshold = Column(Numeric(10, 2), nullable=False, default=0)
    cost_per_unit = Column(Numeric(12, 4), nullable=True)
    category_id = Column(Integer, ForeignKey("inventory_categories.id"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    # "number" (counted with a quantity) or "presence" (answered yes/no).
    count_mode = Column(String(10), nullable=False, default="number", server_default="number")
    # Optional bridge from the count unit to a recipe unit: 1 bottle holds 700 ml.
    pack_size = Column(Numeric(10, 3), nullable=True)
    pack_unit = Column(String(20), nullable=True)
    # Added inline from the purchase sheet with just a name and unit; the owner
    # still has to configure it. Cleared when the setup grid saves the row.
    needs_setup = Column(Boolean, nullable=False, default=False, server_default="0")
    # Who this is usually ordered from; groups the end-of-count order message.
    # Optional: an item with none still alerts, under "Unassigned".
    default_vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    # Ordered every day whether or not it is low ("garlic, 250 g"), per branch, in
    # this item's unit. Both empty = only when low.
    daily_qty = Column(Numeric(10, 2), nullable=True)
    daily_marys_qty = Column(Numeric(10, 2), nullable=True)
    # "Amul", "Nashik": which make of the item this is. Free text, shown beside the name.
    brand = Column(String(100), nullable=True)
    # The price as the owner typed it: "₹58 / 400 g" is 58, 400, "g". Costing
    # reads it at full precision; cost_per_unit is kept in step (below) as a
    # 4-place cache for the SQL that multiplies by it.
    price_amount = Column(Numeric(12, 4), nullable=True)
    price_qty = Column(Numeric(12, 4), nullable=True)
    price_unit = Column(String(20), nullable=True)
    # MRP printed on the pack, typed the same way. A reference only: never costs anything.
    mrp_amount = Column(Numeric(12, 4), nullable=True)
    mrp_qty = Column(Numeric(12, 4), nullable=True)
    mrp_unit = Column(String(20), nullable=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
    # At Mary's: the Lily item this one was first transferred from.
    source_item_id = Column(Integer, nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    category = relationship("InventoryCategory", back_populates="items")
    default_vendor = relationship("Vendor")
    transactions = relationship("InventoryTransaction", back_populates="item")
    costing_ingredients = relationship("DishCostingIngredient", back_populates="inventory_item")
    # How this is made, when it is made in the kitchen rather than bought.
    recipe = relationship("DishCosting", back_populates="made_item", uselist=False, cascade="all, delete-orphan")

    @validates("current_quantity", "count_mode")
    def _clamp_presence(self, key, value):
        """Keep a yes/no item at 1 or 0 whoever writes it.

        Lives on the model because five paths write current_quantity (count,
        purchase, usage, adjustment, the setup grid); "record usage: 3" on
        chilli oil must land on 0, not -3.
        """
        if key == "count_mode":
            # Also covers InventoryItem(current_quantity=5, count_mode="presence"),
            # where the quantity may be set before the mode.
            if value == PRESENCE and self.current_quantity is not None:
                self.current_quantity = presence_quantity(self.current_quantity)
            return value
        if self.count_mode == PRESENCE and value is not None:
            return presence_quantity(value)
        return value

    @property
    def is_presence(self) -> bool:
        return self.count_mode == PRESENCE

    def price_per_unit(self) -> Decimal | None:
        """The typed price per this item's unit, unrounded; the bare cost_per_unit for rows typed before the pack form."""
        if self.price_amount is not None:
            return pack_rate(self.price_amount, self.price_qty, self.price_unit, self.unit, self.pack_size, self.pack_unit)
        return None if self.cost_per_unit is None else Decimal(self.cost_per_unit)

    def mrp_per_unit(self) -> Decimal | None:
        return pack_rate(self.mrp_amount, self.mrp_qty, self.mrp_unit, self.unit, self.pack_size, self.pack_unit)

    @property
    def is_low_stock(self) -> bool:
        return self.current_quantity < self.min_threshold

_RATE_PLACES = Decimal("0.0001")


@event.listens_for(InventoryItem, "before_insert")
@event.listens_for(InventoryItem, "before_update")
def _sync_typed_price(mapper, connection, item):
    """Keep the typed price and the cost_per_unit cache in step, whoever writes.

    A bare cost_per_unit write (grid number, reprice, create) is a price typed per
    the item's unit: "₹12 / kg". A pack price, or a unit or pack-size change, works
    the cache out again, so g -> kg never rounds a price.
    """
    state = inspect(item)
    changed = lambda key: state.attrs[key].history.has_changes()
    if changed("cost_per_unit") and not any(changed(k) for k in ("price_amount", "price_qty", "price_unit")):
        if item.cost_per_unit is None:
            item.price_amount = item.price_qty = item.price_unit = None
        else:
            item.price_amount, item.price_qty, item.price_unit = item.cost_per_unit, Decimal(1), item.unit
        return
    old_unit = (state.attrs.unit.history.deleted or [None])[0] if changed("unit") else None
    if old_unit and compatible(old_unit, item.unit):
        if item.price_amount is None and item.cost_per_unit is not None:
            # A price typed before the pack form, per the old unit: keep it as typed.
            item.price_amount, item.price_qty, item.price_unit = item.cost_per_unit, Decimal(1), old_unit
    elif old_unit and item.price_qty == 1 and (item.price_unit or "").lower() == old_unit.lower():
        # pcs -> kg: "₹80 a piece" says nothing about a kg; the number stands for the new unit, as before.
        item.price_unit = item.unit
    if item.price_amount is not None:
        rate = item.price_per_unit()
        item.cost_per_unit = None if rate is None else max(rate.quantize(_RATE_PLACES), _RATE_PLACES)


class Vendor(Base):
    """Who a purchase was bought from. Deliberately minimal: a purchase never
    waits on vendor setup, so vendor_id on a transaction stays optional."""
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(30), nullable=True)
    notes = Column(String(500), nullable=True)
    # The order message, with {vendor}, {date}, {items} (and {greeting}). Blank = the default.
    message_template = Column(String(1000), nullable=True)
    # Fetched on the morning market run, rather than delivering to the cafe.
    on_morning_run = Column(Boolean, nullable=False, default=False, server_default="0")
    # Deleting archives: past purchases keep the name, pickers drop the vendor.
    archived_at = Column(DateTime(timezone=True), nullable=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class TransactionType(str, enum.Enum):
    PURCHASE = "PURCHASE"
    USAGE = "USAGE"
    ADJUSTMENT = "ADJUSTMENT"
    # Made a batch: ingredients out (negative), the made item in (positive).
    BATCH = "BATCH"
    # Lily -> Mary's: out at Lily when sent, in at Mary's when received.
    TRANSFER = "TRANSFER"

class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    
    id = Column(Integer, primary_key=True, index=True)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    transaction_type = Column(String(20), nullable=False, index=True) # Storing enum as string for simplicity in SQLite
    quantity = Column(Numeric(10, 2), nullable=False)  # Positive or negative
    notes = Column(String(500), nullable=True)
    recorded_by = Column(String(100), nullable=False)  # Username/staff name
    previous_quantity = Column(Numeric(10, 2), nullable=False)
    new_quantity = Column(Numeric(10, 2), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    # What was paid for this line, in rupees. PURCHASE rows only; NULL when not
    # entered. 0 is a gift. Unit price is total_amount / quantity, never stored.
    total_amount = Column(Numeric(10, 2), nullable=True)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True, index=True)
    # How many were bought ("2" × 1 kg at ₹65). quantity ÷ pack_count is the
    # unit quantity and total_amount ÷ pack_count the rate; neither is stored.
    pack_count = Column(Numeric(10, 3), nullable=True)
    # The item's unit when this was recorded. quantity is in it, so a later
    # g -> kg change can't turn "4000 g for ₹480" into a price of ₹0.12/kg.
    # Filled in on insert (below); rows from before it existed were backfilled
    # with their item's unit at the time.
    unit = Column(String(20), nullable=True)
    # PURCHASE rows only: "pending" until the owner approves the price, then
    # "approved" or "rejected". NULL is a legacy row and counts as approved.
    # Only approved rows can become the item's price; stock moves regardless.
    price_status = Column(String(10), nullable=True)
    price_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    # BATCH rows only: which batch moved this (batch_models.Batch).
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=True, index=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")

    # Relationships
    item = relationship("InventoryItem", back_populates="transactions")
    vendor = relationship("Vendor")


@event.listens_for(InventoryTransaction, "before_insert")
def _record_unit(mapper, connection, target):
    """Every movement records its item's unit, whichever of the writers made it.

    Read through the flush's connection: an item's own unit change in the same
    flush is written first, since the transaction row depends on the item.
    """
    if target.unit is None and target.item_id is not None:
        target.unit = connection.execute(
            select(InventoryItem.unit).where(InventoryItem.id == target.item_id)
        ).scalar()


class CountLineStatus(str, enum.Enum):
    CHECKED = "checked"   # counted and matched the system quantity
    CHANGED = "changed"   # counted and differed; stock was adjusted
    SKIPPED = "skipped"   # not counted this time


class InventoryCount(Base):
    """One saved nightly stock count: who counted, when, and how it went."""
    __tablename__ = "inventory_counts"

    id = Column(Integer, primary_key=True, index=True)
    business_date = Column(Date, nullable=False, index=True)
    counted_by = Column(String(100), nullable=False)
    items_total = Column(Integer, nullable=False)
    items_checked = Column(Integer, nullable=False)
    items_changed = Column(Integer, nullable=False)
    items_skipped = Column(Integer, nullable=False)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    lines = relationship("InventoryCountLine", back_populates="count", cascade="all, delete-orphan")


class InventoryCountLine(Base):
    """Per-item outcome of a count, so "checked, correct" differs from "skipped"."""
    __tablename__ = "inventory_count_lines"

    id = Column(Integer, primary_key=True, index=True)
    count_id = Column(Integer, ForeignKey("inventory_counts.id"), nullable=False, index=True)
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    status = Column(String(10), nullable=False)
    previous_quantity = Column(Numeric(10, 2), nullable=False)
    counted_quantity = Column(Numeric(10, 2), nullable=True)

    count = relationship("InventoryCount", back_populates="lines")
    item = relationship("InventoryItem")
