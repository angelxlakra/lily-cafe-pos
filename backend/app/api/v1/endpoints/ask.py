"""Natural-language questions about the cafe."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from openai import OpenAIError
from pydantic import BaseModel, BeforeValidator, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app import schemas
from app.api.deps import get_current_owner, get_db
from app.ask import digest as digest_service
from app.ask.llm import NoDecision, OpenAIRouter
from app.ask.router import Router, RouterDecision
from app.ask.service import AskResponse, ask, show
from app.ask.taps import Change
from app.core.ai_errors import ai_error_detail
from app.core.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)


def _plan_or_none(value: Any) -> Any:
    """A page opened before answers became blocks sends its old kind of plan: start afresh."""
    try:
        return RouterDecision.model_validate(value)
    except ValidationError:
        return None


class AskRequest(BaseModel):
    """Either a question, or a plan the page already has, with at most one change."""

    question: str | None = Field(default=None, min_length=1, max_length=500)
    plan: RouterDecision | None = None
    change: Change | None = None
    # From the previous response, so "and last month?" keeps its context.
    previous: Annotated[RouterDecision | None, BeforeValidator(_plan_or_none)] = None
    previous_question: str | None = Field(default=None, max_length=500)
    # Whether the page can show an answer made of blocks.
    blocks: bool = False

    @model_validator(mode="after")
    def _question_or_plan(self):
        if (self.question is None) == (self.plan is None):
            raise ValueError("send a question or a plan")
        if self.change and self.plan is None:
            raise ValueError("a change needs a plan")
        return self


def get_router() -> Router | None:
    return OpenAIRouter() if settings.OPENAI_API_KEY else None


@router.post("", response_model=AskResponse)
def ask_question(
    body: AskRequest,
    db: Session = Depends(get_db),
    llm: Router | None = Depends(get_router),
    current_user: schemas.TokenData = Depends(get_current_owner),
):
    """Answer a question from the cafe's records. Owner only — the answers cover
    the full financial history, as the analytics endpoints do."""
    if body.plan:
        return show(db, body.plan, body.change)
    if llm is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ask is not configured on this server",
        )
    try:
        return ask(
            db,
            body.question,
            llm,
            previous=body.previous,
            previous_question=body.previous_question,
            blocks=body.blocks,
        )
    except (OpenAIError, NoDecision) as error:
        logger.exception("ask: the model call failed")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            ai_error_detail(error, "Couldn't read that question just now. Try again in a moment."),
        )


class DigestResponse(BaseModel):
    """The latest stored digest, or nothing if none has been built yet."""

    digest: dict | None = None


@router.get("/digest", response_model=DigestResponse)
def latest_digest(
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_owner),
):
    """The most recent morning digest. Owner only, like the rest of Ask.

    Deliberately independent of the router dependency: the digest is computed
    entirely in code, so it still works on a server with no model configured.
    """
    row = digest_service.latest_stored(db)
    return DigestResponse(digest=digest_service.as_payload(row) if row else None)
