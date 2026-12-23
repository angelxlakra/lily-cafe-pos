"""What changed between two periods: built-up weeks with a known answer."""

import random
from datetime import date, timedelta

import pytest

from app.ask import changes
from app.ask.changes import split_change, what_changed
from app.ask.metrics import ALL, Scope
from app.ask.periods import DaySpec, MonthSpec, NamedSpec, RangeSpec, align, previous_of, resolve
from app.models.models import OrderStatus
from tests.ask_helpers import ist, make_dish, paid_order

NOW = ist(2026, 12, 22, 15)  # a Tuesday
THIS, LAST = date(2026, 12, 14), date(2026, 12, 7)  # both Mondays
OVERLAP = "These overlap, so they don't add up to the total"

# Uneven on purpose, as a cafe is: a quiet morning, a busy lunch, one big dish.
HOURS = {10: 1, 13: 4, 16: 2, 19: 3}


@pytest.fixture
def menu(db_session):
    return {
        "ramen": make_dish(db_session, "Chicken Ramen", "Meals", price_paise=30000),
        "bao": make_dish(db_session, "Pork Bao", "Meals", price_paise=15000),
        "chai": make_dish(db_session, "Masala Chai", "Tea", beverage=True, price_paise=5000),
        "coffee": make_dish(db_session, "Filter Coffee", "Tea", beverage=True, price_paise=4000),
    }


USUAL = {"ramen": 4, "bao": 2, "chai": 4, "coffee": 2}


def trade(db, menu, start, days=7, hours=HOURS, lines=USUAL, special=None, **order):
    """``special`` maps a day number or (day number, hour) to its own hours or lines."""
    for n in range(days):
        day = start + timedelta(days=n)
        for hour, orders in ((special or {}).get(n) or hours).items():
            for _ in range(orders):
                when = ist(day.year, day.month, day.day, hour)
                paid_order(db, when, [(menu[k], q) for k, q in lines.items() if q], **order)


def days(start, end):
    return resolve(RangeSpec(start=start, end=end), NOW.date())


def found(db, scope=ALL, period=None, earlier=None):
    this = period or days(THIS, THIS + timedelta(days=6))
    return what_changed(db, this, earlier or days(LAST, LAST + timedelta(days=6)), scope)


def texts(result, *kinds):
    return [line["text"] for line in result["lines"] if not kinds or line["kind"] in kinds]


def kinds(result):
    return [line["kind"] for line in result["lines"]]


# ----------------------------------------------------------------------
# Orders or their size
# ----------------------------------------------------------------------


def test_split_adds_up():
    pick = random.Random(7)
    for _ in range(200):
        s0, s1 = pick.randrange(1, 10**8), pick.randrange(0, 10**8)
        n0, n1 = pick.randrange(1, 3000), pick.randrange(1, 3000)
        assert sum(split_change(s0, n0, s1, n1)) == pytest.approx(s1 - s0, abs=1)


@pytest.mark.parametrize(
    ("before", "now", "said"),
    [
        ((1000, 100), (800, 80), "Mostly fewer orders, not smaller ones"),
        ((1000, 100), (800, 100), "Mostly smaller orders, not fewer"),
        ((1000, 100), (810, 90), "Fewer orders, and smaller ones too"),
        ((1000, 100), (840, 70), "Fewer orders, though each was bigger"),
        ((1000, 100), (840, 120), "Smaller orders, though there were more"),
        ((800, 80), (1000, 100), "Mostly more orders, not bigger ones"),
        ((800, 100), (1000, 100), "Mostly bigger orders, not more"),
        ((810, 90), (1000, 100), "More orders, and bigger ones too"),
        ((1000, 100), (1200, 150), "More orders, though each was smaller"),
        ((1000, 100), (1200, 80), "Bigger orders, though there were fewer"),
        # A sliver the other way isn't worth a "though".
        ((1000, 100), (805, 80), "Mostly fewer orders, not smaller ones"),
    ],
)
def test_orders_line(before, now, said):
    assert changes.orders_line(*split_change(*before, *now)) == said


