"""Check a plan of blocks, make it ready, and fill it from the records.

A plan comes from the model or straight from a client, and neither is trusted.
``check_shape`` refuses one that isn't well formed. ``prepare`` then turns the
owner's words into exact names and real days, and stops both sides of a
comparison at the same point, so running a block needs no further decisions.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import pairwise
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.ask import captions, metrics
from app.ask.changes import what_changed
from app.ask.entities import match_name
from app.ask.metrics import ALL, Bucket, Group, Measure, Scope, Totals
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
from app.ask.reports import REPORTS, ReportContext
from app.ask.router import (
    BlockOut,
    DayOut,
    NamedOut,
    PreviousOut,
    RangeOut,
    ScopeOut,
    SideOut,
    to_period_spec,
)
from app.models.models import Category, MenuItem

logger = logging.getLogger(__name__)

MAX_BLOCKS = 5
DEFAULT_LIMIT = 10
MAX_LIMIT = 50

# type: (fields it needs, fields it may have). Anything else must be null.
_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "report": ({"report"}, {"period", "dish", "limit"}),
    "trend": ({"measure"}, {"scope", "period", "compare_to"}),
    "compare": ({"side_a", "side_b"}, {"measures"}),
    "ranking": ({"by", "order"}, {"scope", "period", "compare_to", "limit"}),
    "what_changed": (set(), {"scope", "period", "compare_to"}),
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
        ready = [_PREPARE[block.type](db, block, now) for block in blocks]
    except ValidationError as error:  # month 13, 31 February
        raise Clarify("That isn't a real date. Which day or month would you like?") from error
    except PeriodError as error:
        raise Clarify(str(error)) from error
    # A comparison may have turned itself round, and its note has to run the same way.
    pair = next((b.sides for b in ready if b.sides and b.sides[0].scope == b.sides[1].scope), None)
    if pair:
        a, b = pair
        same = {"scope": a.scope, "period": a.period, "compare_to": b.period}
        ready = [replace(block, **same) if block.type == "what_changed" else block for block in ready]
    # "This month" and "December" can turn out to be one block.
    asked = [as_plan(block) for block in ready]
    return [block for i, block in enumerate(ready) if asked[i] not in asked[:i]]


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


def _what_changed(db: Session, block: BlockOut, now: datetime) -> ReadyBlock:
    against = block.compare_to or PreviousOut(kind="previous")
    period, compare_to = _periods(block.model_copy(update={"compare_to": against}), now)
    return ReadyBlock("what_changed", scope=_scope(db, block.scope), period=period, compare_to=compare_to)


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


_PREPARE = {
    "report": _report,
    "trend": _trend,
    "compare": _compare,
    "ranking": _ranking,
    "what_changed": _what_changed,
}


def _limit(block: BlockOut) -> int:
    return DEFAULT_LIMIT if block.limit is None else max(1, min(block.limit, MAX_LIMIT))


def _period(out, now: datetime, default: NamedPeriod | None = None):
    spec = to_period_spec(out) if out else NamedSpec(name=default or NamedPeriod.THIS_MONTH)
    return spec, resolve(spec, now.astimezone(IST).date())


def dated(block: BlockOut, now: datetime) -> BlockOut:
    """The block with its periods as real dates. Names are left as they are."""
    period, compare_to = _periods(block, now)
    return block.model_copy(update={"period": _dates(period), "compare_to": _dates(compare_to)})


def resolved_period(out, now: datetime) -> ResolvedPeriod:
    return _period(out, now)[1]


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
    Plain dates are alike when they are equally long, which also keeps a plan
    sent back with real dates the way it first ran.
    """
    kind = _kind(spec_a)
    alike = kind == _kind(spec_b) and kind != "days"
    return align(a, b, now) if alike or _length(a) == _length(b) else (a, b)


def _length(period: ResolvedPeriod) -> int | None:
    return (period.end_day - period.start_day).days if period.start_day else None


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


# ----------------------------------------------------------------------
# The plan as run
# ----------------------------------------------------------------------


def as_plan(block: ReadyBlock) -> BlockOut:
    """The block as a plan with exact names and real dates, so it means the same days tomorrow."""
    fields: dict[str, Any] = dict.fromkeys(BlockOut.model_fields)
    fields |= {"type": block.type, "period": _dates(block.period), "compare_to": _dates(block.compare_to)}
    if block.type == "report":
        fields |= {"report": block.report, "dish": block.dish, "limit": block.limit}
    elif block.type == "trend":
        fields |= {"measure": block.measures[0], "scope": _scope_out(block.scope)}
    elif block.type == "ranking":
        fields |= {"by": block.by, "order": block.order, "limit": block.limit, "scope": _scope_out(block.scope)}
    elif block.type == "what_changed":
        fields |= {"scope": _scope_out(block.scope)}
    else:
        a, b = (SideOut(scope=_scope_out(side.scope), period=_dates(side.period)) for side in block.sides)
        fields |= {"measures": list(block.measures), "side_a": a, "side_b": b}
    return BlockOut(**fields)


