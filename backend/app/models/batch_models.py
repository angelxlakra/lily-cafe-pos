"""A batch of a kitchen-made item (Cajun masala) made from its recipe."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.session import Base


class Batch(Base):
    """Made N batches: ingredients went out, actual_yield came in.

    The stock moves are InventoryTransaction rows of type BATCH carrying this
    id. expected_yield is batches × the recipe's yield at the time, kept so a
    later recipe edit can't change a past batch's yield loss.
    """

    __tablename__ = "batches"

    id = Column(Integer, primary_key=True, index=True)
    made_item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=False, index=True)
    batches = Column(Numeric(10, 3), nullable=False)
    # In the made item's unit, which is recorded too.
    expected_yield = Column(Numeric(12, 3), nullable=False)
    actual_yield = Column(Numeric(12, 3), nullable=False)
    unit = Column(String(20), nullable=False)
    recorded_by = Column(String(100), nullable=False)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    made_item = relationship("InventoryItem")
    moves = relationship("InventoryTransaction", backref="batch", order_by="InventoryTransaction.id")
