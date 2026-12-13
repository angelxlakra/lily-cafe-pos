"""Morning Market Run: owner plans night-before split (Mary's + Lily), manager
confirms quantities along the physical route (Market -> Mary's -> Lily), and
Lily's counter enters itemized invoice amounts on the Daily Sheet.

Both tables are unbranched (like StockTransfer): Lily, Mary's, and the owner
read the same run, with the API filtering Mary's view to its own lines.
"""

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import relationship

from app.db.session import Base


class MarketRun(Base):
    __tablename__ = "market_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_date = Column(Date, unique=True, nullable=False, index=True)
    # planned -> in_progress -> completed
    status = Column(String(20), nullable=False, default="planned", server_default="planned")
    note = Column(String(300), nullable=True)
    created_by = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    lines = relationship(
        "MarketRunLine",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="MarketRunLine.id",
    )


class MarketRunLine(Base):
    __tablename__ = "market_run_lines"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("market_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    # Always points to the Lily InventoryItem (all purchasing happens on Lily's side).
    item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)

    # Snapshot of item identity at plan/add time.
    name = Column(String(200), nullable=False)
    unit = Column(String(20), nullable=False)
    brand = Column(String(100), nullable=True)
    vendor_name = Column(String(120), nullable=True)

    # Owner's night-before plan.
    planned_marys_qty = Column(Numeric(10, 2), nullable=False, default=0)
    planned_lily_qty = Column(Numeric(10, 2), nullable=False, default=0)

    # Manager's morning actuals (quantity-only on the road).
    actual_bought_qty = Column(Numeric(10, 2), nullable=True)
    actual_marys_qty = Column(Numeric(10, 2), nullable=True)
    actual_lily_qty = Column(Numeric(10, 2), nullable=True)

    # planned -> dropped_mk -> delivered_lily -> priced (or skipped)
    status = Column(String(20), nullable=False, default="planned", server_default="planned")
    # Fixed-price items (e.g. chicken) pre-fill their known rate on the Daily Sheet.
    is_fixed_price = Column(Boolean, nullable=False, default=False, server_default="0")
    unit_price = Column(Numeric(12, 4), nullable=True)
    total_amount = Column(Numeric(10, 2), nullable=True)

    transfer_id = Column(Integer, ForeignKey("stock_transfers.id"), nullable=True, index=True)
    purchase_tx_id = Column(Integer, ForeignKey("inventory_transactions.id"), nullable=True, index=True)

    note = Column(String(300), nullable=True)
    dropped_by = Column(String(100), nullable=True)
    dropped_at = Column(DateTime(timezone=True), nullable=True)
    delivered_by = Column(String(100), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    priced_by = Column(String(100), nullable=True)
    priced_at = Column(DateTime(timezone=True), nullable=True)

    run = relationship("MarketRun", back_populates="lines")
