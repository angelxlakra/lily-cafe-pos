"""Mary's Kitchen: its daily sales record and the stock Lily sends it.

Daily sales: one row per day per branch, typed by the admin. The total and the
average per order are worked out, never stored. Edits need a reason and are kept
in `daily_sales_edits`, which (like waste_log) the database refuses to change.

Transfers carry no `branch`: both sides read the same log. The row snapshots
what Mary's needs to create its own copy of the item, so receiving never reads
Lily's rows.
"""

from sqlalchemy import (
    DDL, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, event, func,
)

from app.db.session import Base


def _branch():
    return Column(String(20), nullable=False, default="lily", server_default="lily")


class DailySales(Base):
    __tablename__ = "daily_sales"
    __table_args__ = (UniqueConstraint("day", "branch", name="uq_daily_sales_day_branch"),)

    id = Column(Integer, primary_key=True, index=True)
    day = Column(Date, nullable=False, index=True)
    orders = Column(Integer, nullable=False)
    cash = Column(Numeric(10, 2), nullable=False)
    upi = Column(Numeric(10, 2), nullable=False)
    card = Column(Numeric(10, 2), nullable=False)
    recorded_by = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    branch = _branch()


class DailySalesEdit(Base):
    """One change to a day's sales: old and new values (JSON), who, when, why. Append-only."""
    __tablename__ = "daily_sales_edits"

    id = Column(Integer, primary_key=True, index=True)
    sales_id = Column(Integer, ForeignKey("daily_sales.id"), nullable=False, index=True)
    old = Column(Text, nullable=False)
    new = Column(Text, nullable=False)
    reason = Column(String(300), nullable=False)
    edited_by = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    branch = _branch()


for _verb in ("UPDATE", "DELETE"):
    event.listen(
        DailySalesEdit.__table__,
        "after_create",
        DDL(
            f"CREATE TRIGGER IF NOT EXISTS daily_sales_edits_no_{_verb.lower()} BEFORE {_verb} ON daily_sales_edits "
            "BEGIN SELECT RAISE(ABORT, 'daily_sales_edits is append-only'); END"
        ).execute_if(dialect="sqlite"),
    )


class StockTransfer(Base):
    """Lily sent stock to Mary's: out at Lily on send, in at Mary's on receipt."""
    __tablename__ = "stock_transfers"

    id = Column(Integer, primary_key=True, index=True)
    from_item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    to_item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=True)
    # Snapshot of the Lily item at send time.
    name = Column(String(200), nullable=False)
    unit = Column(String(20), nullable=False)
    count_mode = Column(String(10), nullable=False)
    pack_size = Column(Numeric(10, 3), nullable=True)
    pack_unit = Column(String(20), nullable=True)
    category_id = Column(Integer, nullable=True)
    brand = Column(String(100), nullable=True)
    # Lily's price per unit at send time (a made item's costed rate); null if Lily had none.
    unit_price = Column(Numeric(12, 4), nullable=True)
    quantity_sent = Column(Numeric(10, 2), nullable=False)
    quantity_received = Column(Numeric(10, 2), nullable=True)
    # sent -> received (as sent) or adjusted (Mary's changed the quantity)
    status = Column(String(10), nullable=False, default="sent")
    note = Column(String(300), nullable=True)
    # Mary's note on receipt ("2 kg short").
    receive_note = Column(String(300), nullable=True)
    sent_by = Column(String(100), nullable=False)
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    received_by = Column(String(100), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=True)
