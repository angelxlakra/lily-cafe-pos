from sqlalchemy import Column, Date, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from app.db.session import Base


class PurchaseEditLog(Base):
    """One edit or delete of a purchase line on the daily sheet, with its reason. Only ever added to.

    No foreign keys on purpose: a deleted line must keep its history.
    SQLite triggers (ensure_purchase_edit_guard) refuse any UPDATE or DELETE.
    """

    __tablename__ = "purchase_edits"

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(Integer, nullable=False, index=True)
    item_id = Column(Integer, nullable=False)
    item_name = Column(String(200), nullable=False)
    business_date = Column(Date, nullable=False, index=True)
    action = Column(String(10), nullable=False)  # edit | delete
    unit = Column(String(20), nullable=False)  # the unit the quantities in `changes` are in
    # JSON: {"field": [old, new], ...}, only the fields that changed; a delete has new = null.
    changes = Column(Text, nullable=False)
    reason = Column(String(300), nullable=False)
    actor = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
