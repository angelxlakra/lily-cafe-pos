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


class AskResponse(BaseModel):
    kind: Literal["answer", "report", "clarify", "unsupported"]
    # answer
    headline: str | None = None
    blocks: list[AnswerBlock] | None = None
    # The plan as run, with real dates. The client sends it with the next question.
    plan: RouterDecision | None = None
    # clarify / unsupported
    message: str | None = None
    candidates: list[str] = []
    # report: for pages opened before answers became blocks. Remove once none can be left.
    report_id: str | None = None
    title: str | None = None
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

    if plan.action == "unsupported":
        return _reply("unsupported", plan.message or "I can't answer that from the records I have.", plan)
    if plan.action == "clarify":
        return _reply("clarify", plan.message or "Could you say a bit more about what you'd like to see?", plan)

    try:
        ready = prepare(db, plan.blocks, now)
    except PlanError:
        return _reply("unsupported", "I couldn't work that out. Try asking it another way.", None)
    except Clarify as unclear:
        return _reply("clarify", unclear.message, plan, unclear.candidates)

    if not blocks and [block.type for block in ready] != ["report"]:
        return _reply("clarify", "Please refresh the page to see this answer.", None)

    as_run = plan.model_copy(update={"blocks": [as_plan(block) for block in ready], "message": None, "closest": []})
    answers = [run_block(db, block, now) for block in ready]
    if not blocks:
        return _single_report(answers[0], as_run)
    return AskResponse(kind="answer", headline=headline(answers), blocks=answers, plan=as_run)


def _reply(kind, message: str, plan: RouterDecision | None, candidates: list[str] | None = None) -> AskResponse:
    return AskResponse(kind=kind, message=message, plan=plan, decision=plan, candidates=candidates or [])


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