def _dates(period: ResolvedPeriod | None) -> NamedOut | DayOut | RangeOut | None:
    if period is None:
        return None
    if period.start_day is None:
        return NamedOut(kind="named", name=NamedPeriod.ALL_TIME)
    start, end = period.start_day.isoformat(), period.end_day.isoformat()
    return DayOut(kind="day", date=start) if start == end else RangeOut(kind="range", start=start, end=end)


def _scope_out(scope: Scope) -> ScopeOut:
    return ScopeOut(kind=scope.kind, name=scope.name)


# ----------------------------------------------------------------------
# Filling a block
# ----------------------------------------------------------------------


class AnswerBlock(BaseModel):
    type: str
    title: str
    period_label: str | None = None
    compare_label: str | None = None
    report_id: str | None = None
    dish: str | None = None
    # One sentence, on a block that is the whole answer.
    caption: str | None = None
    data: dict[str, Any] | None = None
    error: str | None = None


def run_block(db: Session, block: ReadyBlock, now: datetime) -> AnswerBlock:
    """Never raises: one part that fails must not lose the others."""
    period, compare_to = block.period, block.compare_to
    if block.sides:
        (a, b) = block.sides
        period, compare_to = a.period, None if _same_days(a.period, b.period) else b.period
    answer = AnswerBlock(
        type=block.type,
        title=_title(block),
        period_label=period.label if period else None,
        compare_label=compare_to.label if compare_to else None,
        report_id=block.report,
        dish=block.dish,
    )
    try:
        answer.data, answer.caption = _RUN[block.type](db, block, now)
    except Exception:
        logger.exception("Ask could not fill a %s block", block.type)
        answer.error = "This part couldn't load."
    return answer


def headline(blocks: list[AnswerBlock]) -> str | None:
    """The first sentence of an answer with several blocks, which then have none of their own."""
    if len(blocks) < 2:
        return None
    first = next((b.caption for b in blocks if b.caption), None)
    for block in blocks:
        block.caption = None
    return first


def _title(block: ReadyBlock) -> str:
    if block.type == "report":
        return REPORTS[block.report].title
    if block.type == "trend":
        return captions.subject(block.measures[0], block.scope)
    if block.type == "compare":
        return " and ".join(_side_labels(block.sides))
    if block.type == "what_changed":
        return "What changed"
    order = {"top": "Best selling", "bottom": "Least selling"}.get(block.order, block.order.capitalize())
    title = f"{order} {'dishes' if block.by == 'dish' else 'categories'}"
    return title if block.scope == ALL else f"{title}, {captions.scope_name(block.scope)}"


def _run_report(db: Session, block: ReadyBlock, now: datetime) -> tuple[dict, str | None]:
    data = REPORTS[block.report].run(db, ReportContext(block.period, block.dish, block.limit))
    label = block.period.label if block.period else None
    return data, captions.caption_for(block.report, data, label, block.dish)


def _run_trend(db: Session, block: ReadyBlock, now: datetime) -> tuple[dict, str]:
    (measure,), scope, period, earlier = block.measures, block.scope, block.period, block.compare_to
    if period.is_single_day and (earlier is None or earlier.is_single_day):
        size = "part"
        buckets = metrics.by_part(db, period, scope)
        before = metrics.by_part(db, earlier, scope) if earlier else []
    else:
        days = metrics.by_day(db, period, scope)
        days_before = metrics.by_day(db, earlier, scope) if earlier else []
        longest = max(len(days), len(days_before))
        size = "day" if longest <= 35 else "week" if longest <= 26 * 7 else "month"
        buckets = metrics.bucketed(days, size)
        before = _in_step(buckets, days, days_before, size)

    total = metrics.totals(db, period, scope)
    total_before = metrics.totals(db, earlier, scope) if earlier else None
    value = total.value(measure)
    peak = max(buckets, key=lambda b: b.totals.value(measure), default=None)
    low = min(buckets, key=lambda b: b.totals.value(measure), default=None)

    def figure(bucket: Bucket | Group) -> str:
        return captions.amount(measure, bucket.totals.value(measure))

    if earlier:
        caption = captions.two_periods(measure, scope, value, total_before.value(measure), period, earlier)
    else:
        caption = captions.one_period(measure, scope, value, period)
        if value and len(buckets) > 1 and size != "part":
            caption += captions.highest(size, peak.start, figure(peak))

    summary = f"{captions.subject(measure, scope)} by {'time of day' if size == 'part' else size}."
    if peak:
        summary += f" Highest: {_point_label(size, peak)}, {figure(peak)}. Lowest: {_point_label(size, low)}, {figure(low)}."
    return {
        "measure": measure,
        "unit": _unit(measure),
        "basis": _basis([measure], scope == ALL),
        "bucket": size,
        "summary": summary,
        "points": [_point(block, size, buckets, before, n) for n in range(max(len(buckets), len(before)))],
        "total": value,
        "previous_total": total_before.value(measure) if earlier else None,
        "change_pct": _row(measure, value, total_before.value(measure))["change_pct"] if earlier else None,
        # Sales are orders times the average order, so either can explain a change.
        "adds_up": {"now": _adds_up(total), "before": _adds_up(total_before)}
        if earlier and measure is Measure.SALES and scope == ALL
        else None,
        "notes": _notes(db, now, period, earlier, not earlier or total_before.orders > 0, scope == ALL),
    }, caption


