"""Period comparison runs on IST days cut to the same point; dine-in is counted, not subtracted."""

import json

import pytest

from app.ask.captions import caption_for
from app.crud.crud_analytics import get_parcel_vs_dinein_tool, get_time_comparison_tool
from app.mcp.units import normalize_money
from app.models.models import OrderStatus
from tests.ask_helpers import ist, make_dish, paid_order


@pytest.fixture
def chai(db_session):
    return make_dish(db_session, "Masala Chai", "Tea", beverage=True)


def compare(db, period, now=None):
    return json.loads(get_time_comparison_tool(db, period, now=now))


def test_today_is_the_ist_day(db_session, chai):
    # 01:00 IST on 20 Sep is still 19 Sep in UTC.
    paid_order(db_session, ist(2026, 9, 20, 1), [(chai, 1)])
    r = compare(db_session, "today_vs_yesterday", ist(2026, 9, 20, 2))
    assert r["current"]["orders"] == 1 and r["previous"]["orders"] == 0
    assert (r["current"]["period"], r["previous"]["period"]) == ("2026-09-20", "2026-09-19")


def test_yesterday_is_cut_at_the_same_time(db_session, chai):
    paid_order(db_session, ist(2026, 9, 19, 11), [(chai, 1)])
    paid_order(db_session, ist(2026, 9, 19, 20), [(chai, 1)])
    r = compare(db_session, "today_vs_yesterday", ist(2026, 9, 20, 12))
    assert r["previous"]["orders"] == 1


def test_week_starts_on_monday_in_ist(db_session, chai):
    # 02:00 IST on Monday 21 Sep is still Sunday in UTC.
    paid_order(db_session, ist(2026, 9, 16), [(chai, 1)])
    paid_order(db_session, ist(2026, 9, 21, 1), [(chai, 1)])
    r = compare(db_session, "this_week_vs_last_week", ist(2026, 9, 21, 2))
    assert r["current"]["orders"] == 1 and r["previous"]["orders"] == 0
    assert r["current"]["period"] == "Week of 2026-09-21"


def test_month_starts_in_ist(db_session, chai):
    paid_order(db_session, ist(2026, 9, 1, 1), [(chai, 1)])
    r = compare(db_session, "this_month_vs_last_month", ist(2026, 9, 1, 2))
    assert r["current"]["orders"] == 1
    assert r["current"]["period"] == "This month (September 2026)"
    assert r["previous"]["period"] == "Last month (August 2026)"


def test_shorter_last_month_stops_at_its_own_end(db_session, chai):
    paid_order(db_session, ist(2026, 2, 28, 23, 30), [(chai, 1)])
    paid_order(db_session, ist(2026, 3, 1, 10), [(chai, 1)])
    r = compare(db_session, "this_month_vs_last_month", ist(2026, 3, 31, 15))
    assert r["previous"]["orders"] == 1 and r["current"]["orders"] == 1


def test_january_compares_with_december(db_session, chai):
    paid_order(db_session, ist(2026, 12, 5, 10), [(chai, 1)])
    r = compare(db_session, "this_month_vs_last_month", ist(2027, 1, 10, 12))
    assert r["previous"]["orders"] == 1
    assert r["previous"]["period"] == "Last month (December 2026)"


def test_defaults_to_the_application_clock(db_session, frozen_clock):
    # Frozen at 22:07 UTC on 20 Sep, which is 21 Sep in IST.
    assert compare(db_session, "today_vs_yesterday")["current"]["period"] == "2026-09-21"


def test_dine_in_is_dine_in_items_before_gst(db_session):
    parcel_dish = make_dish(db_session, "Parcel dish", "Mains", price_paise=10000)
    table_dish = make_dish(db_session, "Table dish", "Mains", price_paise=20000)
    order = paid_order(db_session, ist(2026, 9, 20), [(parcel_dish, 1), (table_dish, 1)], gst_paise=1500)
    order.order_items[0].is_parcel = True
    db_session.commit()

    r = json.loads(get_parcel_vs_dinein_tool(db_session))
    assert r["parcel"]["revenue_rupees"] == 10000
    assert r["dine_in"]["revenue_rupees"] == 20000
    assert r["parcel"]["revenue_percentage"] == 33.33
    assert r["dine_in"]["revenue_percentage"] == 66.67
    # The one mixed order counts on both sides, so each average is right.
    assert r["parcel"]["order_count"] == 1 and r["dine_in"]["order_count"] == 1
    assert r["dine_in"]["avg_order_value_rupees"] == 20000


def test_no_sales_is_zero_on_both_sides(db_session):
    r = json.loads(get_parcel_vs_dinein_tool(db_session))
    assert set(r["parcel"].values()) == {0} and set(r["dine_in"].values()) == {0}


def test_comparison_caption_says_both_sides_stop_at_the_same_point():
    data = {
        "current": {"revenue_rupees": 900},
        "previous": {"revenue_rupees": 600},
        "change": {"revenue_change_rupees": 300, "revenue_change_percentage": 50, "orders_change": 2},
    }
    assert "against ₹600 by the same point before" in caption_for("compare_periods", data, "", None)


@pytest.mark.parametrize(
    "report_id, first, second",
    [
        ("parcel_vs_dinein", "dine_in", "parcel"),
        ("veg_vs_nonveg", "vegetarian", "non_vegetarian"),
        ("beverage_vs_food", "food", "beverages"),
    ],
)
def test_split_captions_say_before_gst(report_id, first, second):
    data = {
        first: {"revenue_rupees": 200, "revenue_percentage": 66.67},
        second: {"revenue_rupees": 100, "revenue_percentage": 33.33},
    }
    assert "of sales before GST" in caption_for(report_id, data, "", None)


def test_first_sale_against_nothing_is_up_without_a_percentage(db_session, chai):
    paid_order(db_session, ist(2026, 9, 20, 9), [(chai, 1)])
    r = compare(db_session, "today_vs_yesterday", ist(2026, 9, 20, 10))
    assert r["trend"] == "up"
    caption = caption_for("compare_periods", normalize_money(r, "get_time_comparison"), "", None)
    assert caption.startswith("Revenue is up ₹30: ₹30 against ₹0")
    assert "%" not in caption


def test_no_sales_on_either_side_is_flat(db_session):
    assert compare(db_session, "today_vs_yesterday", ist(2026, 9, 20, 10))["trend"] == "flat"


def test_parcel_split_counts_orders_once_and_only_paid_ones_in_range(db_session):
    a = make_dish(db_session, "Dish A", "Mains", price_paise=10000)
    b = make_dish(db_session, "Dish B", "Mains", price_paise=20000)
    mixed = paid_order(db_session, ist(2026, 9, 20), [(a, 1), (b, 1), (b, 1)])
    mixed.order_items[0].is_parcel = True
    paid_order(db_session, ist(2026, 9, 20), [(a, 1)], status=OrderStatus.ACTIVE)
    paid_order(db_session, ist(2026, 9, 18), [(a, 1)])
    db_session.commit()

    r = json.loads(get_parcel_vs_dinein_tool(db_session, "2026-09-19T18:30:00", "2026-09-20T18:29:59"))
    assert r["dine_in"]["order_count"] == 1 and r["dine_in"]["revenue_rupees"] == 40000
    assert r["dine_in"]["avg_order_value_rupees"] == 40000
    assert r["parcel"]["order_percentage"] == 100 and r["dine_in"]["order_percentage"] == 100
