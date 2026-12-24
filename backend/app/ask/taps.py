"""Everything an owner can do to an answer without typing.

Each tap carries a whole plan with real dates, and each control sends the
page's plan back with one change. Both are made here and checked like a plan
from the model, so none of it needs the model.
"""

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.ask import captions, metrics
from app.ask.blocks import (
    MAX_BLOCKS,
    AnswerBlock,
    Clarify,
    PlanError,
    ReadyBlock,
    as_plan,
    check_shape,
    dated,
    prepare,
    resolved_period,
)
from app.ask.metrics import ALL, Measure, Scope
from app.ask.periods import IST, NamedPeriod, PeriodError
from app.ask.reports import REPORTS
from app.ask.router import (
    BlockOut,
    DayOut,
    MonthOut,
    NamedOut,
    PeriodOut,
    PreviousOut,
    RangeOut,
    RouterDecision,
    ScopeOut,
    SideOut,
)

_PREVIOUS = PreviousOut(kind="previous")
_ALL = ScopeOut(kind="all", name=None)
_FOUR_WEEKS = timedelta(days=28)

ShownMeasure = Literal["sales", "quantity"]
ShownComparison = Literal["previous", "four_weeks"]
ShownOrder = Literal["top", "bottom", "unsold", "rising", "falling"]


class Tap(BaseModel):
    label: str  # the title of the page it opens
    plan: RouterDecision


class Controls(BaseModel):
    """What can be changed in place. Null means that control isn't shown."""

    period: str | None = None
    scope: ScopeOut | None = None
    sides: tuple[ScopeOut, ScopeOut] | None = None
    measure: ShownMeasure | None = None
    compare_to: ShownComparison | None = None
    order: ShownOrder | None = None


class Change(BaseModel):
    period: PeriodOut | None = None
    scope: ScopeOut | None = None
    side_a: ScopeOut | None = None
    side_b: ScopeOut | None = None
    measure: ShownMeasure | None = None
    compare_to: ShownComparison | None = None
    order: ShownOrder | None = None

    @model_validator(mode="after")
    def _exactly_one(self):
        if sum(value is not None for _, value in self) != 1:
            raise ValueError("a change is exactly one thing")
        return self


def make_plan(*blocks: BlockOut) -> RouterDecision:
    return RouterDecision(action="answer", blocks=list(blocks), message=None, closest=[])


def _block(type: str, **fields) -> BlockOut:
    return BlockOut(**{**dict.fromkeys(BlockOut.model_fields), "type": type, **fields})


# ----------------------------------------------------------------------
# Titles and controls
# ----------------------------------------------------------------------


def page_title(blocks: list[ReadyBlock]) -> str:
    """What the page shows, for when the question that opened it no longer says."""
    block = blocks[0]
    if block.type == "compare":
        a, b = block.sides
        if a.scope != b.scope:
            names = [captions.scope_name(side.scope) for side in block.sides]
            if _days(a.period) != _days(b.period):
                names = [f"{name}, {captions.own_words(s.period.label)}" for name, s in zip(names, block.sides, strict=True)]
            return " or ".join(names) + "?"
        when = " and ".join(captions.own_words(side.period.label) for side in block.sides)
        return f"{_what(a.scope)}, {when}"

    if block.type == "report":
        what = block.dish or REPORTS[block.report].title
    elif block.type == "ranking":
        # Rising, falling and unsold are called what they are.
        how = {"top": "Best", "bottom": "Least sold"}.get(block.order, block.order.capitalize())
        what = f"{how} {'dishes' if block.by == 'dish' else 'categories'}"
        if block.scope != ALL:
            what += f" in {captions.scope_name(block.scope)}"
    elif block.type == "what_changed":
        what = "What changed" if block.scope == ALL else f"What changed in {captions.scope_name(block.scope)}"
    else:
        measure = block.measures[0]
        what = _what(block.scope) if measure is Measure.SALES else captions.subject(measure, block.scope)
    return f"{what}, {captions.own_words(block.period.label)}" if block.period else what


def _what(scope: Scope) -> str:
    return "All sales" if scope == ALL else captions.scope_name(scope)