def _in_step(buckets: list[Bucket], days: list[Bucket], before: list[Bucket], size: str) -> list[Bucket]:
    """The earlier days in buckets that match, so a part week is set against as many days."""
    whole_months = size == "month" and days and before and days[0].start.day == before[0].start.day == 1
    if size == "day" or whole_months or not buckets:
        return metrics.bucketed(before, size)
    starts = [(b.start - days[0].start).days for b in buckets] + [len(days)]
    return metrics.chunked(before, [end - start for start, end in pairwise(starts)])


def _point(block: ReadyBlock, size: str, buckets: list, before: list, n: int) -> dict:
    measure = block.measures[0]
    # Null where one side has run out of days: that is not the same as no sales.
    this = buckets[n] if n < len(buckets) else None
    that = before[n] if n < len(before) else None
    return {
        "date": _starts_on(this, block.period),
        "label": _point_label(size, this or that),
        "value": this.totals.value(measure) if this else None,
        "previous": that.totals.value(measure) if that else None,
        "previous_date": _starts_on(that, block.compare_to),
    }


def _starts_on(bucket: Bucket | Group | None, period: ResolvedPeriod) -> str | None:
    if bucket is None:
        return None
    return (bucket.start if isinstance(bucket, Bucket) else period.start_day).isoformat()


def _point_label(size: str, bucket: Bucket | Group) -> str:
    if size == "part":
        return bucket.name
    return f"{bucket.start:{ {'day': '%a %-d %b', 'week': 'Week of %-d %b', 'month': '%b %Y'}[size] }}"


def _adds_up(total: Totals) -> dict:
    return {m.value: total.value(m) for m in (Measure.ORDERS, Measure.AVERAGE_ORDER, Measure.SALES)}


def _run_compare(db: Session, block: ReadyBlock, now: datetime) -> tuple[dict, str]:
    a, b = block.sides
    # The whole cafe includes GST and part of the menu can't, so mixed sides both go without.
    whole = a.scope == b.scope == ALL
    read = metrics.totals if whole else metrics.item_totals
    total_a, total_b = read(db, a.period, a.scope), read(db, b.period, b.scope)
    measure = block.measures[0]
    first, second = total_a.value(measure), total_b.value(measure)
    if a.scope == b.scope:
        caption = captions.two_periods(measure, a.scope, first, second, a.period, b.period)
    else:
        caption = captions.two_scopes(measure, (a.scope, a.period, first), (b.scope, b.period, second), now.astimezone(IST).date())

    different_days = not _same_days(a.period, b.period)
    comparable = a.scope != b.scope or total_b.orders > 0
    return {
        "sides": _side_labels(block.sides),
        "basis": _basis(block.measures, whole),
        "rows": [_row(m, total_a.value(m), total_b.value(m)) for m in block.measures],
        "per_day": _per_day(db, block, total_a, total_b) if different_days else None,
        "notes": _notes(db, now, a.period, b.period if different_days else None, comparable, whole),
    }, caption


def _side_labels(sides: tuple[Side, Side]) -> list[str]:
    a, b = sides
    days = [side.period.label.split(",")[0] for side in sides]
    if a.scope == b.scope:
        return days
    names = [captions.scope_name(side.scope) for side in sides]
    if _same_days(a.period, b.period):
        return names
    return [f"{name}, {when}" for name, when in zip(names, days, strict=True)]


def _row(measure: Measure, a: float, b: float) -> dict:
    return {
        "measure": measure,
        "unit": _unit(measure),
        "a": a,
        "b": b,
        "change": round(a - b, 2),
        # Against nothing, or down to nothing, a percentage says less than the figures.
        "change_pct": round((a - b) / b * 100, 2) if a and b else None,
    }


