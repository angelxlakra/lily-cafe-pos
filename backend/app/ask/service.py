"""Turn a question into an answer made of blocks.

The model plans; this module checks the plan, runs each block, and puts the
sentences together. Every clarification the owner sees is generated in code,
from real menu names and real period errors. The model's message is only used
for the two things it alone knows: that a question is ambiguous, or
unanswerable.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ask.blocks import AnswerBlock, Clarify, PlanError, as_plan, headline, prepare, run_block
from app.ask.periods import IST
from app.ask.router import Router, RouterDecision
from app.ask.taps import (
    Change,
    Controls,
    Tap,
    add_other_half,
    add_taps,
    apply_change,
    controls,
    make_plan,
    page_title,
    suggestions,
)


class AskResponse(BaseModel):
    kind: Literal["answer", "report", "clarify", "unsupported"]
    # answer
    title: str | None = None
    headline: str | None = None
    controls: Controls | None = None
    blocks: list[AnswerBlock] | None = None
    # The plan as run, with real dates. The client sends it with the next question.
    plan: RouterDecision | None = None
    # clarify / unsupported
    message: str | None = None
    candidates: list[str] = []
    suggestions: list[Tap] = []
    # report: for pages opened before answers became blocks. Remove once none can be left.
    report_id: str | None = None
    period_label: str | None = None
    dish: str | None = None
    caption: str | None = None
    data: dict[str, Any] | None = None
    decision: RouterDecision | None = None


def ask(
    db: Session,
    question: str,
    router: Router,
    previous: RouterDecision | None = None,
    previous_question: str | None = None,
    now: datetime | None = None,
    blocks: bool = False,
) -> AskResponse:
    """``blocks`` is False for a page opened before answers became blocks."""
    now = now or datetime.now(IST)
    plan = router.decide(question, previous, now.astimezone(IST).date(), previous_question)

    if plan.action == "answer":
        return _answer(db, plan, now, title=question, blocks=blocks)
    if plan.action == "clarify":
        return _reply("clarify", plan.message or "Could you say a bit more about what you'd like to see?", plan)
    message = plan.message or "I can't answer that from the records I have."
    return _reply("unsupported", message, plan, suggestions=suggestions(db, plan.closest, now))


def show(db: Session, plan: RouterDecision, change: Change | None = None, now: datetime | None = None) -> AskResponse:
    """A plan the page already has, from a tap or with one thing changed. The model isn't asked."""
    now = now or datetime.now(IST)
    try:
        plan = apply_change(plan, change, now) if change else plan
    except PlanError:
        return _refusal(db, now)
    except Clarify as unclear:
        return _reply("clarify", unclear.message, None, unclear.candidates)
    return _answer(db, plan, now)


def _answer(
    db: Session, plan: RouterDecision, now: datetime, title: str | None = None, blocks: bool = True
) -> AskResponse:
    try:
        ready = prepare(db, plan.blocks, now)
    except PlanError:
        return _refusal(db, now)
    except Clarify as unclear:
        return _reply("clarify", unclear.message, plan, unclear.candidates)

    if not blocks:
        if [block.type for block in ready] != ["report"]:
            return _reply("clarify", "Please refresh the page to see this answer.", None)
        return _single_report(run_block(db, ready[0], now), make_plan(as_plan(ready[0])))

    ready = add_other_half(db, ready)
    answers = [run_block(db, block, now) for block in ready]
    for block, answer in zip(ready, answers, strict=True):
        add_taps(block, answer, now)
    return AskResponse(
        kind="answer",
        title=title or page_title(ready),
        headline=headline(answers),
        controls=controls(ready, now),
        blocks=answers,
        plan=make_plan(*map(as_plan, ready)),
    )


def _refusal(db: Session, now: datetime) -> AskResponse:
    message = "I couldn't work that out. Try asking it another way."
    return _reply("unsupported", message, None, suggestions=suggestions(db, [], now))


def _reply(
    kind, message: str, plan: RouterDecision | None, candidates: list[str] | None = None, suggestions=()
) -> AskResponse:
    return AskResponse(
        kind=kind, message=message, plan=plan, decision=plan, candidates=candidates or [], suggestions=list(suggestions)
    )


def _single_report(card: AnswerBlock, plan: RouterDecision) -> AskResponse:
    if card.error:
        raise RuntimeError("The report could not be run")
    return AskResponse(
        kind="report",
        report_id=card.report_id,
        title=card.title,
        period_label=card.period_label,
        dish=card.dish,
        caption=card.caption,
        data=card.data,
        decision=plan,
    )