def controls(blocks: list[ReadyBlock], now: datetime) -> Controls:
    found = Controls()
    versus = next((b for b in blocks if b.type == "compare" and b.sides[0].scope != b.sides[1].scope), None)
    if versus and _days(versus.sides[0].period) == _days(versus.sides[1].period):
        found.sides = tuple(_scope_out(side.scope) for side in versus.sides)

    if versus is None or found.sides:
        periods = {_days(p): p.label for b in blocks if (p := b.sides[0].period if b.sides else b.period)}
        if len(periods) == 1:  # parts about different days have no one period to change
            (found.period,) = periods.values()

    trend = next((b for b in blocks if b.type == "trend"), None)
    if versus is None:
        # A dish page lists its category too, so the first part decides.
        scoped = trend or next((b for b in blocks if b.type in ("ranking", "compare")), None)
        if scoped:
            found.scope = _scope_out(scoped.sides[0].scope if scoped.sides else scoped.scope)
        elif dish := next((b.dish for b in blocks if b.dish), None):
            found.scope = ScopeOut(kind="dish", name=dish)
    if trend:
        if trend.measures[0] in (Measure.SALES, Measure.QUANTITY):
            found.measure = trend.measures[0].value
        found.compare_to = _comparison(trend, now)
    orders = {b.order for b in blocks if b.type == "ranking"}
    if len(orders) == 1:  # best and worst together have no one order to change
        (found.order,) = orders
    return found


def _comparison(trend: ReadyBlock, now: datetime) -> ShownComparison | None:
    """Offered up to a week: four weeks before a month is no fairer than the month before."""
    period, earlier = trend.period, trend.compare_to
    if earlier is None or None in (period.start_day, earlier.start_day) or (period.end_day - period.start_day).days >= 7:
        return None
    if period.start_day - earlier.start_day == period.end_day - earlier.end_day == _FOUR_WEEKS:
        return "four_weeks"
    plan = as_plan(trend)
    usual = dated(plan.model_copy(update={"compare_to": _PREVIOUS}), now)
    return "previous" if usual.compare_to == plan.compare_to else None


def _days(period) -> tuple[date | None, date | None]:
    return period.start_day, period.end_day


def _scope_out(scope: Scope) -> ScopeOut:
    return ScopeOut(kind=scope.kind, name=scope.name)


# ----------------------------------------------------------------------
# Changing in place
# ----------------------------------------------------------------------


def apply_change(plan: RouterDecision, change: Change, now: datetime) -> RouterDecision:
    """The plan with one thing changed on every block it fits."""
    check_shape(plan.blocks)
    if change.period:
        # All time has nothing before it to have changed from.
        kept = [b for b in plan.blocks if b.type != "what_changed" or not _is_all_time(change.period)]
        blocks = [_with_period(b, change.period, now) for b in kept]
    elif change.scope:
        blocks = _with_scope(plan.blocks, change.scope)
    elif change.side_a or change.side_b:
        blocks = _with_side(plan.blocks, "side_a" if change.side_a else "side_b", change.side_a or change.side_b)
    elif change.measure:
        blocks = [_updated(b, measure=Measure(change.measure)) if b.type == "trend" else b for b in plan.blocks]
    elif change.compare_to:
        blocks = [_with_comparison(b, change.compare_to, now) for b in plan.blocks]
    else:
        # Rising and falling need something to be measured against.
        needs = _PREVIOUS if change.order in ("rising", "falling") else None
        blocks = [
            _updated(b, order=change.order, compare_to=b.compare_to or needs) if b.type == "ranking" else b
            for b in plan.blocks
        ]
    return make_plan(*blocks)


def _updated(block: BlockOut, **fields) -> BlockOut:
    return block.model_copy(update=fields)


def _with_period(block: BlockOut, period: PeriodOut, now: datetime) -> BlockOut:
    if block.type == "report":
        return block if REPORTS[block.report].period == "none" else _updated(block, period=period)
    if block.type != "compare":
        compare_to = _PREVIOUS if block.compare_to and not _is_all_time(period) else None
        return _updated(block, period=period, compare_to=compare_to)
    a, b = block.side_a, block.side_b
    if a.scope != b.scope:
        return _updated(block, side_a=_updated(a, period=period), side_b=_updated(b, period=period))
    pair = _dated(_block("trend", measure=Measure.SALES, period=period, compare_to=_PREVIOUS), now)
    return _updated(
        block, side_a=SideOut(scope=a.scope, period=pair.period), side_b=SideOut(scope=a.scope, period=pair.compare_to)
    )