# ----------------------------------------------------------------------
# What it finds
# ----------------------------------------------------------------------


def test_an_even_drop_names_nothing(db_session, menu):
    trade(db_session, menu, LAST, lines={k: q * 5 for k, q in USUAL.items()})
    trade(db_session, menu, THIS, lines={k: q * 4 for k, q in USUAL.items()})
    result = found(db_session)
    assert result["verdict"] == "spread"
    assert result["sentence"] == "The change was spread evenly, and nothing stood out."
    assert texts(result) == ["Mostly smaller orders, not fewer"]
    assert result["change_pct"] == -20
    assert result["notes"] == []
    assert result["basis"] == "before GST"


def test_one_bad_tuesday(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, special={1: {13: 1}})
    result = found(db_session)
    assert result["verdict"] == "changed"
    assert kinds(result) == ["orders", "weekday"]
    (day,) = [line for line in result["lines"] if line["kind"] == "weekday"]
    assert (day["text"], day["date"], day["previous_date"]) == ("Tuesday 15 Dec", "2026-12-15", "2026-12-08")
    assert day["change_rupees"] == result["change_rupees"] < 0
    assert result["notes"] == []  # one figure has nothing to overlap with


def test_two_bad_days_are_two_lines(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, special={1: {13: 1}, 3: {13: 3}})
    assert texts(found(db_session), "weekday") == ["Tuesday 15 Dec", "Thursday 17 Dec"]


def test_a_month_of_bad_tuesdays(db_session, menu):
    trade(db_session, menu, date(2026, 11, 16), days=14, hours={13: 3})
    trade(db_session, menu, date(2026, 11, 30), days=14, hours={13: 3}, special={1: {13: 1}, 8: {13: 1}})
    result = found(
        db_session,
        period=days(date(2026, 11, 30), date(2026, 12, 13)),
        earlier=days(date(2026, 11, 16), date(2026, 11, 29)),
    )
    (line,) = [line for line in result["lines"] if line["kind"] == "weekday"]
    assert (line["text"], line["date"]) == ("Tuesdays", None)


def test_one_monday_against_two_names_no_date(db_session, menu):
    # 1-10 December has one Monday; 1-10 November has two.
    trade(db_session, menu, date(2026, 11, 1), days=10)
    trade(db_session, menu, date(2026, 12, 1), days=10, special={6: {13: 1}})
    period, earlier = days(date(2026, 12, 1), date(2026, 12, 10)), days(date(2026, 11, 1), date(2026, 11, 10))
    (line,) = [x for x in found(db_session, period=period, earlier=earlier)["lines"] if x["kind"] == "weekday"]
    assert (line["text"], line["date"]) == ("Mondays", None)


def test_one_falling_dish_hides_its_category(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, lines=USUAL | {"chai": 0})
    result = found(db_session)
    assert texts(result) == ["Mostly smaller orders, not fewer", "Masala Chai fell the most of any dish"]


def test_a_smaller_dish_that_fell_faster(db_session, menu):
    # Ramen loses the most money only by being the biggest dish.
    trade(db_session, menu, LAST, lines={"ramen": 10, "bao": 4, "chai": 12})
    trade(db_session, menu, THIS, lines={"ramen": 8, "bao": 4, "chai": 2})
    assert texts(found(db_session), "dish") == ["Masala Chai fell faster than the rest"]


def test_a_category_that_fell_across_its_dishes(db_session, menu):
    more = {f"tea{n}": make_dish(db_session, f"Tea {n}", "Tea", price_paise=3000) for n in range(4)}
    menu |= more
    trade(db_session, menu, LAST, lines=USUAL | dict.fromkeys(more, 3))
    trade(db_session, menu, THIS, lines=USUAL | dict.fromkeys(more, 1))
    assert "Tea fell the most of any category" in texts(found(db_session))


