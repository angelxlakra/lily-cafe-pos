"""One set of sales calculations: every Ask figure for the same thing must be the same figure."""

from datetime import UTC, date

import pytest

from app.ask import metrics
from app.ask.metrics import Measure, Scope
from app.ask.periods import DaySpec, NamedSpec, RangeSpec, ResolvedPeriod, resolve
from app.ask.reports import REPORTS, ReportContext
from app.models.models import OrderStatus
from tests.ask_helpers import ist, make_dish, paid_order

TODAY = date(2026, 12, 22)
WEEK = resolve(RangeSpec(start=date(2026, 12, 14), end=date(2026, 12, 20)), TODAY)
ALL_TIME = resolve(NamedSpec(name="all_time"), TODAY)


def day(d):
    return resolve(DaySpec(date=date(2026, 12, d)), TODAY)


def names(groups):
    return {g.name: g.totals for g in groups}


def test_whole_cafe_includes_gst(db_session):
    chai = make_dish(db_session, "Chai", "Tea", price_paise=10000)
    paid_order(db_session, ist(2026, 12, 15), [(chai, 1)], gst_paise=500)
    assert metrics.totals(db_session, WEEK).sales_paise == 10500
    assert metrics.item_totals(db_session, WEEK).sales_paise == 10000
    assert metrics.totals(db_session, WEEK, Scope("dish", "Chai")).sales_paise == 10000