def _is_all_time(period: PeriodOut) -> bool:
    return isinstance(period, NamedOut) and period.name is NamedPeriod.ALL_TIME


def _with_scope(blocks: list[BlockOut], scope: ScopeOut) -> list[BlockOut]:
    changed = []
    for block in blocks:
        if block.type == "trend":
            # Part of a bill has no average order.
            whole_only = block.measure is Measure.AVERAGE_ORDER and scope.kind != "all"
            changed.append(_updated(block, scope=scope, measure=Measure.SALES if whole_only else block.measure))
        elif block.type == "compare":
            sides = {s: _updated(getattr(block, s), scope=scope) for s in ("side_a", "side_b")}
            changed.append(_updated(block, measures=None, **sides))
        elif block.type == "what_changed" or (block.type == "ranking" and scope.kind != "dish"):
            changed.append(_updated(block, scope=scope))
        elif block.report == "dish_details" and scope.kind == "dish":
            changed.append(_updated(block, dish=scope.name))
        # The other cards cover the whole cafe, and a list of one dish says nothing.
    if changed or not blocks:
        return changed
    first = blocks[0]
    return [_block("trend", measure=Measure.SALES, scope=scope, period=first.period, compare_to=first.compare_to or _PREVIOUS)]


def _with_side(blocks: list[BlockOut], name: str, scope: ScopeOut) -> list[BlockOut]:
    old = next((getattr(b, name).scope for b in blocks if b.type == "compare"), None)
    return [
        _updated(b, **{name: _updated(getattr(b, name), scope=scope)})
        if b.type == "compare"
        else _updated(b, scope=scope)
        if b.scope is not None and b.scope == old
        else b
        for b in blocks
    ]


def _with_comparison(block: BlockOut, to: ShownComparison, now: datetime) -> BlockOut:
    if block.type not in ("trend", "ranking", "what_changed"):
        return block
    if to == "previous":
        return _updated(block, compare_to=_PREVIOUS)
    period = _dated(block, now).period
    if isinstance(period, NamedOut):
        raise Clarify("There is nothing earlier than all time to compare with")
    start, end = (period.date, period.date) if isinstance(period, DayOut) else (period.start, period.end)
    return _updated(block, compare_to=_between(date.fromisoformat(start) - _FOUR_WEEKS, date.fromisoformat(end) - _FOUR_WEEKS))


def _dated(block: BlockOut, now: datetime) -> BlockOut:
    try:
        return dated(block, now)
    except ValidationError as error:
        raise Clarify("That isn't a real date. Which day or month would you like?") from error
    except PeriodError as error:
        raise Clarify(str(error)) from error


def _between(start: date, end: date) -> DayOut | RangeOut:
    if start == end:
        return DayOut(kind="day", date=start.isoformat())
    return RangeOut(kind="range", start=start.isoformat(), end=end.isoformat())


# ----------------------------------------------------------------------
# What a page adds to the plan, and what each part opens
# ----------------------------------------------------------------------


def add_other_half(db: Session, blocks: list[ReadyBlock]) -> list[ReadyBlock]:
    """A sales chart gets the dishes behind it (the rest of its category, for one dish), and a list gets its chart.

    What changed makes little sense before how much, so it gets the chart first.
    """
    at = next((i for i, b in enumerate(blocks) if b.type == "what_changed"), None)
    if at is not None and len(blocks) < MAX_BLOCKS and not any(b.type in ("trend", "compare") for b in blocks):
        chart = replace(blocks[at], type="trend", measures=(Measure.SALES,))
        blocks = [*blocks[:at], chart, *blocks[at:]]
    if len(blocks) == 1 and blocks[0].type == "ranking":
        (listed,) = blocks
        chart = ReadyBlock(
            "trend",
            measures=(Measure.SALES,),
            scope=listed.scope,
            period=listed.period,
            compare_to=listed.compare_to,
        )
        return [listed, chart]
    trends = [b for b in blocks if b.type == "trend" and b.measures[0] is Measure.SALES]
    if len(trends) != 1 or len(blocks) >= MAX_BLOCKS or any(b.type == "ranking" for b in blocks):
        return blocks
    (trend,) = trends
    scope = trend.scope
    if scope.kind == "dish":
        scope = Scope("category", metrics.category_of(db, scope.name))
    return [*blocks, ReadyBlock("ranking", by="dish", order="top", scope=scope, period=trend.period, compare_to=trend.compare_to)]