def test_a_time_of_day(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, hours=HOURS | {19: 1})
    assert "6 to 9 pm fell the most of any time of day" in texts(found(db_session))


@pytest.mark.parametrize(("dine_in", "said"), [(3, "Parcel sales fell more than dine-in"), (5, "Parcel sales fell and dine-in didn't")])
def test_parcels(db_session, menu, dine_in, said):
    trade(db_session, menu, LAST, hours={13: 4})
    trade(db_session, menu, LAST, hours={13: 3}, parcel=True)
    trade(db_session, menu, THIS, hours={13: dine_in})
    assert texts(found(db_session), "parcel") == [said]


def test_parcels_that_fell_faster_but_not_by_more(db_session, menu):
    trade(db_session, menu, LAST, hours={13: 18})
    trade(db_session, menu, LAST, hours={13: 2}, parcel=True)
    trade(db_session, menu, THIS, hours={13: 16})
    trade(db_session, menu, THIS, hours={13: 1}, parcel=True)
    assert texts(found(db_session), "parcel") == ["Parcel sales fell faster than dine-in"]


def test_dine_in_is_not_news(db_session, menu):
    # Nearly everything is eaten in, so it carries nearly every change.
    trade(db_session, menu, LAST, hours={13: 4})
    trade(db_session, menu, LAST, hours={13: 1}, parcel=True)
    trade(db_session, menu, THIS, hours={13: 2})
    trade(db_session, menu, THIS, hours={13: 1}, parcel=True)
    assert texts(found(db_session), "parcel") == []


def test_a_rise_reads_the_other_way(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, lines=USUAL | {"chai": 12})
    result = found(db_session)
    assert texts(result) == ["Mostly bigger orders, not more", "Masala Chai rose the most of any dish"]
    assert result["lines"][1]["change_rupees"] > 0


def test_at_most_three_largest_first(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, LAST, hours={19: 2}, lines={"chai": 20}, parcel=True)
    trade(db_session, menu, THIS, special={1: {13: 1}})
    result = found(db_session)
    movers = [line for line in result["lines"] if line["kind"] != "orders"]
    assert 2 <= len({line["kind"] for line in movers}) <= 3
    sizes = [abs(line["change_rupees"]) for line in movers]
    assert sizes == sorted(sizes, reverse=True)
    assert min(sizes) >= 0.2 * abs(result["change_rupees"])
    assert result["notes"] == [OVERLAP]


def test_cancelled_orders(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, special={1: {13: 1}})
    trade(db_session, menu, THIS, days=1, hours={13: 5}, status=OrderStatus.CANCELED)
    assert texts(found(db_session), "cancelled") == ["Cancelled orders also went up, by ₹8,900"]
    assert texts(found(db_session, Scope("category", "Tea")), "cancelled") == []


def test_cancelled_orders_are_left_out_of_a_rise(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, lines=USUAL | {"chai": 12})
    trade(db_session, menu, THIS, days=1, hours={13: 9}, status=OrderStatus.CANCELED)
    assert texts(found(db_session), "cancelled") == []


# ----------------------------------------------------------------------
# Part of the menu
# ----------------------------------------------------------------------


def test_part_of_the_menu(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, lines=USUAL | {"chai": 0})
    # Orders with tea in them say nothing about how big a bill was.
    assert texts(found(db_session, Scope("category", "Tea"))) == ["Masala Chai fell the most of any dish"]


def test_one_dish(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, special={1: {13: 1}})
    assert kinds(found(db_session, Scope("dish", "Masala Chai"))) == ["weekday"]


# ----------------------------------------------------------------------
# When there is nothing to break down
# ----------------------------------------------------------------------


def test_a_small_change(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS, special={1: {10: 1, 13: 4, 16: 2, 19: 1}})  # 68 orders against 70
    result = found(db_session)
    assert (result["verdict"], result["lines"], result["notes"]) == ("flat", [], [])
    assert result["sentence"] == "Only a small change, and nothing stands out."