def test_ist_midnight(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    paid_order(db_session, ist(2026, 12, 15, 23, 59), [(chai, 1)])
    paid_order(db_session, ist(2026, 12, 16, 0, 1), [(chai, 2)])
    by_day = {b.start: b.totals.quantity for b in metrics.by_day(db_session, WEEK)}
    assert (by_day[date(2026, 12, 15)], by_day[date(2026, 12, 16)]) == (1, 2)
    assert metrics.totals(db_session, day(15)).quantity == 1


def test_scope_orders_counts_each_order_once(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    paid_order(db_session, ist(2026, 12, 15), [(chai, 1), (chai, 2)])
    for t in (
        metrics.totals(db_session, WEEK),
        metrics.totals(db_session, WEEK, Scope("dish", "Chai")),
        metrics.item_totals(db_session, WEEK),
        names(metrics.by_dish(db_session, WEEK))["Chai"],
        names(metrics.by_category(db_session, WEEK))["Tea"],
    ):
        assert (t.orders, t.quantity) == (1, 3)


def test_each_scope_takes_only_its_own_lines(db_session):
    chai = make_dish(db_session, "Chai", "Tea", beverage=True, price_paise=1000)
    bun = make_dish(db_session, "Bun", "Snacks", price_paise=2000)
    ramen = make_dish(db_session, "Ramen", "Meals", price_paise=4000)
    paid_order(db_session, ist(2026, 12, 15), [(chai, 1), (bun, 1), (ramen, 1)])
    expected = {
        Scope("beverages"): 1000,
        Scope("food"): 6000,
        Scope("category", "Snacks"): 2000,
        Scope("dish", "Ramen"): 4000,
    }
    for scope, paise in expected.items():
        assert metrics.totals(db_session, WEEK, scope).sales_paise == paise
        assert sum(b.totals.sales_paise for b in metrics.by_day(db_session, WEEK, scope)) == paise
        assert sum(g.totals.sales_paise for g in metrics.by_dish(db_session, WEEK, scope)) == paise
        assert sum(g.totals.sales_paise for g in metrics.by_category(db_session, WEEK, scope)) == paise


def test_renamed_dish_is_one_dish(db_session):
    dish = make_dish(db_session, "Chai", "Tea", price_paise=3000)
    paid_order(db_session, ist(2026, 12, 15), [(dish, 1)])
    dish.name = "Masala Chai"
    paid_order(db_session, ist(2026, 12, 16), [(dish, 1)])
    groups = names(metrics.by_dish(db_session, WEEK))
    assert list(groups) == ["Masala Chai"]
    assert groups["Masala Chai"].sales_paise == 6000


def test_same_named_items_are_one_dish(db_session):
    for price in (5000, 7000):
        paid_order(db_session, ist(2026, 12, 15), [(make_dish(db_session, "Brownie", "Bakes", price_paise=price), 1)])
    groups = names(metrics.by_dish(db_session, WEEK))
    assert list(groups) == ["Brownie"]
    assert (groups["Brownie"].sales_paise, groups["Brownie"].orders) == (12000, 2)


def test_quiet_days_are_zero(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    for d in (15, 18):
        paid_order(db_session, ist(2026, 12, d), [(chai, 1)])
    days = metrics.by_day(db_session, WEEK)
    assert [b.start.day for b in days] == [14, 15, 16, 17, 18, 19, 20]
    assert [b.totals.orders for b in days] == [0, 1, 0, 0, 1, 0, 0]
    assert metrics.trading_days(days) == 2


def test_all_time_starts_at_first_order(db_session, monkeypatch):
    monkeypatch.setattr(metrics, "today_ist", lambda: TODAY)
    assert metrics.first_order_day(db_session) is None
    assert metrics.by_day(db_session, ALL_TIME) == []
    chai = make_dish(db_session, "Chai", "Tea")
    paid_order(db_session, ist(2026, 12, 10, 0, 30), [(chai, 1)])  # still 9 Dec in UTC
    paid_order(db_session, ist(2026, 12, 9), [(chai, 1)], status=OrderStatus.CANCELED)
    days = metrics.by_day(db_session, ALL_TIME)
    assert metrics.first_order_day(db_session) == days[0].start == date(2026, 12, 10)
    assert days[-1].start == TODAY


def test_cutoff_is_respected(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    paid_order(db_session, ist(2026, 12, 15, 14), [(chai, 1)])
    paid_order(db_session, ist(2026, 12, 15, 16), [(chai, 1)])
    until = ist(2026, 12, 15, 15).astimezone(UTC).replace(tzinfo=None)
    cut = ResolvedPeriod(date(2026, 12, 15), date(2026, 12, 15), "", until)
    assert metrics.totals(db_session, cut).orders == 1
    assert metrics.item_totals(db_session, cut).quantity == 1
    assert [b.totals.orders for b in metrics.by_day(db_session, cut)] == [1]
    assert metrics.by_dish(db_session, cut)[0].totals.quantity == 1


def test_unpaid_and_cancelled_are_ignored(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    for status in OrderStatus:
        paid_order(db_session, ist(2026, 12, 15), [(chai, 1)], status=status)
    assert metrics.totals(db_session, WEEK).orders == 1
    assert metrics.item_totals(db_session, WEEK).orders == 1
    assert metrics.by_dish(db_session, WEEK)[0].totals.orders == 1
    assert metrics.trading_days(metrics.by_day(db_session, WEEK)) == 1


def test_values_are_rupees_or_counts(db_session):
    chai = make_dish(db_session, "Chai", "Tea", price_paise=2550)
    paid_order(db_session, ist(2026, 12, 15), [(chai, 1)])
    paid_order(db_session, ist(2026, 12, 15), [(chai, 2)])
    t = metrics.totals(db_session, WEEK)
    assert [t.value(m) for m in Measure] == [76.5, 2, 3, 38.25]
    assert metrics.totals(db_session, day(16)).value(Measure.AVERAGE_ORDER) == 0


def test_buckets_add_up_and_weeks_start_on_monday(db_session):
    chai = make_dish(db_session, "Chai", "Tea")
    period = resolve(RangeSpec(start=date(2026, 11, 26), end=date(2026, 12, 9)), TODAY)  # Thu to Wed
    for month, d in ((11, 26), (11, 29), (11, 30), (12, 9)):
        paid_order(db_session, ist(2026, month, d), [(chai, 1)])
    days = metrics.by_day(db_session, period)
    weeks = metrics.bucketed(days, "week")
    assert [(b.start, b.totals.orders) for b in weeks] == [
        (date(2026, 11, 26), 2),  # a part week keeps its real first day
        (date(2026, 11, 30), 1),
        (date(2026, 12, 7), 1),
    ]
    months = metrics.bucketed(days, "month")
    assert [(b.start, b.totals.orders) for b in months] == [(date(2026, 11, 26), 3), (date(2026, 12, 1), 1)]
    assert metrics.bucketed(days, "day") == days


@pytest.fixture
def mixed_week(db_session):
    """A renamed dish, two items called Brownie, GST, and an unsold category."""
    chai = make_dish(db_session, "Chai", "Tea", beverage=True, price_paise=3000)
    brownies = [make_dish(db_session, "Brownie", "Bakes", price_paise=p) for p in (5000, 7000)]
    make_dish(db_session, "Soup", "Soups")
    paid_order(db_session, ist(2026, 12, 15), [(chai, 2), (brownies[0], 1)], gst_paise=550)
    chai.name = "Masala Chai"
    paid_order(db_session, ist(2026, 12, 16), [(chai, 2), (brownies[1], 2)], gst_paise=1000)
    paid_order(db_session, ist(2026, 12, 16), [(brownies[1], 2)], gst_paise=700)
    return db_session


def card(db, report_id, dish=None, limit=10):
    return REPORTS[report_id].run(db, ReportContext(WEEK, dish, None, limit))


def test_cards_agree_with_metrics(mixed_week):
    db = mixed_week
    whole = metrics.totals(db, WEEK)

    sales = card(db, "sales_summary")
    assert sales["total_revenue_rupees"] == whole.value(Measure.SALES)
    assert sales["total_orders"] == whole.orders
    assert sales["average_order_value_rupees"] == whole.value(Measure.AVERAGE_ORDER)
    assert "revenue_by_payment_method" in sales

    best = card(db, "best_days")
    by_day = {b.start.isoformat(): b.totals for b in metrics.by_day(db, WEEK) if b.totals.orders}
    assert {d["date"]: (d["revenue_rupees"], d["orders"]) for d in best["days"]} == {
        k: (t.value(Measure.SALES), t.orders) for k, t in by_day.items()
    }
    assert (best["best_day"]["date"], best["worst_day"]["date"]) == ("2026-12-16", "2026-12-15")
    assert best["trading_days"] == 2
    assert best["average_daily_revenue_rupees"] == round(whole.value(Measure.SALES) / 2, 2)

    dishes = names(metrics.by_dish(db, WEEK))
    top = card(db, "top_items")["top_products"]
    assert [(i["name"], i["quantity_sold"]) for i in top] == [("Brownie", 5), ("Masala Chai", 4)]
    assert {i["name"]: i["revenue_rupees"] for i in top} == {k: t.value(Measure.SALES) for k, t in dishes.items()}
    assert len(card(db, "top_items", limit=1)["top_products"]) == 1

    categories = {c["name"]: c for c in card(db, "category_performance")["categories"]}
    for name, t in names(metrics.by_category(db, WEEK)).items():
        assert categories[name]["revenue_rupees"] == t.value(Measure.SALES)
        assert categories[name]["order_count"] == t.orders
    assert categories["Tea"]["top_item"] == "Masala Chai"
    assert categories["Soups"]["revenue_rupees"] == 0
    assert categories["Soups"]["top_item"] is None

    for name, t in dishes.items():
        performance = card(db, "dish_details", dish=name)["performance"]
        assert performance["quantity_sold"] == t.quantity
        assert performance["revenue_rupees"] == t.value(Measure.SALES)
        assert performance["order_count"] == t.orders
        assert performance["avg_quantity_per_order"] == round(t.quantity / t.orders, 2)
        assert performance["frequency"] == round(t.orders / whole.orders, 2)
