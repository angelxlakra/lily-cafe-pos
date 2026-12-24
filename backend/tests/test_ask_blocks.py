"""What each block says and shows, on hand-worked sales."""

from datetime import date

import pytest

from app.ask import blocks as blocks_module
from app.ask.blocks import prepare, run_block
from app.ask.service import ask
from app.models.models import OrderStatus
from tests.ask_helpers import ist, make_dish, paid_order
from tests.ask_plans import PREVIOUS, FakeRouter, block, dates, month, named, on, plan, scope, side

NOW = ist(2026, 12, 22, 15)  # a Tuesday, 3 pm
LAST_WEEK = named("last_week")  # 14–20 Dec


@pytest.fixture
def db(db_session):
    # The records begin well before anything these tests compare.
    old = make_dish(db_session, "Old Dish", "Old")
    old.is_available = False
    paid_order(db_session, ist(2025, 1, 5), [(old, 1)])
    return db_session


@pytest.fixture
def unit(db):
    """A ₹1 dish, so a quantity is also an amount."""
    return make_dish(db, "Unit", "Units", price_paise=100)


def answer(db, *blocks, now=NOW):
    return ask(db, "q", FakeRouter(plan(*blocks)), now=now, blocks=True)


def only(db, item, now=NOW):
    """One block on its own, before the page adds anything to it."""
    (ready,) = prepare(db, [item], now)
    found = run_block(db, ready, now)
    assert found.error is None
    return found


def sell(db, when, dish, quantity, **extra):
    return paid_order(db, when, [(dish, quantity)], **extra)


# ----------------------------------------------------------------------
# Sentences
# ----------------------------------------------------------------------


def test_two_periods_sentence(db, unit):
    sell(db, ist(2026, 12, 15), unit, 71000)
    sell(db, ist(2026, 12, 8), unit, 80000)
    says = "Sales were ₹71,000, down 11% on the week before."
    assert only(db, block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS)).caption == says
    both = block("compare", side_a=side(dates("2026-12-07", "2026-12-13")), side_b=side(LAST_WEEK))
    assert only(db, both).caption == says


def test_one_period_sentence_names_the_highest_day(db, unit):
    sell(db, ist(2026, 12, 14), unit, 55000)
    sell(db, ist(2026, 12, 19), unit, 16000)
    sell(db, ist(2026, 12, 15), unit, 100)
    got = only(db, block("trend", measure="sales", period=LAST_WEEK)).caption
    assert got == "Sales were ₹71,100 last week. Monday 14 Dec was highest, at ₹55,000."


def test_scopes_sentence(db):
    ramen = make_dish(db, "Chicken Ramen", "Ramen", price_paise=100)
    bibimbap = make_dish(db, "Chicken Bibimbap", "Rice", price_paise=100)
    sell(db, ist(2026, 12, 2), ramen, 53000)
    sell(db, ist(2026, 12, 3), bibimbap, 41000)
    versus = block("compare", side_a=side(None, "dish", "Chicken Bibimbap"), side_b=side(None, "dish", "Chicken Ramen"))
    assert only(db, versus).caption == (
        "Chicken Ramen is ahead of Chicken Bibimbap: ₹53,000 against ₹41,000 so far in December."
    )
    sell(db, ist(2026, 12, 4), bibimbap, 12000)
    assert only(db, versus).caption == (
        "Chicken Bibimbap and Chicken Ramen are level at ₹53,000 so far in December."
    )


def test_ranking_sentences(db):
    ramen = make_dish(db, "Chicken Ramen", "Ramen")
    wedges = make_dish(db, "Potato Wedges", "Snacks")
    sell(db, ist(2026, 11, 20), ramen, 212)
    sell(db, ist(2026, 11, 20), wedges, 41)
    sell(db, ist(2026, 10, 20), ramen, 200)
    sell(db, ist(2026, 10, 20), wedges, 64)
    november = {"by": "dish", "period": month(11)}
    assert only(db, block("ranking", order="top", **november)).caption == (
        "Chicken Ramen sold best in November 2026: 212 portions."
    )
    assert only(db, block("ranking", order="bottom", **november)).caption == (
        "Potato Wedges sold least in November 2026: 41 portions."
    )
    falling = block("ranking", order="falling", compare_to=PREVIOUS, **november)
    assert only(db, falling).caption == "Potato Wedges fell the most, from 64 portions to 41."
    rising = block("ranking", order="rising", compare_to=PREVIOUS, **november)
    assert only(db, rising).caption == "Chicken Ramen rose the most, from 200 portions to 212."
    sell(db, ist(2026, 11, 21), wedges, 30)
    assert only(db, falling).caption == "No dish fell in this period."