def test_nothing_earlier(db_session, menu):
    trade(db_session, menu, THIS)
    result = found(db_session)
    assert (result["verdict"], result["lines"], result["change_pct"]) == ("no_earlier", [], None)
    assert result["sentence"] == "There are no earlier sales to compare with."


def test_nothing_now(db_session, menu):
    trade(db_session, menu, LAST)
    result = found(db_session)
    assert (result["verdict"], result["lines"], result["change_pct"]) == ("no_sales", [], None)
    assert result["sentence"] == "There are no sales here to break down."


def test_very_different_lengths(db_session, menu):
    trade(db_session, menu, LAST)
    trade(db_session, menu, THIS)
    result = found(db_session, period=days(THIS, THIS + timedelta(days=1)))
    assert (result["verdict"], result["lines"]) == ("uneven", [])
    assert result["sentence"] == "One side has many more days than the other, so the change can't be broken down."


# ----------------------------------------------------------------------
# Weekdays, fairly
# ----------------------------------------------------------------------


def test_a_fifth_saturday_is_not_a_better_saturday(db_session, menu):
    # October 2026 has five Saturdays and September four, all the same.
    for m, length in ((9, 30), (10, 31)):
        start = date(2026, m, 1)
        saturdays = {n: {13: 6} for n in range(length) if (start + timedelta(days=n)).weekday() == 5}
        trade(db_session, menu, start, days=length, hours={13: 2}, special=saturdays)
    today = NOW.date()
    october, september = (resolve(MonthSpec(year=2026, month=m), today) for m in (10, 9))
    assert "weekday" not in kinds(found(db_session, period=october, earlier=september))


def test_a_half_finished_day_is_not_a_bad_weekday(db_session, menu):
    # The same trade every day, but today has only got as far as 3 pm.
    trade(db_session, menu, date(2026, 11, 1), days=30, hours={13: 1, 19: 3})
    trade(db_session, menu, date(2026, 12, 1), days=21, hours={13: 1, 19: 3}, lines=USUAL | {"chai": 0})
    trade(db_session, menu, date(2026, 12, 22), days=1, hours={13: 1})
    spec = NamedSpec(name="this_month")
    period = resolve(spec, NOW.date())
    period, earlier = align(period, previous_of(spec, period, NOW.date()), NOW)
    assert kinds(found(db_session, period=period, earlier=earlier)) == ["orders", "dish"]


def test_days_before_the_records_begin_are_not_quiet_days(db_session, menu):
    trade(db_session, menu, date(2026, 12, 2), days=26 - 14)  # records start on a Wednesday
    trade(db_session, menu, date(2026, 12, 14), days=8)
    period, earlier = days(date(2026, 12, 8), date(2026, 12, 21)), days(date(2026, 11, 24), date(2026, 12, 7))
    assert found(db_session, period=period, earlier=earlier)["verdict"] == "uneven"
    trade(db_session, menu, date(2026, 11, 26), days=6)
    result = found(db_session, period=period, earlier=earlier)
    assert "weekday" not in kinds(result)
    assert result["notes"] == ["14 days against 12"]


def test_one_day_against_another(db_session, menu):
    trade(db_session, menu, date(2026, 12, 8), days=1)
    trade(db_session, menu, date(2026, 12, 15), days=1, hours=HOURS | {19: 1})
    tuesday, before = (resolve(DaySpec(date=date(2026, 12, d)), NOW.date()) for d in (15, 8))
    result = found(db_session, period=tuesday, earlier=before)
    assert texts(result) == ["Mostly fewer orders, not smaller ones", "6 to 9 pm fell the most of any time of day"]


def test_no_reasons_are_given():
    source = open(changes.__file__).read().lower()
    assert not any(word in source for word in ("because", "due to", "caused"))
