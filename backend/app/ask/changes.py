"""What changed between two periods: where and when, never why.

Everything here is item sales before GST, so a dish, a day and the whole cafe
can be set against each other. Records can show that Tuesday was down, not the
reason, so no sentence offers one.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.ask import metrics
from app.ask.captions import SAME_BELOW, rupees
from app.ask.metrics import ALL, Scope, Slice
from app.ask.periods import ResolvedPeriod, today_ist

# A part of the change worth naming is at least this much of it...
MOVER_SHARE = 0.20
# ...and moved this many times as fast as everything else, or the biggest dish
# and the busiest hours would be named every time.
STANDS_OUT = 1.5
# Past this, the longer side sells more just by being longer.
MAX_LENGTH_RATIO = 1.25
MAX_MOVERS = 3

_SENTENCES = {
    "no_earlier": "There are no earlier sales to compare with.",
    "no_sales": "There are no sales here to break down.",
    "uneven": "One side has many more days than the other, so the change can't be broken down.",
    "flat": "Only a small change, and nothing stands out.",
    "spread": "The change was spread evenly, and nothing stood out.",
    "changed": None,
}


@dataclass(frozen=True)
class _Mover:
    kind: str
    name: str
    change: float  # paise
    text: str
    day: date | None = None
    previous_day: date | None = None


def what_changed(db: Session, period: ResolvedPeriod, earlier: ResolvedPeriod, scope: Scope = ALL) -> dict[str, Any]:
    now, before = metrics.item_totals(db, period, scope), metrics.item_totals(db, earlier, scope)
    change = now.sales_paise - before.sales_paise

    def result(verdict: str, lines: Sequence[dict] = (), notes: Sequence[str] = ()) -> dict[str, Any]:
        both = now.sales_paise and before.sales_paise
        return {
            "verdict": verdict,
            "sentence": _SENTENCES[verdict],
            "change_rupees": _in_rupees(change),
            "change_pct": round(change / before.sales_paise * 100, 2) if both else None,
            "lines": list(lines),
            "notes": list(notes),
            "basis": "before GST",
        }

    if not before.sales_paise:
        return result("no_earlier")
    if not now.sales_paise:
        return result("no_sales")
    first = metrics.first_order_day(db)
    days, days_before = _days(period, first), _days(earlier, first)
    if max(len(days), len(days_before)) > MAX_LENGTH_RATIO * min(len(days), len(days_before)):
        return result("uneven")
    if abs(change) / before.sales_paise < SAME_BELOW:
        return result("flat")

    movers = _movers(
        metrics.slices(db, period, scope),
        metrics.slices(db, earlier, scope),
        *_fair_days(period, days, earlier, days_before),
        change,
    )
    lines = [_line(m.kind, m.text, m) for m in movers]
    # An order with one dish in it says nothing about the size of the bill.
    if scope == ALL:
        parts = split_change(before.sales_paise, before.orders, now.sales_paise, now.orders)
        lines.insert(0, _line("orders", orders_line(*parts)))
        cancelled = metrics.cancelled_paise(db, period) - metrics.cancelled_paise(db, earlier)
        if change < 0 and cancelled >= MOVER_SHARE * -change:
            lines.append(_line("cancelled", f"Cancelled orders also went up, by {rupees(cancelled / 100)}"))

    notes = []
    if len({m.kind for m in movers}) > 1:
        notes.append("These overlap, so they don't add up to the total")
    if len(days) != len(days_before):
        notes.append(f"{len(days)} days against {len(days_before)}")
    return result("changed" if movers else "spread", lines, notes)


def split_change(s0: float, n0: int, s1: float, n1: int) -> tuple[float, float]:
    """How much of a change came from the number of orders, and how much from their size."""
    average = s0 / n0
    return (n1 - n0) * average, s1 - n1 * average


def orders_line(orders: float, size: float) -> str:
    change = orders + size
    fell = change < 0
    fewer, more = ("fewer", "more") if fell else ("more", "fewer")
    smaller, bigger = ("smaller", "bigger") if fell else ("bigger", "smaller")
    by_orders = orders / change
    if by_orders >= 4 / 3:
        return f"{fewer.capitalize()} orders, though each was {bigger}"
    if by_orders >= 2 / 3:
        return f"Mostly {fewer} orders, not {smaller} ones"
    if by_orders > 1 / 3:
        return f"{fewer.capitalize()} orders, and {smaller} ones too"
    if by_orders > -1 / 3:
        return f"Mostly {smaller} orders, not {fewer}"
    return f"{smaller.capitalize()} orders, though there were {more}"


# ----------------------------------------------------------------------
# Where the change happened
# ----------------------------------------------------------------------


def _movers(now: list[Slice], before: list[Slice], days: list[date], days_before: list[date], change: int) -> list[_Mover]:
    """The kinds of thing that moved most, at most three. Two weekdays are one kind."""
    verb = "fell" if change < 0 else "rose"
    total = sum(s.sales_paise for s in before)

    def stands_out(moved: float, was: float) -> bool:
        share, usual = moved / change, was / total
        return share >= MOVER_SHARE and share * (1 - usual) > STANDS_OUT * usual * (1 - share)

    def most(kind: str, key: Callable[[Slice], str], any_of: str = "") -> _Mover | None:
        this, that = _added(now, key), _added(before, key)
        moved = {name: this[name] - that[name] for name in sorted(this.keys() | that.keys())}
        ranked = sorted(moved, key=lambda name: moved[name] / change, reverse=True)
        name = next((n for n in ranked if stands_out(moved[n], that[n])), None)
        if name is None:
            return None
        how = f"the most of any {any_of}" if name == ranked[0] else "faster than the rest"
        return _Mover(kind, name, moved[name], f"{name} {verb} {how}")

    dish = most("dish", lambda s: s.dish, "dish")
    category = most("category", lambda s: s.category, "category")
    if dish and category:
        inside = {s.category for s in (*now, *before) if s.dish == dish.name}
        if category.name in inside and dish.change / category.change >= 0.5:
            category = None

    # Nearly everything is eaten in, so only parcels are worth naming.
    parcel = most("parcel", lambda s: "Parcel" if s.parcel else "Dine-in")
    if parcel and parcel.name == "Parcel":
        dine_in = change - parcel.change
        if dine_in * change <= 0:
            how = "and dine-in didn't"
        else:
            how = "more than dine-in" if abs(parcel.change) > abs(dine_in) else "faster than dine-in"
        parcel = replace(parcel, text=f"Parcel sales {verb} {how}")
    else:
        parcel = None

    kinds = [
        _weekdays(now, before, days, days_before, stands_out, change),
        [dish],
        [category],
        [most("time", lambda s: s.part, "time of day")],
        [parcel],
    ]
    found = [[m for m in kind if m] for kind in kinds]
    biggest = sorted(filter(None, found), key=lambda kind: -abs(kind[0].change))[:MAX_MOVERS]
    return sorted((m for kind in biggest for m in kind), key=lambda m: -abs(m.change))


def _weekdays(now, before, days, days_before, stands_out, change) -> list[_Mover]:
    """Up to two, by the average for each, so a fifth Saturday isn't a better Saturday."""
    if min(len(days), len(days_before)) < 7:
        return []
    this, that = _added(now, lambda s: s.day), _added(before, lambda s: s.day)
    found = []
    for weekday in range(7):
        on, on_before = ([d for d in some if d.weekday() == weekday] for some in (days, days_before))
        if not on or not on_before:
            continue
        was = sum(that[d] for d in on_before)
        moved = sum(this[d] for d in on) - was / len(on_before) * len(on)
        if stands_out(moved, was):
            one = len(on) == len(on_before) == 1  # else the change is against an average
            found.append(
                _Mover(
                    "weekday",
                    f"{on[0]:%A}",
                    moved,
                    f"{on[0]:%A %-d %b}" if one else f"{on[0]:%A}s",
                    on[0] if one else None,
                    on_before[0] if one else None,
                )
            )
    return sorted(found, key=lambda m: -abs(m.change))[:2]