def test_report_keeps_its_caption(db, unit):
    sell(db, ist(2026, 12, 22, 10), unit, 500)
    found = only(db, block("report", report="sales_summary"))
    assert found.report_id == "sales_summary"
    assert found.caption.startswith("₹500 from 1 paid order today")
    assert found.period_label == "Today, Tue 22 Dec"


def test_the_measure_and_scope_are_named(db):
    chai = make_dish(db, "Chai", "Tea", beverage=True, price_paise=1000)
    for day, orders in ((15, 3), (8, 6)):
        for hour in range(orders):
            sell(db, ist(2026, 12, day, 10 + hour), chai, 2)
    compared = {"period": LAST_WEEK, "compare_to": PREVIOUS}
    says = {
        ("sales", "beverages"): "Beverages sales were ₹60, down 50% on the week before.",
        ("orders", "all"): "Orders were 3, down 50% on the week before.",
        ("quantity", "all"): "Portions sold were 6, down 50% on the week before.",
        ("average_order", "all"): "The average order was about the same as the week before (₹20 against ₹20).",
    }
    for (measure, kind), sentence in says.items():
        assert only(db, block("trend", measure=measure, scope=scope(kind), **compared)).caption == sentence


def test_running_month_says_by_the_same_point(db, unit):
    sell(db, ist(2026, 12, 2), unit, 200)
    sell(db, ist(2026, 11, 2), unit, 100)
    sell(db, ist(2026, 11, 28), unit, 900)  # after the same point: not counted
    found = only(db, block("trend", measure="sales", compare_to=PREVIOUS))
    assert found.caption == "Sales were ₹200, up 100% on the month before by the same point."
    assert found.compare_label == "1–22 Nov 2026, up to 3 pm"


@pytest.mark.parametrize(
    ("period", "compare_to", "words"),
    [
        (on("2026-12-15"), PREVIOUS, "the same day a week earlier"),
        (on("2026-12-15"), on("2026-12-14"), "the day before"),
        (dates("2026-12-05", "2026-12-15"), PREVIOUS, "the 11 days before"),
        (month(12, 2025), month(8, 2025), "August 2025"),
    ],
)
def test_the_earlier_period_is_named(db, unit, period, compare_to, words):
    for day in (ist(2026, 12, 15), ist(2026, 12, 14), ist(2026, 12, 8), ist(2026, 12, 1), ist(2025, 12, 2), ist(2025, 8, 3)):
        sell(db, day, unit, 100)
    for day in (ist(2026, 12, 15, 13), ist(2025, 12, 2, 13)):
        sell(db, day, unit, 900)
    assert f" on {words}." in only(db, block("trend", measure="sales", period=period, compare_to=compare_to)).caption


def test_three_percent_is_the_same(db, unit):
    sell(db, ist(2026, 12, 15), unit, 97)
    sell(db, ist(2026, 12, 8), unit, 100)
    result = answer(
        db,
        block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS),
        block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13"))),
    )
    assert result.headline == "Sales were about the same as the week before (₹97 against ₹100)."
    assert "down" not in result.model_dump_json()


# ----------------------------------------------------------------------
# Figures
# ----------------------------------------------------------------------


def test_mixed_scopes_share_a_basis(db):
    chai = make_dish(db, "Chai", "Tea", beverage=True, price_paise=10000)
    sell(db, ist(2026, 12, 15), chai, 1, gst_paise=500)
    found = only(db, block("compare", side_a=side(LAST_WEEK), side_b=side(LAST_WEEK, "beverages")))
    sales = found.data["rows"][0]
    assert (sales["a"], sales["b"], found.data["basis"]) == (100, 100, "before GST")
    whole = only(db, block("trend", measure="sales", period=LAST_WEEK))
    assert (whole.data["total"], whole.data["basis"]) == (105, "incl GST")
    assert only(db, block("trend", measure="orders", period=LAST_WEEK)).data["basis"] is None