def _per_day(db: Session, block: ReadyBlock, *totals: Totals) -> list[dict] | None:
    """Averages for stretches of different lengths, over the days the cafe traded, not the days a dish sold."""
    days = [metrics.by_day(db, side.period) for side in block.sides]
    traded = [metrics.trading_days(d) for d in days]
    if len(days[0]) == len(days[1]) or not all(traded):
        return None
    return [
        _row(m, *(round(t.value(m) / n, 2 if _unit(m) == "rupees" else 1) for t, n in zip(totals, traded, strict=True)))
        for m in block.measures
        if m is not Measure.AVERAGE_ORDER
    ] or None


def _run_ranking(db: Session, block: ReadyBlock, now: datetime) -> tuple[dict, str]:
    read = metrics.by_dish if block.by == "dish" else metrics.by_category
    key = Measure.QUANTITY if block.by == "dish" else Measure.SALES
    sold = _by_name(read(db, block.period, block.scope))
    before = _by_name(read(db, block.compare_to, block.scope)) if block.compare_to else {}
    left_out: list[str] = []

    def change(name: str) -> float:
        return sold.get(name, Totals()).value(key) - before.get(name, Totals()).value(key)

    if block.order == "top":
        names = sorted(sold, key=lambda name: -sold[name].value(key))  # ties stay best sales first
    elif block.order in ("bottom", "unsold"):
        menu = metrics.on_menu(db, block.by, block.scope)
        unsold = sorted(menu - sold.keys())
        if block.order == "unsold":
            names = unsold
        else:
            names = sorted(sold.keys() & menu, key=lambda name: (sold[name].value(key), name))
            left_out = captions.left_out(block.by, len(unsold), len(sold.keys() - menu))
    else:
        way = 1 if block.order == "rising" else -1
        moved = [name for name in sold.keys() | before.keys() if change(name) * way > 0]
        names = sorted(moved, key=lambda name: (-change(name) * way, name))

    rows = []
    # None of the unsold sold less than another, so the list isn't cut short.
    for name in names[: MAX_LIMIT if block.order == "unsold" else block.limit]:
        this, that = sold.get(name, Totals()), before.get(name, Totals())
        rows.append(
            {
                "name": name,
                "quantity": this.quantity,
                "sales": this.value(Measure.SALES),
                "orders": this.orders,
                "previous_quantity": that.quantity if block.compare_to else None,
                "previous_sales": that.value(Measure.SALES) if block.compare_to else None,
            }
        )
    data = {
        "by": block.by,
        "order": block.order,
        "basis": "before GST",
        "rows": rows,
        "notes": [*left_out, *_notes(db, now, block.period, block.compare_to, bool(before), whole=block.scope == ALL)],
    }
    return data, captions.ranking(block.by, block.order, rows, len(names), block.period)


def _run_what_changed(db: Session, block: ReadyBlock, now: datetime) -> tuple[dict, None]:
    # Never the headline: a chart or a comparison always comes first.
    return what_changed(db, block.period, block.compare_to, block.scope), None


_RUN = {
    "report": _run_report,
    "trend": _run_trend,
    "compare": _run_compare,
    "ranking": _run_ranking,
    "what_changed": _run_what_changed,
}


def _by_name(groups: list[Group]) -> dict[str, Totals]:
    return {group.name: group.totals for group in groups}


def _unit(measure: Measure) -> str:
    return "rupees" if measure in (Measure.SALES, Measure.AVERAGE_ORDER) else "count"


def _basis(measures, whole: bool) -> str | None:
    if all(_unit(m) == "count" for m in measures):
        return None
    return "incl GST" if whole else "before GST"


def _same_days(a: ResolvedPeriod, b: ResolvedPeriod) -> bool:
    return (a.start_day, a.end_day) == (b.start_day, b.end_day)


def _notes(
    db: Session, now: datetime, period: ResolvedPeriod, earlier: ResolvedPeriod | None, comparable: bool, whole: bool
) -> list[str]:
    """What an owner should know before trusting the figures."""
    notes = []
    if earlier and not (_ends_before(period, earlier) or _ends_before(earlier, period)):
        notes.append("These periods overlap")
    starts = [p.start_day for p in (period, earlier) if p and p.start_day]
    first = metrics.first_order_day(db)
    if first and starts and min(starts) < first:
        notes.append(f"Records start {first:%-d %b %Y}")
    if earlier and not comparable:
        notes.append("No earlier sales to compare with")
    # A narrower scope would need to know what is on each open bill; the whole cafe is enough.
    if whole and period.end_day in (None, now.astimezone(IST).date()) and (waiting := metrics.open_orders(db, period)):
        notes.append(f"{waiting} open {'order isn' if waiting == 1 else 'orders aren'}'t counted yet")
    return notes


def _ends_before(a: ResolvedPeriod, b: ResolvedPeriod) -> bool:
    return bool(a.end_day and b.start_day and a.end_day < b.start_day)
