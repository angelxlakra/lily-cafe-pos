"""One-sentence captions for each report and block, written by code from its own numbers.

The caption is the "answer" an owner reads before the card. Every figure in
it is copied from the computed report data — nothing here derives a number
the report did not already contain — so it can never disagree with the card
beneath it.
"""

import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ask.metrics import Measure, Scope
from app.ask.periods import ResolvedPeriod

Data = dict[str, Any]


def caption_for(report_id: str, data: Data, period_label: str | None, dish: str | None) -> str | None:
    writer = _WRITERS.get(report_id)
    if writer is None:
        return None
    try:
        return writer(data, period_label or "", dish)
    except (KeyError, TypeError, IndexError, ZeroDivisionError):
        # A caption is a nicety; the card still shows. Never fail the answer.
        return None


# ----------------------------------------------------------------------
# Formatting
# ----------------------------------------------------------------------


def rupees(value: Any) -> str:
    if value is None:
        return "—"
    return "₹" + _indian_grouping(_round_half_away(float(value)))


def _round_half_away(value: float) -> int:
    """Round like the browser's Intl.NumberFormat (half away from zero).

    Python's round() is half-to-even: 7654.5 → 7654, while the card beneath
    the caption shows 7,655. The two must never disagree.
    """
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _indian_grouping(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    digits = str(abs(amount))
    if len(digits) <= 3:
        return sign + digits
    head, tail = digits[:-3], digits[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def count(value: Any, noun: str) -> str:
    n = int(value or 0)
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def pct(value: Any) -> str:
    return f"{_round_half_away(float(value or 0))}%"


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a %-d %b}"


def during(period_label: str) -> str:
    """The period as a natural phrase to append to a sentence.

    The card shows the exact dates, so this drops them for named periods:
    "Last week, 7–13 Sep 2026" → " last week"; "September so far, 1–20 Sep
    2026" → " so far in September"; "August 2026" → " in August 2026".
    """
    if not period_label or period_label == "All time":
        return ""
    head = period_label.split(",")[0].strip()
    lowered = head[:1].lower() + head[1:]
    if head.startswith(("Today", "Yesterday", "This week", "Last week", "This month", "Last month")):
        return f" {lowered}"
    if head.startswith("Last ") and head.endswith(" days"):
        return f" in the {lowered}"
    if head.endswith(" so far"):
        return f" so far in {head[: -len(' so far')]}"
    if days := re.fullmatch(r"(\d+)–(\d+ \w+ \d+)", head):
        return f" between {days[1]} and {days[2]}"
    if " – " in head:
        a, b = head.split(" – ", 1)
        return f" between {a} and {b}"
    if head[:3] in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
        return f" on {head}"
    return f" in {head}"


# ----------------------------------------------------------------------
# Writers
# ----------------------------------------------------------------------


def _sales(d: Data, p: str, _: str | None) -> str:
    if not d.get("total_orders"):
        return f"No paid orders{during(p)}."
    methods = d.get("revenue_by_payment_method") or {}
    top = max(methods, key=methods.get) if methods else None
    top_note = f", mostly {_method(top)}" if top and methods[top] > 0 else ""
    return (
        f"{rupees(d['total_revenue_rupees'])} from {count(d['total_orders'], 'paid order')}{during(p)}"
        f" — {rupees(d['average_order_value_rupees'])} per order{top_note}."
    )


def _method(key: str, capital: bool = False) -> str:
    if key == "upi":
        return "UPI"
    name = {"cash": "cash", "card": "card"}.get(key, key)
    return name.capitalize() if capital else name


def _top_items(d: Data, p: str, _: str | None) -> str:
    items = d.get("top_products") or []
    if not items:
        return f"Nothing was sold{during(p)}."
    first = items[0]
    line = f"{first['name']} sold best{during(p)}: {count(first['quantity_sold'], 'portion')} for {rupees(first['revenue_rupees'])}"
    if len(items) > 1:
        line += f", ahead of {items[1]['name']} ({count(items[1]['quantity_sold'], 'portion')})"
    return line + "."


def _dish(d: Data, p: str, dish: str | None) -> str:
    if d.get("error"):
        return str(d["error"])
    perf = d.get("performance") or {}
    name = d.get("item_name") or dish or "This dish"
    if not perf.get("quantity_sold"):
        return f"{name} did not sell{during(p)}."
    return (
        f"{name} sold {count(perf['quantity_sold'], 'portion')} across {count(perf['order_count'], 'order')}{during(p)}"
        f", bringing in {rupees(perf['revenue_rupees'])} at {rupees(d.get('current_price_rupees'))} each."
    )


def _best_days(d: Data, p: str, _: str | None) -> str:
    best, worst = d.get("best_day"), d.get("worst_day")
    if not best:
        return f"No sales{during(p)}."
    line = f"Best day{during(p)} was {day(best['date'])} at {rupees(best['revenue_rupees'])}"
    if worst and worst["date"] != best["date"]:
        line += f"; the quietest was {day(worst['date'])} at {rupees(worst['revenue_rupees'])}"
    return line + f". Average {rupees(d['average_daily_revenue_rupees'])} a day over {count(d['trading_days'], 'trading day')}."


def _categories(d: Data, p: str, _: str | None) -> str:
    cats = d.get("categories") or []
    if not cats:
        return f"No sales{during(p)}."
    top = cats[0]
    line = f"{top['name']} led{during(p)} with {rupees(top['revenue_rupees'])}, {pct(top['revenue_percentage'])} of revenue"
    if len(cats) > 1:
        line += f"; {cats[1]['name']} was next at {pct(cats[1]['revenue_percentage'])}"
    return line + "."


def _orders(d: Data, p: str, _: str | None) -> str:
    total = d.get("total_orders") or 0
    if not total:
        return f"No orders{during(p)}."
    line = f"{count(total, 'order')}{during(p)}: {int(d.get('completed_orders') or 0):,} paid"
    if d.get("active_orders"):
        line += f", {count(d['active_orders'], 'still open')}"
    return line + f". {rupees(d['average_order_value_rupees'])} per paid order."


def _peak_hours(d: Data, p: str, _: str | None) -> str:
    peak = d.get("peak_hours") or []
    if not peak:
        return f"No orders{during(p)}."
    busiest = peak[0]
    line = f"Busiest at {busiest['hour_label']}{during(p)}, with {count(busiest['order_count'], 'order')}"
    if len(peak) > 1:
        line += f", then {peak[1]['hour_label']}"
    slow = d.get("slowest_hours") or []
    if slow:
        line += f". Quietest at {slow[0]['hour_label']}"
    return line + "."


def _payments(d: Data, p: str, _: str | None) -> str:
    methods = d.get("payment_methods") or {}
    live = {k: v for k, v in methods.items() if (v.get("total_amount_rupees") or 0) > 0}
    if not live:
        return f"No payments{during(p)}."
    ranked = sorted(live.items(), key=lambda kv: kv[1]["total_amount_rupees"], reverse=True)
    top_key, top = ranked[0]
    line = f"{_method(top_key, capital=True)} covered {pct(top['percentage_revenue'])} of {rupees(d['total_revenue_rupees'])}{during(p)}"
    if len(ranked) > 1:
        line += f", {_method(ranked[1][0])} {pct(ranked[1][1]['percentage_revenue'])}"
    return line + "."


def _cancellations(d: Data, p: str, _: str | None) -> str:
    n = d.get("total_canceled_orders") or 0
    if not n:
        return f"No cancellations{during(p)}."
    return (
        f"{count(n, 'order')} cancelled{during(p)} — {pct(d['cancellation_rate'])} of orders, "
        f"{rupees(d['canceled_revenue_lost_rupees'])} of revenue lost."
    )


def _pair(a_key: str, a_label: str, b_key: str, b_label: str) -> Callable[[Data, str, str | None], str]:
    def write(d: Data, p: str, _: str | None) -> str:
        a, b = d.get(a_key) or {}, d.get(b_key) or {}
        a_rev, b_rev = a.get("revenue_rupees") or 0, b.get("revenue_rupees") or 0
        if not a_rev and not b_rev:
            return f"No sales{during(p)}."
        (lead, lead_label), (other, other_label) = (
            ((a, a_label), (b, b_label)) if a_rev >= b_rev else ((b, b_label), (a, a_label))
        )
        return (
            f"{lead_label} brought {pct(lead['revenue_percentage'])} of sales before GST{during(p)} "
            f"({rupees(lead['revenue_rupees'])}); {other_label.lower()} {pct(other['revenue_percentage'])}."
        )

    return write


def _tables(d: Data, p: str, _: str | None) -> str:
    tables = d.get("tables") or []
    if not tables:
        return f"No table orders{during(p)}."
    return (
        f"Table {d['highest_revenue_table']} earned the most{during(p)}; table {d['busiest_table']} had the most orders. "
        f"{count(d['total_tables_used'], 'table')} used, averaging {rupees(d['avg_revenue_per_table_rupees'])} each."
    )


def _gst(d: Data, p: str, _: str | None) -> str:
    if not d.get("total_revenue_rupees"):
        return f"No sales{during(p)}."
    return (
        f"{rupees(d['gst_amount_rupees'])} GST collected{during(p)} on {rupees(d['total_revenue_rupees'])} "
        f"— {rupees(d['revenue_before_gst_rupees'])} before tax."
    )


def _financial(d: Data, p: str, _: str | None) -> str:
    rev, profit = d.get("revenue") or {}, d.get("estimated_profit") or {}
    if not rev.get("gross_revenue_rupees"):
        return f"No sales{during(p)}."
    costs = (d.get("costs") or {}).get("inventory_purchases_rupees") or 0
    return (
        f"{rupees(rev['gross_revenue_rupees'])} gross{during(p)}, {rupees(rev['net_revenue_rupees'])} after GST. "
        f"Stock purchases {rupees(costs)}, leaving an estimated {rupees(profit['gross_profit_rupees'])} "
        f"({pct(profit['gross_margin_percentage'])} margin)."
    )


def _inventory(d: Data, _: str, __: str | None) -> str:
    low = d.get("low_stock_items") or []
    total = rupees(d.get("total_inventory_value_rupees"))
    if not low:
        return f"Nothing is below its reorder level. Stock on hand is worth {total}."
    names = ", ".join(item["name"] for item in low[:3])
    more = f" and {len(low) - 3} more" if len(low) > 3 else ""
    return f"{count(len(low), 'item')} below reorder level: {names}{more}. Stock on hand is worth {total}."


def _inventory_usage(d: Data, p: str, _: str | None) -> str:
    top = d.get("top_consumed_items") or []
    if not top:
        return f"No stock usage recorded{during(p)}."
    first = top[0]
    line = f"{first['item_name']} was used most{during(p)} ({first['total_usage']:g} {first['unit']})"
    line += f". Purchases {rupees(d['total_purchases_value_rupees'])}, usage {rupees(d['total_usage_value_rupees'])}"
    waste = d.get("waste_adjustments_value_rupees") or 0
    if waste:
        line += f", waste {rupees(waste)}"
    return line + "."


def _cash(d: Data, p: str, _: str | None) -> str:
    if d.get("error"):
        return f"No cash counter was recorded{during(p)}."
    variance = d.get("variance_rupees")
    line = f"Opened at {rupees(d['opening_balance_rupees'])}, {rupees(d['cash_received_today_rupees'])} taken in cash"
    if d.get("closing_balance_rupees") is None:
        return line + ". Not closed yet."
    if not variance:
        return line + f", closed at {rupees(d['closing_balance_rupees'])} — balanced exactly."
    word = "over" if variance > 0 else "short"
    return line + f", closed {rupees(abs(variance))} {word} of the expected {rupees(d['expected_closing_rupees'])}."


def _summary(d: Data, p: str, _: str | None) -> str:
    sales = d.get("sales") or {}
    if not sales.get("total_orders"):
        return f"No sales{during(p)}."
    line = _sales(sales, p, None).rstrip(".")
    items = (d.get("top_items") or {}).get("top_products") or []
    if items:
        line += f". {items[0]['name']} was the best seller"
    best = (d.get("best_days") or {}).get("best_day")
    if best:
        line += f"; the best day was {day(best['date'])} at {rupees(best['revenue_rupees'])}"
    return line + "."


_WRITERS: dict[str, Callable[[Data, str, str | None], str]] = {
    "sales_summary": _sales,
    "period_summary": _summary,
    "top_items": _top_items,
    "dish_details": _dish,
    "best_days": _best_days,
    "category_performance": _categories,
    "orders_summary": _orders,
    "peak_hours": _peak_hours,
    "payment_methods": _payments,
    "cancellations": _cancellations,
    "parcel_vs_dinein": _pair("dine_in", "Dine-in", "parcel", "Parcel"),
    "veg_vs_nonveg": _pair("vegetarian", "Veg", "non_vegetarian", "Non-veg"),
    "beverage_vs_food": _pair("food", "Food", "beverages", "Beverages"),
    "table_performance": _tables,
    "gst": _gst,
    "financial_summary": _financial,
    "inventory_status": _inventory,
    "inventory_usage": _inventory_usage,
    "cash_counter": _cash,
}


# ----------------------------------------------------------------------
# Blocks
# ----------------------------------------------------------------------

# A change smaller than this is "about the same", with no percentage given.
SAME_BELOW = 0.05

_NOUNS = {
    Measure.SALES: "Sales",
    Measure.ORDERS: "Orders",
    Measure.QUANTITY: "Portions sold",
    Measure.AVERAGE_ORDER: "The average order",
}


def scope_name(scope: Scope) -> str:
    return scope.name or {"all": "The whole cafe", "food": "Food", "beverages": "Beverages"}[scope.kind]


def subject(measure: Measure, scope: Scope) -> str:
    """ "Sales", or "Beverages sales" for part of the menu."""
    noun = _NOUNS[measure]
    return noun if scope.kind == "all" else f"{scope_name(scope)} {noun.lower()}"


def amount(measure: Measure, value: float) -> str:
    return rupees(value) if measure in (Measure.SALES, Measure.AVERAGE_ORDER) else f"{int(value):,}"


def one_period(measure: Measure, scope: Scope, total: float, period: ResolvedPeriod) -> str:
    if not total:
        return _nothing_sold(scope, period)
    return f"{_was(measure, scope, total)}{during(period.label)}."


def two_periods(
    measure: Measure, scope: Scope, now: float, before: float, period: ResolvedPeriod, earlier: ResolvedPeriod
) -> str:
    if not now:
        return _nothing_sold(scope, period)
    phrase = _relative(period, earlier)
    point = " by the same point" if _is_cut(earlier, phrase) else ""
    if not before:
        when = f" {phrase}" if phrase else during(earlier.label)
        return f"{_was(measure, scope, now)}. There were no {_sales_of(scope)}{when}{point}."
    against = f"{phrase or own_words(earlier.label)}{point}"
    change = (now - before) / before
    if abs(change) < SAME_BELOW:
        pair = f"({amount(measure, now)} against {amount(measure, before)})"
        return f"{subject(measure, scope)} {_verb(measure)} about the same as {against} {pair}."
    direction = "up" if change > 0 else "down"
    return f"{_was(measure, scope, now)}, {direction} {pct(abs(change) * 100)} on {against}."


def two_scopes(
    measure: Measure,
    a: tuple[Scope, ResolvedPeriod, float],
    b: tuple[Scope, ResolvedPeriod, float],
    today: date,
) -> str:
    same_days = (a[1].start_day, a[1].end_day) == (b[1].start_day, b[1].end_day)
    names = [scope_name(scope) + ("" if same_days else during(period.label)) for scope, period, _ in (a, b)]
    when = during(a[1].label) if same_days else ""
    values = [amount(measure, value) for *_, value in (a, b)]
    running = any(p.end_day is None or p.end_day >= today for _, p, _ in (a, b))
    if not a[2] and not b[2]:
        return f"Neither {names[0]} nor {names[1]} sold{when}."
    if values[0] == values[1]:
        return f"{names[0]} and {names[1]} {'are' if running else 'were'} level at {values[0]}{when}."
    ahead = 0 if a[2] > b[2] else 1
    return f"{names[ahead]} {'is' if running else 'was'} ahead of {names[1 - ahead]}: {values[ahead]} against {values[1 - ahead]}{when}."


def highest(size: str, start: date, value: str) -> str:
    name = {"day": f"{start:%A %-d %b}", "week": f"The week of {start:%-d %b}", "month": f"{start:%B %Y}"}[size]
    return f" {name} was highest, at {value}."


_PLURAL = {"dish": "dishes", "category": "categories"}


def left_out(by: str, unsold: int, off_menu: int) -> list[str]:
    """What a list of the least sold doesn't show, so nothing goes missing quietly."""
    notes = []
    if unsold:
        notes.append(f"{unsold} {by if unsold == 1 else _PLURAL[by]} on the menu didn't sell")
    if off_menu == 1:
        notes.append(f"1 {by} that sold is off the menu now, so it isn't listed")
    elif off_menu:
        notes.append(f"{off_menu} {_PLURAL[by]} that sold are off the menu now, so they aren't listed")
    return notes


def ranking(by: str, order: str, rows: list[Data], total: int, period: ResolvedPeriod) -> str:
    """Dishes are ranked by portions and categories by sales, and described the same way."""
    if order in ("rising", "falling"):
        verb = "rose" if order == "rising" else "fell"
        if not rows:
            return f"No {by} {verb} in this period."
        return f"{rows[0]['name']} {verb} the most, from {_sold(by, rows[0], 'previous_')} to {_sold(by, rows[0], brief=True)}."
    if order == "unsold":
        if not rows:
            return f"Everything on the menu sold{during(period.label)}."
        return f"{total} {by if total == 1 else _PLURAL[by]} on the menu didn't sell{during(period.label)}."
    if not rows:
        return f"Nothing {'on the menu sold' if order == 'bottom' else 'was sold'}{during(period.label)}."
    how = "best" if order == "top" else "least"
    return f"{rows[0]['name']} sold {how}{during(period.label)}: {_sold(by, rows[0])}."


def _sold(by: str, row: Data, prefix: str = "", brief: bool = False) -> str:
    if by == "category":
        return rupees(row[f"{prefix}sales"])
    quantity = row[f"{prefix}quantity"]
    return f"{quantity:,}" if brief else count(quantity, "portion")


def _verb(measure: Measure) -> str:
    return "was" if measure is Measure.AVERAGE_ORDER else "were"


def _was(measure: Measure, scope: Scope, value: float) -> str:
    return f"{subject(measure, scope)} {_verb(measure)} {amount(measure, value)}"


def _sales_of(scope: Scope) -> str:
    return "sales" if scope.kind == "all" else f"{scope_name(scope)} sales"


def _nothing_sold(scope: Scope, period: ResolvedPeriod) -> str:
    when = " yet today" if period.label.startswith("Today") else during(period.label)
    return f"No {_sales_of(scope)}{when}."


def _relative(period: ResolvedPeriod, earlier: ResolvedPeriod) -> str | None:
    """How the earlier stretch relates to this one, or None if only its own name will do.

    Worked out from the dates, so an answer opened by a tap reads the same as
    one that was typed.
    """
    start, end, was, until = period.start_day, period.end_day, earlier.start_day, earlier.end_day
    if None in (start, end, was, until):
        return None
    last_month = (start.replace(day=1) - timedelta(days=1)).replace(day=1)
    if start.day == 1 and was == last_month and _month(end) == _month(start) and _month(until) == _month(was):
        return "the month before"
    if start == end and was == until and (start - was).days != 28:
        return {7: "the same day a week earlier", 1: "the day before"}.get((start - was).days)
    if (start - was).days == (end - until).days == 28 and (end - start).days < 7:
        return f"the same {'day' if start == end else 'days'} four weeks earlier"
    if start.weekday() == 0 and (start - was).days == 7 and (end - start).days < 7 and (until - was).days < 7:
        return "the week before"
    if (start.month, start.day) == (1, 1) and was == start.replace(year=start.year - 1) and until.year == was.year:
        return "the year before"
    days = (end - start).days + 1
    if until == start - timedelta(days=1) and (until - was).days + 1 == days:
        return f"the {days} days before"
    return None


def _is_cut(earlier: ResolvedPeriod, phrase: str | None) -> bool:
    """Whether the earlier stretch is only part of the week, month or year it is called."""
    if earlier.until_utc is not None:
        return True
    until = earlier.end_day
    if phrase == "the month before":
        return _month(until + timedelta(days=1)) == _month(until)
    if phrase == "the week before":
        return until.weekday() != 6
    return phrase == "the year before" and (until.month, until.day) != (12, 31)


def _month(day: date) -> tuple[int, int]:
    return day.year, day.month


def own_words(label: str) -> str:
    """ "last week" from "Last week, 14–20 Dec 2026"."""
    head = label.split(",")[0]
    if head.startswith(("Today", "Yesterday", "This week", "Last week", "All time")):
        return head[0].lower() + head[1:]
    return f"the {head[0].lower()}{head[1:]}" if head.startswith("Last ") else head
