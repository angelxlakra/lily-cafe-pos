"""Recipe chat: a typed recipe in, a checked draft out. Saving uses /costing, as the recipe page does."""

import json
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import schemas
from app.api.deps import get_current_owner, get_db
from app.core.business_day import utcnow
from app.core.ai_errors import ai_error_detail
from app.core.config import settings
from app.db.session import branch_of
from app.models.recipe_chat_models import RecipeChatSession
from app.recipe_chat import service
from app.recipe_chat.llm import Extractor, OpenAIExtractor

router = APIRouter()
logger = logging.getLogger(__name__)


class TurnIn(BaseModel):
    # Empty text means "just re-check the draft" (a tap or a typed answer): no model call.
    text: str = Field(default="", max_length=2000)
    kind_hint: Literal["dish", "made"] | None = None
    # The card she has open: re-checked when there is no text, or changed by the text.
    active: service.Draft | None = None


def build_extractor() -> Extractor:
    if not settings.OPENAI_API_KEY:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Recipe chat is not configured on this server")
    return OpenAIExtractor()


def extractor_factory() -> Callable[[], Extractor]:
    """A dependency that hands back the builder, so a turn with no text never needs a key (tests override this)."""
    return build_extractor


@router.post("/turn", response_model=service.TurnResult)
def recipe_turn(
    body: TurnIn,
    db: Session = Depends(get_db),
    make_extractor: Callable[[], Extractor] = Depends(extractor_factory),
    current_user: schemas.TokenData = Depends(get_current_owner),
):
    """Owner only, like the recipes it fills in."""
    extractor = make_extractor() if body.text.strip() else None
    try:
        return service.turn(db, extractor, body.text, body.kind_hint, body.active)
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("recipe chat: the model call failed")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            ai_error_detail(error, "Couldn't read that just now. Your text is still in the box; try again."),
        )


# ---------------------------------------------------------------------------
# Saved sessions: leave and come back, on the same device or another.
# ---------------------------------------------------------------------------

OPEN_KEEP = timedelta(days=14)   # an untouched, unfinished chat goes after two weeks
DONE_KEEP = timedelta(days=1)    # a finished one stays a day, so Back and a refresh still work
MAX_STATE_BYTES = 300_000


class SessionSummary(BaseModel):
    id: str
    version: int
    updated_at: str | None
    recipes: list[str]
    left: int
    todo: list[str] = []  # names of the recipes still to do, so two chats about the same dishes can be told apart


class SessionOut(BaseModel):
    id: str
    version: int
    status: str
    state: dict[str, Any]


class SessionIn(BaseModel):
    state: dict[str, Any]
    # The version this copy was loaded at; omitted when the page creates the session.
    base_version: int | None = None


class SessionSaved(BaseModel):
    version: int
    status: str


def _cards(state: dict) -> list[dict]:
    cards = state.get("cards")
    return [c for c in cards if isinstance(c, dict)] if isinstance(cards, list) else []


def _left(card: dict) -> bool:
    """A card still to do: it has ingredients and wasn't saved or sent to the recipe page."""
    return bool(card.get("lines")) and not card.get("saved") and not card.get("handed_off")


def _name(card: dict) -> str:
    return (card.get("subject") or {}).get("name") or "Untitled"


def _purge(db: Session) -> None:
    now = utcnow()
    db.query(RecipeChatSession).filter(RecipeChatSession.status == "open", RecipeChatSession.updated_at < now - OPEN_KEEP).delete()
    db.query(RecipeChatSession).filter(RecipeChatSession.status == "done", RecipeChatSession.updated_at < now - DONE_KEEP).delete()
    db.commit()


def _mine(db: Session, user: schemas.TokenData, session_id: str) -> RecipeChatSession | None:
    return db.query(RecipeChatSession).filter(RecipeChatSession.id == session_id, RecipeChatSession.owner == user.username).first()


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(db: Session = Depends(get_db), current_user: schemas.TokenData = Depends(get_current_owner)):
    """Her unfinished recipe chats, newest first."""
    _purge(db)
    rows = (
        db.query(RecipeChatSession)
        .filter(RecipeChatSession.owner == current_user.username, RecipeChatSession.status == "open")
        .order_by(RecipeChatSession.updated_at.desc())
        .all()
    )
    out = []
    for row in rows:
        cards = _cards(json.loads(row.state))
        out.append(SessionSummary(
            id=row.id, version=row.version, updated_at=row.updated_at.isoformat() if row.updated_at else None,
            recipes=[_name(c) for c in cards], left=sum(_left(c) for c in cards), todo=[_name(c) for c in cards if _left(c)],
        ))
    return out


@router.get("/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: str, db: Session = Depends(get_db), current_user: schemas.TokenData = Depends(get_current_owner)):
    _purge(db)
    row = _mine(db, current_user, session_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That recipe chat is gone. It may have finished or been cleared.")
    return SessionOut(id=row.id, version=row.version, status=row.status, state=json.loads(row.state))


@router.put("/sessions/{session_id}", response_model=SessionSaved)
def save_session(session_id: str, body: SessionIn, db: Session = Depends(get_db), current_user: schemas.TokenData = Depends(get_current_owner)):
    """Create or update. A save from an older copy is refused (409) so another device's work isn't overwritten."""
    if not (8 <= len(session_id) <= 40):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad session id.")
    text = json.dumps(body.state)
    if len(text) > MAX_STATE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "This recipe chat is too big to save. Save or remove some recipes first.")
    cards = _cards(body.state)
    state = "done" if cards and not any(_left(c) for c in cards) else "open"
    row = _mine(db, current_user, session_id)
    if row is None:
        if db.query(RecipeChatSession.id).filter(RecipeChatSession.id == session_id).first():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That recipe chat belongs to someone else.")
        row = RecipeChatSession(id=session_id, owner=current_user.username, branch=branch_of(db), state=text, status=state, version=1)
        db.add(row)
    else:
        if body.base_version is not None and body.base_version != row.version:
            raise HTTPException(status.HTTP_409_CONFLICT, "This recipe chat was changed on another device. Reload to see the latest.")
        row.state, row.status, row.version = text, state, row.version + 1
    db.commit()
    return SessionSaved(version=row.version, status=row.status)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, db: Session = Depends(get_db), current_user: schemas.TokenData = Depends(get_current_owner)):
    row = _mine(db, current_user, session_id)
    if row is not None:
        db.delete(row)
        db.commit()