def add_taps(block: ReadyBlock, answer: AnswerBlock, now: datetime) -> None:
    if answer.data is None:
        return
    if block.type == "trend":
        for point in answer.data["points"]:
            point["tap"] = _open_dates(block, answer.data["bucket"], point["date"], now)
    elif block.type == "ranking":
        for row in answer.data["rows"]:
            plan = as_plan(block)
            compare_to = plan.compare_to or (_PREVIOUS if block.period.start_day else None)
            row["tap"] = _tap(ScopeOut(kind=block.by, name=row["name"]), plan.period, compare_to, now)
    elif block.type == "what_changed":
        for line in answer.data["lines"]:
            line["tap"] = _open_line(block, line, now)


def _open_line(block: ReadyBlock, line: dict, now: datetime) -> dict | None:
    if line["kind"] in ("dish", "category"):
        plan = as_plan(block)
        return _tap(ScopeOut(kind=line["kind"], name=line["name"]), plan.period, plan.compare_to, now)
    if line["date"] is None:
        return None
    this, earlier = (DayOut(kind="day", date=line[key]) for key in ("date", "previous_date"))
    return _tap(_scope_out(block.scope), this, earlier, now)


def _open_dates(block: ReadyBlock, size: str, first: str | None, now: datetime) -> dict | None:
    if first is None or size == "part":
        return None
    scope, start = _scope_out(block.scope), date.fromisoformat(first)
    if size == "day":
        return _tap(scope, _between(start, start), _PREVIOUS, now)
    last = block.period.end_day or now.astimezone(IST).date()
    if size == "week":
        end = min(start + timedelta(days=6 - start.weekday()), last)
        week = timedelta(days=7)
        # A part week is set against the same weekdays, as it is on the chart.
        return _tap(scope, _between(start, end), _between(start - week, end - week), now)
    next_month = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
    end = min(next_month - timedelta(days=1), last)
    whole = start.day == 1 and end in (next_month - timedelta(days=1), now.astimezone(IST).date())
    period = MonthOut(kind="month", year=start.year, month=start.month) if whole else _between(start, end)
    return _tap(scope, period, _PREVIOUS, now)


def _tap(scope: ScopeOut, period, compare_to, now: datetime) -> dict:
    """A sales chart. Its dish list is added when it opens, like any other."""
    block = dated(_block("trend", measure=Measure.SALES, scope=scope, period=period, compare_to=compare_to), now)
    return Tap(label=_label(block, now), plan=make_plan(block)).model_dump(mode="json")


def _label(block: BlockOut, now: datetime) -> str:
    scope = Scope(block.scope.kind, block.scope.name)
    return f"{_what(scope)}, {captions.own_words(resolved_period(block.period, now).label)}"


# ----------------------------------------------------------------------
# When there is no answer
# ----------------------------------------------------------------------


def suggestions(db: Session, closest: list[BlockOut], now: datetime) -> list[Tap]:
    """The nearest things Ask can show, or three that always work."""
    taps = []
    for block in closest[:3]:
        try:
            ready = prepare(db, [block], now)
        except (PlanError, Clarify):
            continue
        taps.append(Tap(label=page_title(ready), plan=make_plan(*map(as_plan, ready))))
    if taps:
        return taps

    def named(name: NamedPeriod) -> NamedOut:
        return NamedOut(kind="named", name=name)

    this_week, last_week = (SideOut(scope=_ALL, period=named(n)) for n in (NamedPeriod.THIS_WEEK, NamedPeriod.LAST_WEEK))
    standard = {
        "Sales today": _block("trend", measure=Measure.SALES, period=named(NamedPeriod.TODAY), compare_to=_PREVIOUS),
        "Best sellers this month": _block("ranking", by="dish", order="top", period=named(NamedPeriod.THIS_MONTH)),
        "Compare this week with last week": _block("compare", side_a=this_week, side_b=last_week),
    }
    return [Tap(label=label, plan=make_plan(*map(as_plan, prepare(db, [b], now)))) for label, b in standard.items()]