@pytest.mark.parametrize(
    ("period", "bucket", "points"),
    [
        (LAST_WEEK, "day", 7),
        (dates("2026-10-01", "2026-11-04"), "day", 35),
        (dates("2026-10-01", "2026-11-05"), "week", 6),
        (named("this_year"), "month", 12),
    ],
)
def test_trend_buckets(db, unit, period, bucket, points):
    sell(db, ist(2026, 11, 2), unit, 5)
    data = only(db, block("trend", measure="sales", period=period)).data
    assert (data["bucket"], len(data["points"])) == (bucket, points)
    assert sum(p["value"] for p in data["points"]) == data["total"]


def test_trend_lines_up_by_position_and_pads_with_null(db, unit):
    sell(db, ist(2026, 10, 1), unit, 10)
    sell(db, ist(2026, 9, 1), unit, 7)
    found = only(db, block("trend", measure="sales", period=month(10), compare_to=month(9)))
    first, last = found.data["points"][0], found.data["points"][-1]
    assert first == {
        "date": "2026-10-01", "label": "Thu 1 Oct", "value": 10, "previous": 7, "previous_date": "2026-09-01",
    }
    assert (last["date"], last["value"], last["previous"], last["previous_date"]) == ("2026-10-31", 0, None, None)
    assert found.data["previous_total"] == 7
    assert "Thu 1 Oct" in found.data["summary"]


def test_sales_trend_carries_how_it_adds_up(db, unit):
    sell(db, ist(2026, 12, 15), unit, 100)
    sell(db, ist(2026, 12, 16), unit, 300)
    sell(db, ist(2026, 12, 8), unit, 90)
    compared = {"period": LAST_WEEK, "compare_to": PREVIOUS}
    data = only(db, block("trend", measure="sales", **compared)).data
    assert data["adds_up"] == {
        "now": {"orders": 2, "average_order": 200, "sales": 400},
        "before": {"orders": 1, "average_order": 90, "sales": 90},
    }
    assert only(db, block("trend", measure="sales", scope=scope("food"), **compared)).data["adds_up"] is None


def test_unequal_months_add_an_average_per_trading_day(db, unit):
    for day in (1, 2):
        sell(db, ist(2026, 10, day), unit, 100)
    sell(db, ist(2026, 9, 1), unit, 150)
    found = only(db, block("compare", side_a=side(month(10)), side_b=side(month(9))))
    assert found.data["sides"] == ["October 2026", "September 2026"]
    sales, orders = found.data["per_day"]
    assert (sales["a"], sales["b"], orders["a"], orders["b"]) == (100, 150, 1, 1)
    equal = block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13")))
    sell(db, ist(2026, 12, 15), unit, 1)
    assert only(db, equal).data["per_day"] is None


