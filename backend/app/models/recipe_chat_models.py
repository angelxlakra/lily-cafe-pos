"""A saved recipe-chat session: the cards she is working on, kept so she can leave and come back."""

from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from app.db.session import Base


class RecipeChatSession(Base):
    __tablename__ = "recipe_chat_sessions"

    # Made by the browser (a uuid), so the page can start working before the first save returns.
    id = Column(String(40), primary_key=True)
    owner = Column(String(100), nullable=False, index=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily")
    # The cards and the page's own bookkeeping, as JSON. The server never reads inside it except to decide "done".
    state = Column(Text, nullable=False)
    # "open" while any card is left to do; "done" once every card is saved, removed or handed off.
    status = Column(String(10), nullable=False, default="open", server_default="open")
    # Bumped on every save. A save made from an older copy is refused, so two devices never overwrite each other silently.
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
