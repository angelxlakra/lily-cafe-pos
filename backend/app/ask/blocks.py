"""Check a plan of blocks and make it ready to run.

A plan comes from the model or straight from a client, and neither is trusted.
``check_shape`` refuses one that isn't well formed. ``prepare`` then turns the
owner's words into exact names and real days, and stops both sides of a
comparison at the same point, so running a block needs no further decisions.
"""

from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ask.entities import match_name
from app.ask.metrics import ALL, Measure, Scope
from app.ask.periods import (
    IST,
    DaySpec,
    MonthSpec,
    NamedPeriod,
    NamedSpec,
    PeriodError,
    ResolvedPeriod,
    align,
    previous_of,
    resolve,
)
from app.ask.reports import REPORTS
from app.ask.router import BlockOut, PreviousOut, ScopeOut, to_period_spec
from app.models.models import Category, MenuItem

MAX_BLOCKS = 5
DEFAULT_LIMIT = 10
MAX_LIMIT = 50

# type: (fields it needs, fields it may have). Anything else must be null.
_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "report": ({"report"}, {"period", "dish", "limit"}),
    "trend": ({"measure"}, {"scope", "period", "compare_to"}),
    "compare": ({"side_a", "side_b"}, {"measures"}),
    "ranking": ({"by", "order"}, {"scope", "period", "compare_to", "limit"}),
}


class PlanError(ValueError):
    """The plan isn't well formed. Nothing the owner could answer would fix it."""


class Clarify(Exception):
    """The plan is fine but the owner has to settle something first."""

    def __init__(self, message: str, candidates: list[str] | None = None):
        super().__init__(message)
        self.message = message
        self.candidates = candidates or []


@dataclass(frozen=True)
class Side:
    scope: Scope
    period: ResolvedPeriod


@dataclass(frozen=True)
class ReadyBlock:
    """A block with exact names, real days and every default filled in."""

    type: str
    report: str | None = None
    dish: str | None = None
    limit: int = DEFAULT_LIMIT
    measures: tuple[Measure, ...] = ()  # one for a trend
    scope: Scope = ALL
    period: ResolvedPeriod | None = None
    compare_to: ResolvedPeriod | None = None
    sides: tuple[Side, Side] | None = None  # the later one first
    by: str | None = None
    order: str | None = None


# ----------------------------------------------------------------------
# Shape
# ----------------------------------------------------------------------


def check_shape(blocks: list[BlockOut]) -> None:
    if not 1 <= len(blocks) <= MAX_BLOCKS:
        raise PlanError(f"{len(blocks)} blocks")
    if any(block in blocks[:i] for i, block in enumerate(blocks)):
        raise PlanError("the same block twice")
    if len(blocks) > 1 and any(b.report == "period_summary" for b in blocks):
        raise PlanError("period_summary is a whole page on its own")
    for block in blocks:
        _check_block(block)


def _check_block(block: BlockOut) -> None:
    needed, optional = _FIELDS[block.type]
    given = {name for name in BlockOut.model_fields if name != "type" and getattr(block, name) is not None}
    if missing := needed - given:
        raise PlanError(f"{block.type} without {sorted(missing)}")
    if stray := given - needed - optional:
        raise PlanError(f"{block.type} with {sorted(stray)}")

    sides = [side.scope for side in (block.side_a, block.side_b) if side]
    scopes = [scope for scope in (block.scope, *sides) if scope]
    if any(scope.kind in ("category", "dish") and not scope.name for scope in scopes):
        raise PlanError("a category or dish without a name")

    if block.measures == []:
        raise PlanError("compare without measures")
    # Items sold don't carry an average order; only whole bills do.
    if Measure.AVERAGE_ORDER in (block.measure, *(block.measures or ())) and any(s.kind != "all" for s in scopes):
        raise PlanError("average order of part of the menu")

    if block.order in ("rising", "falling") and block.compare_to is None:
        raise PlanError(f"{block.order} against nothing")
    if block.by == "category" and block.scope and block.scope.kind == "dish":
        raise PlanError("categories of one dish")


# ----------------------------------------------------------------------
# Names, days and defaults
# ----------------------------------------------------------------------


def prepare(db: Session, blocks: list[BlockOut], now: datetime) -> list[ReadyBlock]:
    """``now`` is timezone-aware. Raises PlanError or Clarify."""
    check_shape(blocks)
    try:
        return [_PREPARE[block.type](db, block, now) for block in blocks]
    except ValidationError as error:  # month 13, 31 February
        raise Clarify("That isn't a real date. Which day or month would you like?") from error
    except PeriodError as error:
        raise Clarify(str(error)) from error


def _report(db: Session, block: BlockOut, now: datetime) -> ReadyBlock:
    report = REPORTS[block.report]
    period = None
    if report.period != "none":
        _, period = _period(block.period, now, report.default_period)
        if report.period == "single_day" and not period.is_single_day:
            raise PeriodError(f"{report.title} is for one day at a time. Which day would you like?")
    dish = None
    if report.needs_dish:
        if not block.dish:
            raise Clarify("Which dish would you like to see?")
        dish = _dish(db, block.dish)
    return ReadyBlock("report", report=report.id, dish=dish, period=period, limit=_limit(block))


