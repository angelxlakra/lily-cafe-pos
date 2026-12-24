"""The one place Ask works out sales, orders and quantities.

Every block and card that shows the same thing for the same days reads it
from here, so two figures in one answer cannot disagree.

Money has two bases that must not be mixed. The whole cafe is paid order
totals, which include GST. Anything narrower is order lines, before GST.
Lines are matched to the menu item, not the name printed at the time, so a
renamed dish stays one dish and two items with one name count as one.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from itertools import chain, groupby, islice, pairwise, repeat
from typing import Literal

from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.ask.periods import ResolvedPeriod, today_ist
from app.crud.crud_analytics import get_time_filter, to_ist_timestamp
from app.models.models import Category, MenuItem, Order, OrderItem, OrderStatus


class Measure(StrEnum):
    SALES = "sales"
    ORDERS = "orders"
    QUANTITY = "quantity"
    AVERAGE_ORDER = "average_order"


@dataclass(frozen=True)
class Scope:
    kind: Literal["all", "food", "beverages", "category", "dish"]
    name: str | None = None  # exact current menu or category name


ALL = Scope("all")


@dataclass(frozen=True)
class Totals:
    sales_paise: int = 0
    orders: int = 0
    quantity: int = 0

    def value(self, measure: Measure) -> float:
        """Rupees, or a count."""
        if measure is Measure.SALES:
            return round(self.sales_paise / 100, 2)
        if measure is Measure.AVERAGE_ORDER:
            return round(self.sales_paise / self.orders / 100, 2) if self.orders else 0
        return self.orders if measure is Measure.ORDERS else self.quantity


@dataclass(frozen=True)
class Bucket:
    start: date
    totals: Totals


@dataclass(frozen=True)
class Group:
    name: str
    totals: Totals


def totals(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> Totals:
    """The whole cafe including GST, or a narrower scope before it."""
    items = item_totals(db, period, scope)
    if scope.kind != "all":
        return items
    sales, orders = db.query(func.sum(Order.total_amount), func.count(Order.id)).filter(*_paid(period)).one()
    return Totals(int(sales or 0), orders, items.quantity)


def item_totals(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> Totals:
    """Order lines before GST, whatever the scope."""
    return _totals(_lines(db, period, scope).one())


def by_day(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> list[Bucket]:
    """Every IST day in the period, zeros included."""
    start, end = period.start_day or first_order_day(db), period.end_day or today_ist()
    if start is None:
        return []
    found = _over_time(db, period, scope, func.date(to_ist_timestamp(Order.created_at)))
    days = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [Bucket(d, found.get(d.isoformat(), Totals())) for d in days]


# The hour each part of the day begins, IST.
_PARTS = {"Before noon": 0, "12 to 3 pm": 12, "3 to 6 pm": 15, "6 to 9 pm": 18, "After 9 pm": 21}


def by_part(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> list[Group]:
    """The five parts of the day, zeros included."""
    hours = _over_time(db, period, scope, extract("hour", to_ist_timestamp(Order.created_at)))
    starts = [*_PARTS.values(), 24]
    return [
        Group(name, _add(t for hour, t in hours.items() if start <= int(hour) < end))
        for name, (start, end) in zip(_PARTS, pairwise(starts), strict=True)
    ]


def bucketed(days: list[Bucket], size: Literal["day", "week", "month"]) -> list[Bucket]:
    """Days added up into weeks from Monday, or calendar months. A part week keeps its real first day."""
    if size == "day":
        return days
    key = (lambda b: b.start - timedelta(days=b.start.weekday())) if size == "week" else (lambda b: b.start.replace(day=1))
    groups = (list(group) for _, group in groupby(days, key))
    return [Bucket(group[0].start, _add(b.totals for b in group)) for group in groups]


def chunked(days: list[Bucket], sizes: list[int]) -> list[Bucket]:
    """Days added up in chunks of the given lengths, so another stretch lines up with them."""
    rest, chunks = iter(days), []
    for size in chain(sizes, repeat(max(sizes))):
        chunk = list(islice(rest, size))
        if not chunk:
            return chunks
        chunks.append(Bucket(chunk[0].start, _add(b.totals for b in chunk)))


def by_dish(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> list[Group]:
    """Dishes that sold, best sales first."""
    return _by(db, period, scope, MenuItem.name)


def by_category(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> list[Group]:
    """Categories that sold, best sales first."""
    return _by(db, period, scope, Category.name)


def on_menu(db: Session, by: Literal["dish", "category"], scope: Scope = ALL) -> set[str]:
    """Names on the menu now, sold or not."""
    column = MenuItem.name if by == "dish" else Category.name
    query = db.query(column).select_from(MenuItem).join(Category, MenuItem.category_id == Category.id)
    return {name for (name,) in query.filter(MenuItem.is_available.is_(True), *_in_scope(scope))}


@dataclass(frozen=True)
class Slice:
    """Item sales before GST for one dish, on one day, in one part of it."""

    day: date
    part: str
    dish: str
    category: str
    parcel: bool
    sales_paise: int


def slices(db: Session, period: ResolvedPeriod, scope: Scope = ALL) -> list[Slice]:
    """Order lines in small enough pieces to add up any way."""
    when = to_ist_timestamp(Order.created_at)
    keys = (func.date(when), extract("hour", when), MenuItem.name, Category.name, OrderItem.is_parcel)
    return [
        Slice(date.fromisoformat(day), _part_of(int(hour)), dish, category, bool(parcel), int(sales or 0))
        for day, hour, dish, category, parcel, sales, *_ in _lines(db, period, scope, *keys).group_by(*keys)
    ]


def _part_of(hour: int) -> str:
    return next(name for name, start in reversed(_PARTS.items()) if hour >= start)


def cancelled_paise(db: Session, period: ResolvedPeriod) -> int:
    """What cancelled orders would have come to, before GST."""
    in_period = get_time_filter(period.start_utc, period.end_utc)
    return db.query(func.sum(Order.subtotal)).filter(Order.status == OrderStatus.CANCELED, *in_period).scalar() or 0


def open_orders(db: Session, period: ResolvedPeriod) -> int:
    """Orders taken but not paid yet. No figure counts them."""
    return (
        db.query(func.count(Order.id))
        .filter(Order.status == OrderStatus.ACTIVE, *get_time_filter(period.start_utc, period.end_utc))
        .scalar()
    )


def category_of(db: Session, dish: str) -> str | None:
    return db.query(Category.name).join(MenuItem, MenuItem.category_id == Category.id).filter(MenuItem.name == dish).limit(1).scalar()


def trading_days(days: list[Bucket]) -> int:
    return sum(1 for b in days if b.totals.orders)


def first_order_day(db: Session) -> date | None:
    """The first day with a paid order: where the records begin."""
    day = func.date(to_ist_timestamp(Order.created_at))
    first = db.query(func.min(day)).filter(Order.status == OrderStatus.PAID).scalar()
    return date.fromisoformat(first) if first else None


# ----------------------------------------------------------------------
# Queries
# ----------------------------------------------------------------------


def _over_time(db: Session, period: ResolvedPeriod, scope: Scope, key) -> dict:
    found = {k: _totals(row) for k, *row in _lines(db, period, scope, key).group_by(key)}
    if scope.kind != "all":
        return found
    orders = db.query(key, func.sum(Order.total_amount), func.count(Order.id)).filter(*_paid(period)).group_by(key)
    return {k: Totals(int(sales), count, found.get(k, Totals()).quantity) for k, sales, count in orders}


def _paid(period: ResolvedPeriod) -> list:
    return [Order.status == OrderStatus.PAID, *get_time_filter(period.start_utc, period.end_utc)]


def _lines(db: Session, period: ResolvedPeriod, scope: Scope, *keys):
    """Paid order lines in a scope, as (keys…, sales, distinct orders, quantity)."""
    return (
        db.query(
            *keys,
            func.sum(OrderItem.subtotal),
            func.count(func.distinct(Order.id)),
            func.sum(OrderItem.quantity),
        )
        .select_from(OrderItem)
        .join(Order, OrderItem.order_id == Order.id)
        .join(MenuItem, OrderItem.menu_item_id == MenuItem.id)
        .join(Category, MenuItem.category_id == Category.id)
        .filter(*_paid(period), *_in_scope(scope))
    )


def _in_scope(scope: Scope) -> list:
    return {
        "all": [],
        "food": [MenuItem.is_beverage.isnot(True)],
        "beverages": [MenuItem.is_beverage.is_(True)],
        "category": [Category.name == scope.name],
        "dish": [MenuItem.name == scope.name],
    }[scope.kind]


def _by(db: Session, period: ResolvedPeriod, scope: Scope, column) -> list[Group]:
    rows = _lines(db, period, scope, column).group_by(column).order_by(func.sum(OrderItem.subtotal).desc(), column)
    return [Group(name, _totals(row)) for name, *row in rows]


def _totals(row: Iterable) -> Totals:
    sales, orders, quantity = row
    return Totals(int(sales or 0), int(orders or 0), int(quantity or 0))


def _add(parts: Iterable[Totals]) -> Totals:
    # Orders add up across days because an order belongs to one day only.
    parts = list(parts)
    return Totals(*(sum(getattr(p, f) for p in parts) for f in ("sales_paise", "orders", "quantity")))