def test_nothing_earlier_has_no_percentage(db, unit):
    sell(db, ist(2026, 12, 15), unit, 100)
    found = only(db, block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13"))))
    assert found.data["rows"][0]["change_pct"] is None
    assert "No earlier sales to compare with" in found.data["notes"]
    assert found.caption == "Sales were ₹100. There were no sales the week before."


def test_ranking_figures(db):
    ramen, chai = make_dish(db, "Ramen", "Meals", price_paise=30000), make_dish(db, "Chai", "Tea", price_paise=2000)
    make_dish(db, "Never Sold", "Meals")
    sell(db, ist(2026, 12, 15), ramen, 2)
    sell(db, ist(2026, 12, 15), chai, 9)
    sell(db, ist(2026, 12, 8), chai, 5)

    def rows(**fields):
        return only(db, block("ranking", period=LAST_WEEK, **fields)).data["rows"]

    assert [r["name"] for r in rows(by="dish", order="top")] == ["Chai", "Ramen"]  # by portions
    assert [r["name"] for r in rows(by="category", order="top")] == ["Meals", "Tea"]  # by sales
    assert [(r["name"], r["quantity"]) for r in rows(by="dish", order="bottom")] == [("Ramen", 2), ("Chai", 9)]
    assert [r["name"] for r in rows(by="dish", order="unsold")] == ["Never Sold"]
    assert [r["name"] for r in rows(by="dish", order="top", scope=scope("category", "Tea"))] == ["Chai"]
    assert rows(by="dish", order="top", limit=1, compare_to=PREVIOUS) == [
        {"name": "Chai", "quantity": 9, "sales": 180, "orders": 1, "previous_quantity": 5, "previous_sales": 100}
    ]


def test_falling_is_only_what_fell_biggest_drop_first(db):
    dishes = {name: make_dish(db, name, "Meals") for name in ("Small Drop", "Big Drop", "Gone", "Rose")}
    for name, before, after in (("Small Drop", 5, 4), ("Big Drop", 20, 5), ("Gone", 7, 0), ("Rose", 1, 9)):
        sell(db, ist(2026, 12, 8), dishes[name], before)
        if after:
            sell(db, ist(2026, 12, 15), dishes[name], after)
    found = only(db, block("ranking", by="dish", order="falling", period=LAST_WEEK, compare_to=PREVIOUS))
    assert [r["name"] for r in found.data["rows"]] == ["Big Drop", "Gone", "Small Drop"]
    assert found.data["basis"] == "before GST"


def test_same_figure_everywhere(db, unit):
    for day, amount in ((14, 100), (17, 250), (20, 75)):
        sell(db, ist(2026, 12, day), unit, amount, gst_paise=505)
    card = only(db, block("report", report="sales_summary", period=LAST_WEEK)).data["total_revenue_rupees"]
    trend = only(db, block("trend", measure="sales", period=LAST_WEEK)).data
    versus = only(db, block("compare", side_a=side(LAST_WEEK), side_b=side(month(11)))).data
    assert card == trend["total"] == round(sum(p["value"] for p in trend["points"]), 2) == versus["rows"][0]["a"]


# ----------------------------------------------------------------------
# Honest edges
# ----------------------------------------------------------------------


def test_no_sales_yet_today(db, unit):
    sell(db, ist(2026, 12, 15, 11), unit, 500)
    result = answer(
        db,
        block("compare", side_a=side(named("today")), side_b=side(on("2026-12-15"))),
        block("trend", measure="sales", period=named("today"), compare_to=PREVIOUS),
    )
    assert result.headline == "No sales yet today."
    text = result.model_dump_json()
    assert "100%" not in text
    assert "-100" not in text


def test_an_empty_period_is_said_plainly(db):
    make_dish(db, "Chai", "Tea")
    assert only(db, block("trend", measure="sales", period=LAST_WEEK)).caption == "No sales last week."
    assert only(db, block("ranking", by="dish", order="top", period=LAST_WEEK)).caption == "Nothing was sold last week."
    assert only(db, block("ranking", by="dish", order="unsold", period=LAST_WEEK)).caption == (
        "1 dish on the menu didn't sell last week."
    )


def test_records_start_note(db_session):
    dish = make_dish(db_session, "Chai", "Tea")
    sell(db_session, ist(2025, 11, 10), dish, 1)
    sell(db_session, ist(2025, 12, 10), dish, 1)
    for found in (
        only(db_session, block("trend", measure="sales", period=month(12, 2025), compare_to=PREVIOUS)),
        only(db_session, block("compare", side_a=side(month(12, 2025)), side_b=side(month(11, 2025)))),
    ):
        assert "Records start 10 Nov 2025" in found.data["notes"]


def test_overlap_note(db, unit):
    sell(db, ist(2026, 12, 21), unit, 1)
    found = only(db, block("compare", side_a=side(named("this_week")), side_b=side(named("this_month"))))
    assert "These periods overlap" in found.data["notes"]


def test_open_orders_are_mentioned_not_counted(db, unit):
    sell(db, ist(2026, 12, 22, 11), unit, 10)
    sell(db, ist(2026, 12, 22, 14), unit, 99, status=OrderStatus.ACTIVE)
    found = only(db, block("trend", measure="sales", compare_to=PREVIOUS))
    assert found.data["total"] == 10
    assert "1 open order isn't counted yet" in found.data["notes"]
    assert only(db, block("trend", measure="sales", period=LAST_WEEK)).data["notes"] == []


def test_one_block_has_a_caption_and_several_have_a_headline(db, unit):
    sell(db, ist(2026, 12, 15), unit, 100)
    versus = block("compare", side_a=side(LAST_WEEK), side_b=side(named("this_week")))
    alone = answer(db, versus)
    assert alone.headline is None
    assert alone.blocks[0].caption
    several = answer(db, versus, block("trend", measure="orders", period=LAST_WEEK))
    assert several.headline == alone.blocks[0].caption
    assert [b.caption for b in several.blocks] == [None, None]


def test_one_failed_block_doesnt_lose_the_others(db, unit, monkeypatch):
    sell(db, ist(2026, 12, 15), unit, 100)

    def broken(*_):
        raise RuntimeError("boom")

    monkeypatch.setitem(blocks_module._RUN, "ranking", broken)
    trend = block("trend", measure="sales", period=LAST_WEEK)
    ranking = block("ranking", by="dish", order="top", period=LAST_WEEK)
    result = answer(db, ranking, trend)
    assert [b.error for b in result.blocks] == ["This part couldn't load.", None]
    assert result.blocks[0].title == "Best selling dishes"
    assert result.headline.startswith("Sales were ₹100")


# ----------------------------------------------------------------------
# The plan as run
# ----------------------------------------------------------------------


def test_the_plan_comes_back_with_real_dates_and_runs_the_same_again(db, unit):
    make_dish(db, "Masala Chai", "Tea")
    first = answer(
        db,
        block("trend", measure="sales", scope=scope("dish", "masala chai"), compare_to=PREVIOUS),
        block("compare", side_a=side(named("this_week")), side_b=side(month(11))),
        block("report", report="cash_counter"),
        block("report", report="inventory_status"),
        block("trend", measure="sales", period=named("all_time")),
    )
    text = first.plan.model_dump_json()
    assert "previous" not in text
    assert "this_" not in text
    trend, versus, cash, stock, everything = first.plan.blocks
    assert trend.scope.name == "Masala Chai"
    assert (trend.period.start, trend.period.end) == ("2026-12-01", "2026-12-22")
    assert (trend.compare_to.start, trend.compare_to.end) == ("2026-11-01", "2026-11-22")
    assert cash.period.date == "2026-12-22"
    assert stock.period is None
    assert everything.period.name == "all_time"
    assert prepare(db, first.plan.blocks, NOW)[0].compare_to == prepare(db, [trend], NOW)[0].compare_to
    again = answer(db, *first.plan.blocks)
    assert again.plan == first.plan
    assert again.blocks[1].compare_label == first.blocks[1].compare_label
    # The next morning it still means the same days.
    tomorrow = prepare(db, first.plan.blocks, ist(2026, 12, 23, 9))[0]
    assert (tomorrow.period.end_day, tomorrow.compare_to.end_day) == (date(2026, 12, 22), date(2026, 11, 22))


def test_unlike_periods_stay_whole_when_run_again(db, unit):
    """As run, both are plain dates; the finished month must not be cut to two days."""
    sell(db, ist(2026, 12, 21), unit, 10)
    sell(db, ist(2026, 11, 20), unit, 50)
    first = answer(db, block("compare", side_a=side(named("this_week")), side_b=side(month(11))))
    again = answer(db, *first.plan.blocks)
    assert first.blocks[0].data["rows"][0]["b"] == 50
    assert again.blocks[0].data == first.blocks[0].data


def test_the_same_block_said_two_ways_runs_once(db, unit):
    sell(db, ist(2026, 12, 2), unit, 10)
    result = answer(
        db, block("trend", measure="orders", period=named("this_month")), block("trend", measure="orders", period=month(12))
    )
    assert len(result.blocks) == len(result.plan.blocks) == 1
    assert result.blocks[0].caption


# ----------------------------------------------------------------------
# Cases that are easy to get wrong
# ----------------------------------------------------------------------


def test_two_dishes_on_the_same_days_have_no_period_notes(db):
    chai, coffee = make_dish(db, "Chai", "Tea"), make_dish(db, "Coffee", "Tea")
    sell(db, ist(2026, 12, 2), chai, 1)
    data = only(db, block("compare", side_a=side(None, "dish", "Chai"), side_b=side(None, "dish", "Coffee"))).data
    assert (data["sides"], data["notes"], data["per_day"]) == (["Chai", "Coffee"], [], None)
    assert coffee.name == "Coffee"


def test_a_different_dish_and_a_different_month_are_both_named(db):
    chai, coffee = (make_dish(db, n, "Tea", price_paise=100) for n in ("Chai", "Coffee"))
    sell(db, ist(2026, 10, 2), chai, 50)
    sell(db, ist(2026, 11, 2), coffee, 20)
    found = only(
        db, block("compare", side_a=side(month(10), "dish", "Chai"), side_b=side(month(11), "dish", "Coffee"))
    )
    assert found.caption == "Chai in October 2026 was ahead of Coffee in November 2026: ₹50 against ₹20."
    assert found.data["sides"] == ["Chai, October 2026", "Coffee, November 2026"]


def test_unsold_dishes_are_counted_before_the_list_is_cut(db):
    for n in range(12):
        make_dish(db, f"Dish {n}", "Meals")
    found = only(db, block("ranking", by="dish", order="unsold", period=LAST_WEEK, limit=3))
    assert len(found.data["rows"]) == 12  # none sold less than another, so none is left off
    assert found.caption == "12 dishes on the menu didn't sell last week."


def test_sold_least_is_only_what_is_on_the_menu_and_sold(db):
    """Dishes with no sales, and one sold once before it was switched off, used to push out the real answer."""
    slow, steady, off = (make_dish(db, name, "Meals") for name in ("Slow", "Steady", "Switched Off"))
    make_dish(db, "Never Ordered", "Meals")
    for dish, portions in ((slow, 2), (steady, 9), (off, 1)):
        sell(db, ist(2026, 12, 15), dish, portions)
    off.is_available = False
    db.commit()

    least = only(db, block("ranking", by="dish", order="bottom", period=LAST_WEEK))
    assert [r["name"] for r in least.data["rows"]] == ["Slow", "Steady"]
    assert least.caption == "Slow sold least last week: 2 portions."
    assert "1 dish on the menu didn't sell" in least.data["notes"]
    assert "1 dish that sold is off the menu now, so it isn't listed" in least.data["notes"]

    none = only(db, block("ranking", by="dish", order="unsold", period=LAST_WEEK))
    assert [r["name"] for r in none.data["rows"]] == ["Never Ordered"]
    assert none.data["notes"] == []


def test_only_dishes_now_off_the_menu_sold(db, unit):
    sell(db, ist(2026, 12, 15), unit, 1)
    unit.is_available = False
    db.commit()
    found = only(db, block("ranking", by="dish", order="bottom", period=LAST_WEEK))
    assert found.caption == "Nothing on the menu sold last week."


def test_when_everything_sold(db, unit):
    sell(db, ist(2026, 12, 15), unit, 1)
    found = only(db, block("ranking", by="dish", order="unsold", period=LAST_WEEK))
    assert found.caption == "Everything on the menu sold last week."


def test_categories_are_ranked_and_described_in_rupees(db):
    meals, tea = make_dish(db, "Ramen", "Meals", price_paise=30000), make_dish(db, "Chai", "Tea", price_paise=2000)
    sell(db, ist(2026, 12, 15), meals, 2)
    sell(db, ist(2026, 12, 15), tea, 9)
    sell(db, ist(2026, 12, 8), tea, 5)
    top = block("ranking", by="category", order="top", period=LAST_WEEK)
    assert only(db, top).caption == "Meals sold best last week: ₹600."
    rising = block("ranking", by="category", order="rising", period=LAST_WEEK, compare_to=PREVIOUS)
    assert only(db, rising).caption == "Meals rose the most, from ₹0 to ₹600."


def test_the_later_period_can_be_the_shorter_one(db, unit):
    sell(db, ist(2026, 2, 1), unit, 10)
    sell(db, ist(2026, 1, 31), unit, 7)
    points = only(db, block("trend", measure="sales", period=month(2), compare_to=month(1))).data["points"]
    assert len(points) == 31
    assert points[-1] == {
        "date": None, "label": "Sat 31 Jan", "value": None, "previous": 7, "previous_date": "2026-01-31",
    }


def test_weeks_line_up_with_weeks_of_the_same_length(db, unit):
    # 1 Oct 2026 is a Thursday, so the first "week" is four days long on both sides.
    period, before = dates("2026-10-01", "2026-11-09"), dates("2026-08-22", "2026-09-30")
    for day in (22, 23, 24, 25, 26):
        sell(db, ist(2026, 8, day), unit, 10)
    points = only(db, block("trend", measure="sales", period=period, compare_to=before)).data["points"]
    assert [(p["date"], p["previous_date"], p["previous"]) for p in points[:2]] == [
        ("2026-10-01", "2026-08-22", 40), ("2026-10-05", "2026-08-26", 10),
    ]


def test_one_day_names_no_highest_day(db, unit):
    sell(db, ist(2026, 12, 22, 9), unit, 5)
    assert only(db, block("trend", measure="sales", period=named("today"))).caption == "Sales were ₹5 today."


def test_per_day_uses_the_days_the_cafe_traded_not_the_days_a_dish_sold(db, unit):
    chai = make_dish(db, "Chai", "Tea", price_paise=100)
    sell(db, ist(2026, 10, 1), chai, 100)
    sell(db, ist(2026, 10, 2), unit, 1)
    sell(db, ist(2026, 9, 1), chai, 30)
    found = only(db, block("compare", side_a=side(month(10), "dish", "Chai"), side_b=side(month(9), "dish", "Chai")))
    assert (found.data["per_day"][0]["a"], found.data["per_day"][0]["b"]) == (50, 30)


def test_change_is_a_percentage(db, unit):
    sell(db, ist(2026, 12, 15), unit, 71)
    sell(db, ist(2026, 12, 8), unit, 80)
    both = block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13")))
    row = only(db, both).data["rows"][0]
    assert (row["unit"], row["change"], row["change_pct"]) == ("rupees", -9, -11.25)


def test_an_empty_named_month_reads_as_a_sentence(db, unit):
    sell(db, ist(2025, 12, 2), unit, 100)
    got = only(db, block("trend", measure="sales", period=month(12, 2025), compare_to=month(8, 2025))).caption
    assert got == "Sales were ₹100. There were no sales in August 2025."


def test_the_first_of_a_month_is_still_the_month_before(db, unit):
    now = ist(2026, 12, 1, 15)
    sell(db, ist(2026, 12, 1, 9), unit, 200)
    sell(db, ist(2026, 11, 1, 9), unit, 100)
    found = only(db, block("trend", measure="sales", compare_to=PREVIOUS), now=now)
    assert found.caption == "Sales were ₹200, up 100% on the month before by the same point."


def test_the_next_morning_still_says_by_the_same_point(db, unit):
    sell(db, ist(2026, 12, 2), unit, 200)
    sell(db, ist(2026, 11, 2), unit, 100)
    first = answer(db, block("trend", measure="sales", compare_to=PREVIOUS))
    tomorrow = only(db, first.plan.blocks[0], now=ist(2026, 12, 23, 9))
    assert tomorrow.caption == "Sales were ₹200, up 100% on the month before by the same point."


def test_a_trend_says_how_far_it_moved(db):
    chai = make_dish(db, "Chai", "Tea", price_paise=2000)
    sell(db, ist(2026, 12, 15, 10), chai, 9)
    sell(db, ist(2026, 12, 8, 10), chai, 5)
    trend = block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS)
    assert only(db, trend).data["change_pct"] == 80.0
    # Nothing before, or nothing to compare with: no percentage.
    assert only(db, block("trend", measure="sales", period=LAST_WEEK)).data["change_pct"] is None


@pytest.mark.parametrize(
    ("period", "said"),
    [
        (on("2026-12-15"), "Chai was ahead of Coffee: ₹90 against ₹20 on Tue 15 Dec 2026."),
        (named("this_month"), "Chai is ahead of Coffee: ₹90 against ₹20 so far in December."),
        (named("last_30_days"), "Chai is ahead of Coffee: ₹90 against ₹20 in the last 30 days."),
        (named("all_time"), "Chai is ahead of Coffee: ₹90 against ₹20."),
    ],
)
def test_a_finished_period_is_in_the_past(db, period, said):
    chai, coffee = (make_dish(db, name, "Drinks", price_paise=1000) for name in ("Chai", "Coffee"))
    sell(db, ist(2026, 12, 15, 10), chai, 9)
    sell(db, ist(2026, 12, 15, 10), coffee, 2)
    chosen = block("compare", side_a=side(period, "dish", "Chai"), side_b=side(period, "dish", "Coffee"))
    assert only(db, chosen).caption == said