def _trend(db: Session, block: BlockOut, now: datetime) -> ReadyBlock:
    period, compare_to = _periods(block, now)
    return ReadyBlock(
        "trend", measures=(block.measure,), scope=_scope(db, block.scope), period=period, compare_to=compare_to
    )


def _ranking(db: Session, block: BlockOut, now: datetime) -> ReadyBlock:
    period, compare_to = _periods(block, now)
    return ReadyBlock(
        "ranking",
        by=block.by,
        order=block.order,
        limit=_limit(block),
        scope=_scope(db, block.scope),
        period=period,
        compare_to=compare_to,
    )


def _compare(db: Session, block: BlockOut, now: datetime) -> ReadyBlock:
    scopes = [_scope(db, side.scope) for side in (block.side_a, block.side_b)]
    (spec_a, a), (spec_b, b) = (_period(side.period, now) for side in (block.side_a, block.side_b))
    if scopes[0] == scopes[1] and (a.start_day, a.end_day) == (b.start_day, b.end_day):
        raise Clarify("Those are the same thing. What should I compare it with?")
    a, b = _aligned(spec_a, a, spec_b, b, now)

    sides = (Side(scopes[0], a), Side(scopes[1], b))
    # "August and September" is September against August: change runs forwards.
    if scopes[0] == scopes[1] and _starts(a) < _starts(b):
        sides = sides[::-1]
    measures = block.measures or [
        Measure.SALES,
        Measure.ORDERS,
        *([Measure.AVERAGE_ORDER] if scopes == [ALL, ALL] else []),
    ]
    return ReadyBlock("compare", measures=tuple(dict.fromkeys(measures)), sides=sides)


_PREPARE = {"report": _report, "trend": _trend, "compare": _compare, "ranking": _ranking}


def _limit(block: BlockOut) -> int:
    return DEFAULT_LIMIT if block.limit is None else max(1, min(block.limit, MAX_LIMIT))


def _period(out, now: datetime, default: NamedPeriod | None = None):
    spec = to_period_spec(out) if out else NamedSpec(name=default or NamedPeriod.THIS_MONTH)
    return spec, resolve(spec, now.astimezone(IST).date())


def _periods(block: BlockOut, now: datetime) -> tuple[ResolvedPeriod, ResolvedPeriod | None]:
    spec, period = _period(block.period, now)
    if block.compare_to is None:
        return period, None
    if isinstance(block.compare_to, PreviousOut):
        return align(period, previous_of(spec, period, now.astimezone(IST).date()), now)
    other_spec, other = _period(block.compare_to, now)
    return _aligned(spec, period, other_spec, other, now)


def _aligned(spec_a, a: ResolvedPeriod, spec_b, b: ResolvedPeriod, now: datetime):
    """Cut a finished period to match a running one only when they are the same kind.

    "This week vs November" keeps all of November: two days of it isn't what
    was asked, and the average per trading day makes the lengths comparable.
    """
    return align(a, b, now) if _kind(spec_a) == _kind(spec_b) else (a, b)


def _kind(spec) -> str:
    if isinstance(spec, MonthSpec):
        return "month"
    if isinstance(spec, DaySpec):
        return "day"
    if isinstance(spec, NamedSpec):
        return {
            NamedPeriod.TODAY: "day",
            NamedPeriod.YESTERDAY: "day",
            NamedPeriod.THIS_WEEK: "week",
            NamedPeriod.LAST_WEEK: "week",
            NamedPeriod.THIS_MONTH: "month",
            NamedPeriod.LAST_MONTH: "month",
            NamedPeriod.THIS_YEAR: "year",
        }.get(spec.name, "days")
    return "days"


def _starts(period: ResolvedPeriod) -> str:
    return period.start_day.isoformat() if period.start_day else ""


def _scope(db: Session, out: ScopeOut | None) -> Scope:
    if out is None or out.kind == "all":
        return ALL
    if out.kind == "dish":
        return Scope("dish", _dish(db, out.name))
    if out.kind == "category":
        return Scope("category", _category(db, out.name))
    return Scope(out.kind)


def _dish(db: Session, wanted: str) -> str:
    match = match_name(wanted, [name for (name,) in db.query(MenuItem.name)])
    if match.is_resolved:
        return match.name
    if match.is_ambiguous:
        raise Clarify(f"Which one did you mean by “{wanted}”?", match.candidates)
    raise Clarify(f"I couldn't find a dish called “{wanted}” on the menu.")


def _category(db: Session, wanted: str) -> str:
    names = [name for (name,) in db.query(Category.name).order_by(Category.name)]
    match = match_name(wanted, names)
    if match.is_resolved:
        return match.name
    if match.is_ambiguous:
        raise Clarify(f"Which category did you mean by “{wanted}”?", match.candidates)
    raise Clarify(f"I couldn't find a category called “{wanted}”. Which of these did you mean?", names)
