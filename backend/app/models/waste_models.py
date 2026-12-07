"""Waste log: what was thrown away or eaten by staff. A record only; stock is not touched.

Append-only. A mistake is fixed with a new row whose `corrects_id` points at the old one.
On SQLite, triggers created with the table refuse any UPDATE or DELETE.
"""

from sqlalchemy import DDL, Column, Date, DateTime, ForeignKey, Integer, String, event, func

from app.db.session import Base


class WasteEntry(Base):
    __tablename__ = "waste_log"

    id = Column(Integer, primary_key=True, index=True)
    day = Column(Date, nullable=False, index=True)
    item = Column(String(200), nullable=False)
    quantity = Column(String(100), nullable=False)
    consumed_by = Column(String(100), nullable=True)
    made_by = Column(String(100), nullable=True)
    recorded_by = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    corrects_id = Column(Integer, ForeignKey("waste_log.id"), nullable=True, unique=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")


for _verb in ("UPDATE", "DELETE"):
    event.listen(
        WasteEntry.__table__,
        "after_create",
        DDL(
            f"CREATE TRIGGER IF NOT EXISTS waste_log_no_{_verb.lower()} BEFORE {_verb} ON waste_log "
            "BEGIN SELECT RAISE(ABORT, 'waste_log is append-only'); END"
        ).execute_if(dialect="sqlite"),
    )