def _days(period: ResolvedPeriod, first: date) -> list[date]:
    """The days there are records for."""
    start, end = max(period.start_day or first, first), period.end_day or today_ist()
    return [start + timedelta(days=n) for n in range((end - start).days + 1)]


def _fair_days(a: ResolvedPeriod, days: list[date], b: ResolvedPeriod, days_before: list[date]):
    """Without a last day that stopped partway, unless both did on the same weekday."""
    cut = a.until_utc or b.until_utc
    part_a, part_b = (bool(cut) or p.end_day in (None, today_ist()) for p in (a, b))
    if part_a and part_b and days[-1].weekday() == days_before[-1].weekday():
        return days, days_before
    return days[:-1] if part_a else days, days_before[:-1] if part_b else days_before


def _added(slices: list[Slice], key: Callable[[Slice], Any]) -> Counter:
    sums = Counter()
    for piece in slices:
        sums[key(piece)] += piece.sales_paise
    return sums


def _in_rupees(paise: float) -> float:
    return round(paise / 100, 2)


def _line(kind: str, text: str, mover: _Mover | None = None) -> dict[str, Any]:
    return {
        "kind": kind,
        "text": text,
        "name": mover.name if mover else None,
        "change_rupees": _in_rupees(mover.change) if mover else None,
        "date": mover.day.isoformat() if mover and mover.day else None,
        "previous_date": mover.previous_day.isoformat() if mover and mover.previous_day else None,
    }
