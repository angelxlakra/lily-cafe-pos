"""Taps and in-place changes: plans made by code, checked like any other, and never sent to the model."""

import pytest

from app.ask import metrics
from app.ask.blocks import PlanError, prepare
from app.ask.metrics import Scope
from app.ask.router import RouterDecision
from app.ask.service import ask, show
from app.ask.taps import Change, apply_change, controls, page_title, suggestions
from app.models.models import MenuItem
from tests.ask_helpers import ist, make_dish, paid_order
from tests.ask_plans import PREVIOUS, FakeRouter, block, dates, month, named, on, plan, scope, side

NOW = ist(2026, 12, 22, 15)  # a Tuesday, 3 pm
LAST_WEEK = named("last_week")  # 14–20 Dec


@pytest.fixture
def db(db_session):
    chai = make_dish(db_session, "Masala Chai", "Tea", beverage=True)
    make_dish(db_session, "Filter Coffee", "Tea", beverage=True)
    ramen = make_dish(db_session, "Chicken Ramen", "Meals", price_paise=30000)
    paid_order(db_session, ist(2025, 1, 5), [(chai, 1)])
    for when in (ist(2026, 12, 15, 11), ist(2026, 12, 8, 19), ist(2026, 12, 2), ist(2026, 11, 2), ist(2026, 12, 22, 10)):
        paid_order(db_session, when, [(chai, 3), (ramen, 1)])
    return db_session


def shown(db, *blocks, now=NOW, change=None):
    result = show(db, plan(*blocks), change=Change(**change) if change else None, now=now)
    assert result.kind == "answer", result.message
    assert all(b.error is None for b in result.blocks)
    return result


def ready(db, *blocks, now=NOW):
    return prepare(db, list(blocks), now)


def days(period):
    return (period.start_day.isoformat(), period.end_day.isoformat())


def opened(db, tap, now=NOW):
    """What a tap opens, as periods and scope."""
    (first, *_) = prepare(db, tap.plan.blocks, now)
    return first.type, first.measures[0].value, first.scope, days(first.period), days(first.compare_to)


def of(answer, type):
    return next(b for b in answer.blocks if b.type == type)


def tap_in(rows, **match):
    from app.ask.taps import Tap

    row = next(r for r in rows if all(r[k] == v for k, v in match.items()))
    return Tap.model_validate(row["tap"])


# ----------------------------------------------------------------------
# Taps
# ----------------------------------------------------------------------


def test_a_day_opens_against_the_same_weekday_a_week_earlier(db):
    answer = shown(db, block("trend", measure="quantity", scope=scope("beverages"), period=LAST_WEEK))
    tap = tap_in(of(answer, "trend").data["points"], date="2026-12-15")
    week_ago = ("2026-12-08", "2026-12-08")
    assert opened(db, tap) == ("trend", "sales", Scope("beverages"), ("2026-12-15", "2026-12-15"), week_ago)
    assert tap.label == "Beverages, Tue 15 Dec 2026"
    page = shown(db, *tap.plan.blocks)
    assert [b.type for b in page.blocks] == ["trend", "ranking"]
    assert page.title == tap.label


def test_a_week_opens_against_the_same_days_of_the_week_before(db):
    answer = shown(db, block("trend", measure="sales", period=dates("2026-10-01", "2026-12-20")))
    points = of(answer, "trend").data["points"]
    whole, part = (tap_in(points, date=d) for d in ("2026-12-14", "2026-10-01"))
    assert opened(db, whole)[3:] == (("2026-12-14", "2026-12-20"), ("2026-12-07", "2026-12-13"))
    assert opened(db, part)[3:] == (("2026-10-01", "2026-10-04"), ("2026-09-24", "2026-09-27"))


def test_a_month_opens_against_the_month_before(db):
    points = of(shown(db, block("trend", measure="sales", period=named("this_year"))), "trend").data["points"]
    october, december = (tap_in(points, date=d) for d in ("2026-10-01", "2026-12-01"))
    assert opened(db, october)[3:] == (("2026-10-01", "2026-10-31"), ("2026-09-01", "2026-09-30"))
    assert opened(db, december)[3:] == (("2026-12-01", "2026-12-22"), ("2026-11-01", "2026-11-22"))


def test_a_dish_opens_over_the_same_two_periods(db):
    listed = block("ranking", by="dish", order="top", period=LAST_WEEK, compare_to=month(11))
    tap = tap_in(of(shown(db, listed), "ranking").data["rows"], name="Masala Chai")
    november = ("2026-11-01", "2026-11-30")
    assert opened(db, tap) == ("trend", "sales", Scope("dish", "Masala Chai"), ("2026-12-14", "2026-12-20"), november)


def test_a_dish_without_a_second_period_gets_the_one_before(db):
    listed = block("ranking", by="dish", order="top")  # 1–22 Dec
    tap = tap_in(of(shown(db, listed), "ranking").data["rows"], name="Masala Chai")
    assert opened(db, tap)[4] == ("2026-11-01", "2026-11-22")
    for_ever = block("ranking", by="dish", order="top", period=named("all_time"))
    tap = tap_in(of(shown(db, for_ever), "ranking").data["rows"], name="Masala Chai")
    assert tap.plan.blocks[0].compare_to is None


def test_a_category_opens_with_its_dishes(db):
    tap = tap_in(of(shown(db, block("ranking", by="category", order="top")), "ranking").data["rows"], name="Tea")
    page = shown(db, *tap.plan.blocks)
    assert tap.label == "Tea, December so far"
    assert [r["name"] for r in of(page, "ranking").data["rows"]] == ["Masala Chai"]


def test_taps_carry_real_dates(db):
    answer = shown(db, block("trend", measure="sales", compare_to=PREVIOUS), block("ranking", by="dish", order="top"))
    taps = [p["tap"] for p in of(answer, "trend").data["points"]] + [r["tap"] for r in of(answer, "ranking").data["rows"]]
    assert taps
    for tap in filter(None, taps):
        text = RouterDecision.model_validate(tap["plan"]).model_dump_json()
        assert '"named"' not in text
        assert '"previous"' not in text
        prepare(db, RouterDecision.model_validate(tap["plan"]).blocks, NOW)
    # The next morning it still compares with 1–22 November.
    chai = tap_in(of(answer, "ranking").data["rows"], name="Masala Chai")
    assert opened(db, chai, now=ist(2026, 12, 23, 9))[3:] == (("2026-12-01", "2026-12-22"), ("2026-11-01", "2026-11-22"))


# ----------------------------------------------------------------------
# One day, by time of day
# ----------------------------------------------------------------------


def test_one_day_is_shown_by_time_of_day(db):
    data = of(shown(db, block("trend", measure="sales", period=on("2026-12-15"), compare_to=PREVIOUS)), "trend").data
    assert data["bucket"] == "part"
    assert [(p["label"], p["value"], p["previous"]) for p in data["points"]] == [
        ("Before noon", 390, 0), ("12 to 3 pm", 0, 0), ("3 to 6 pm", 0, 0), ("6 to 9 pm", 0, 390), ("After 9 pm", 0, 0),
    ]
    assert all(p["tap"] is None for p in data["points"])


@pytest.mark.parametrize(
    ("hour", "minute", "part"),
    [(0, 0, 0), (11, 59, 0), (12, 0, 1), (14, 59, 1), (15, 0, 2), (18, 0, 3), (20, 59, 3), (21, 0, 4), (23, 59, 4)],
)
def test_parts_split_on_the_indian_hour(db, hour, minute, part):
    dish = make_dish(db, "Late", "Late", price_paise=100)
    paid_order(db, ist(2026, 11, 10, hour, minute), [(dish, 7)], gst_paise=50)
    (one,) = ready(db, block("trend", measure="sales", period=on("2026-11-10")))
    assert [g.totals.sales_paise for g in metrics.by_part(db, one.period)] == [750 if n == part else 0 for n in range(5)]
    narrow = metrics.by_part(db, one.period, Scope("dish", "Late"))
    assert [g.totals.quantity for g in narrow] == [7 if n == part else 0 for n in range(5)]


# ----------------------------------------------------------------------
# Changing in place
# ----------------------------------------------------------------------


def test_changing_the_period_compares_with_the_one_before_it(db):
    first = shown(db, block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS))
    after = shown(db, *first.plan.blocks, change={"period": named("this_month")})
    (trend, listed) = after.plan.blocks
    assert (trend.period.start, trend.compare_to.start, trend.compare_to.end) == ("2026-12-01", "2026-11-01", "2026-11-22")
    assert (listed.period, listed.type) == (trend.period, "ranking")
    assert after.title == "All sales, December so far"


def test_best_and_worst_together_have_no_one_order_to_change(db):
    """Changing it would make both lists the same one."""
    week = named("last_week")
    both = shown(db, block("ranking", by="dish", order="bottom", period=week), block("ranking", by="dish", order="top", period=week))
    assert both.controls.order is None


def test_sold_least_and_unsold_swap_in_place(db):
    make_dish(db, "Never Ordered", "Meals")
    least = shown(db, block("ranking", by="dish", order="bottom", scope=scope("food"), period=named("last_week")))
    assert least.controls.order == "bottom"
    unsold = shown(db, *least.plan.blocks, change={"order": "unsold"})
    assert unsold.controls.order == "unsold"
    assert unsold.title == "Unsold dishes in Food, last week"
    assert unsold.plan.blocks[0].compare_to is None
    assert unsold.plan.blocks[0].period == least.plan.blocks[0].period


def test_titles_follow_the_change(db):
    first = shown(db, block("ranking", by="dish", order="top"))
    week = shown(db, *first.plan.blocks, change={"period": LAST_WEEK})
    assert week.title == "Best dishes, last week"
    falling = shown(db, *week.plan.blocks, change={"order": "falling"})
    assert falling.title == "Falling dishes, last week"
    assert falling.plan.blocks[0].compare_to.start == "2026-12-07"


def test_changing_the_period_of_two_periods_moves_both(db):
    first = shown(db, block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13"))))
    after = shown(db, *first.plan.blocks, change={"period": named("this_month")})
    (one,) = ready(db, *after.plan.blocks)
    assert [days(s.period) for s in one.sides] == [("2026-12-01", "2026-12-22"), ("2026-11-01", "2026-11-22")]


def test_changing_the_period_of_two_dishes_moves_both_sides(db):
    versus = block("compare", side_a=side(None, "dish", "Masala Chai"), side_b=side(None, "dish", "Filter Coffee"))
    after = shown(db, versus, change={"period": LAST_WEEK})
    (one,) = ready(db, *after.plan.blocks)
    assert {days(s.period) for s in one.sides} == {("2026-12-14", "2026-12-20")}
    assert after.title == "Masala Chai or Filter Coffee?"


def test_changing_the_scope(db):
    first = shown(
        db,
        block("report", report="sales_summary", period=LAST_WEEK),
        block("trend", measure="average_order", period=LAST_WEEK, compare_to=PREVIOUS),
    )
    after = shown(db, *first.plan.blocks, change={"scope": scope("beverages")})
    # The card covers the whole cafe, and part of a bill has no average.
    assert [b.type for b in after.blocks] == ["trend", "ranking"]
    assert (after.plan.blocks[0].measure, after.title) == ("sales", "Beverages, last week")


def test_changing_to_one_dish_lists_the_rest_of_its_category(db):
    first = shown(db, block("trend", measure="sales", compare_to=PREVIOUS))
    after = shown(db, *first.plan.blocks, change={"scope": scope("dish", "Masala Chai")})
    assert [(b.type, b.scope.name) for b in after.plan.blocks] == [("trend", "Masala Chai"), ("ranking", "Tea")]
    back = shown(db, *after.plan.blocks, change={"scope": scope()})
    assert [b.scope.kind for b in back.plan.blocks] == ["all", "all"]


def test_picking_a_dish_on_a_list_opens_the_dish(db):
    after = shown(db, block("ranking", by="dish", order="top"), change={"scope": scope("dish", "Masala Chai")})
    assert (after.plan.blocks[0].type, after.title) == ("trend", "Masala Chai, December so far")


def test_changing_the_dish_of_a_dish_card(db):
    card = block("report", report="dish_details", dish="masala chai")
    after = shown(db, card, change={"scope": scope("dish", "Filter Coffee")})
    assert after.blocks[0].dish == "Filter Coffee"
    assert shown(db, card, change={"scope": scope("beverages")}).plan.blocks[0].type == "trend"


def test_changing_one_side(db):
    versus = block("compare", side_a=side(None, "dish", "Masala Chai"), side_b=side(None, "dish", "Filter Coffee"))
    after = shown(db, versus, change={"side_b": scope("dish", "Chicken Ramen")})
    assert after.title == "Masala Chai or Chicken Ramen?"
    after = shown(db, versus, change={"side_a": scope("dish", "Chicken Ramen")})
    assert after.title == "Chicken Ramen or Filter Coffee?"


def test_changing_the_measure(db):
    first = shown(db, block("trend", measure="sales", compare_to=PREVIOUS))
    after = shown(db, *first.plan.blocks, change={"measure": "quantity"})
    assert (of(after, "trend").data["unit"], after.controls.measure) == ("count", "quantity")


def test_changing_what_it_is_compared_with(db):
    first = shown(db, block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS))
    assert first.controls.compare_to == "previous"
    after = shown(db, *first.plan.blocks, change={"compare_to": "four_weeks"})
    assert (after.plan.blocks[0].compare_to.start, after.controls.compare_to) == ("2026-11-16", "four_weeks")
    assert "four weeks earlier" in after.headline
    back = shown(db, *after.plan.blocks, change={"compare_to": "previous"})
    assert back.plan == first.plan


def test_a_change_is_exactly_one_thing():
    with pytest.raises(ValueError):
        Change()
    with pytest.raises(ValueError):
        Change(measure="sales", order="top")


def test_a_change_to_a_plan_that_makes_no_sense_is_refused():
    with pytest.raises(PlanError):
        apply_change(plan(), Change(measure="sales"), NOW)


def test_a_card_for_one_day_says_so(db):
    result = show(db, plan(block("report", report="cash_counter")), change=Change(period=LAST_WEEK), now=NOW)
    assert result.kind == "clarify"
    assert "one day at a time" in result.message


# ----------------------------------------------------------------------
# Which controls there are, and the dish list
# ----------------------------------------------------------------------


def shown_controls(db, *blocks):
    got = controls(ready(db, *blocks), NOW)
    return {name: value for name, value in got.model_dump(mode="json").items() if value is not None}


def test_controls_only_when_they_fit(db):
    assert shown_controls(db, block("report", report="cash_counter")) == {"period": "Today, Tue 22 Dec"}
    assert shown_controls(db, block("report", report="inventory_status")) == {}
    month_trend = shown_controls(db, block("trend", measure="sales", compare_to=PREVIOUS))
    assert month_trend == {"period": "December so far, 1–22 Dec 2026", "scope": scope(), "measure": "sales"}
    chai, coffee = side(None, "dish", "Masala Chai"), side(None, "dish", "Filter Coffee")
    versus = shown_controls(db, block("compare", side_a=chai, side_b=coffee))
    assert versus.keys() == {"period", "sides"}
    assert [s["name"] for s in versus["sides"]] == ["Masala Chai", "Filter Coffee"]
    listed = shown_controls(db, block("ranking", by="dish", order="top"))
    assert listed == {"period": "December so far, 1–22 Dec 2026", "scope": scope(), "order": "top"}
    assert "measure" not in shown_controls(db, block("trend", measure="orders"))
    # Two parts about different days share no period to change.
    both = block("report", report="gst", period=month(10)), block("report", report="cancellations", period=month(11))
    assert shown_controls(db, *both) == {}


def test_dish_list_added_once(db):
    trend, listed = block("trend", measure="sales"), block("ranking", by="category", order="top")
    assert [b.type for b in shown(db, trend).blocks] == ["trend", "ranking"]
    assert [b.type for b in shown(db, block("report", report="cash_counter")).blocks] == ["report"]
    assert [b.type for b in shown(db, trend, listed).blocks] == ["trend", "ranking"]
    per_dish = [
        block("compare", side_a=side(None, "dish", "Masala Chai"), side_b=side(None, "dish", "Filter Coffee")),
        *(block("trend", measure="sales", scope=scope("dish", n)) for n in ("Masala Chai", "Filter Coffee")),
    ]
    assert [b.type for b in shown(db, *per_dish).blocks] == ["compare", "trend", "trend"]


@pytest.mark.parametrize("period", ["today", "last_week"])
def test_a_short_period_against_all_time(db, period):
    page = shown(db, block("trend", measure="sales", period=named(period), compare_to=named("all_time")))
    assert page.controls.compare_to is None


def test_a_list_on_its_own_gets_the_chart_after_it(db):
    page = shown(db, block("ranking", by="dish", order="rising", scope=scope("beverages"), compare_to=PREVIOUS))
    assert [b.type for b in page.blocks] == ["ranking", "trend"]
    listed, chart = page.plan.blocks
    assert (chart.measure, chart.scope, chart.period, chart.compare_to) == (
        "sales", listed.scope, listed.period, listed.compare_to,
    )
    assert page.title == "Rising dishes in Beverages, December so far"
    assert page.headline.startswith("Masala Chai rose")


@pytest.mark.parametrize(
    ("item", "title"),
    [
        (block("trend", measure="sales", period=LAST_WEEK), "All sales, last week"),
        (block("trend", measure="orders", period=LAST_WEEK), "Orders, last week"),
        (block("ranking", by="dish", order="top", scope=scope("beverages")), "Best dishes in Beverages, December so far"),
        (block("ranking", by="category", order="bottom", period=month(10)), "Least sold categories, October 2026"),
        (block("ranking", by="dish", order="unsold", period=month(10)), "Unsold dishes, October 2026"),
        (block("compare", side_a=side(month(10)), side_b=side(month(9))), "All sales, October 2026 and September 2026"),
        (block("report", report="cash_counter"), "Cash counter, today"),
        (block("report", report="inventory_status"), "Stock levels"),
        (block("report", report="dish_details", dish="Masala Chai"), "Masala Chai, December so far"),
        (block("what_changed", period=LAST_WEEK), "What changed, last week"),
        (block("what_changed", period=LAST_WEEK, scope=scope("beverages")), "What changed in Beverages, last week"),
    ],
)
def test_page_titles(db, item, title):
    assert page_title(ready(db, item)) == title


# ----------------------------------------------------------------------
# Nothing to show
# ----------------------------------------------------------------------


def test_closest_becomes_something_to_tap(db):
    result = ask(
        db, "rain", FakeRouter(plan(action="unsupported", message="No weather.", closest=[block("ranking", by="dish", order="top")])),
        now=NOW, blocks=True,
    )
    assert [t.label for t in result.suggestions] == ["Best dishes, December so far"]
    assert shown(db, *result.suggestions[0].plan.blocks)


def test_standard_suggestions_when_nothing_is_close(db):
    bad = [block("trend"), block("trend", measure="sales", scope=scope("dish", "Sushi"))]
    for closest in ([], bad):
        got = suggestions(db, closest, NOW)
        assert [t.label for t in got] == ["Sales today", "Best sellers this month", "Compare this week with last week"]
        for tap in got:
            assert shown(db, *tap.plan.blocks)


# ----------------------------------------------------------------------
# Endpoint
# ----------------------------------------------------------------------


@pytest.fixture
def post(client, owner_headers, db, monkeypatch):
    """No model configured at all."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    return lambda headers=owner_headers, **body: client.post("/api/v1/ask", json=body, headers=headers)


def as_json(*blocks):
    return plan(*blocks).model_dump(mode="json")


def test_plan_skips_the_model(post):
    response = post(plan=as_json(block("trend", measure="sales")), change={"measure": "quantity"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["kind"], body["controls"]["measure"]) == ("answer", "quantity")
    assert post(question="sales").status_code == 503


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "q", "plan": as_json(block("trend", measure="sales"))},
        {"question": "q", "change": {"measure": "sales"}},
        {"plan": as_json(block("trend", measure="sales")), "change": {}},
        {"plan": {"action": "answer"}},
    ],
)
def test_malformed_requests_are_refused(post, body):
    assert post(**body).status_code == 422


def test_a_tampered_plan_is_refused_like_a_bad_model_plan(post):
    body = post(plan=as_json(block("trend", measure="sales", by="dish"))).json()
    assert (body["kind"], len(body["suggestions"])) == ("unsupported", 3)


def test_plans_are_for_the_owner_only(post, auth_headers):
    assert post(headers=auth_headers, plan=as_json(block("trend", measure="sales"))).status_code == 403


def test_a_question_is_its_own_title(db):
    result = ask(db, "how were sales", FakeRouter(plan(block("trend", measure="sales"))), now=NOW, blocks=True)
    assert result.title == "how were sales"


# ----------------------------------------------------------------------
# What changed
# ----------------------------------------------------------------------


@pytest.fixture
def week(db):
    """Two weeks of the same trade, but for a poor Tuesday the 15th."""
    chai, ramen = (db.query(MenuItem).filter_by(name=n).one() for n in ("Masala Chai", "Chicken Ramen"))
    for n in range(14):
        day = 7 + n
        for hour in (10, 13, 13, 19):
            if day != 15 or hour == 10:
                paid_order(db, ist(2026, 12, day, hour), [(chai, 2), (ramen, 2)])
    return db


WHY = (
    block("trend", measure="sales", period=LAST_WEEK, compare_to=PREVIOUS),
    block("what_changed", period=LAST_WEEK, compare_to=PREVIOUS),
)


def types(answer):
    return [b.type for b in answer.blocks]


def test_what_changed_on_the_page(week):
    answer = shown(week, *WHY)
    assert types(answer) == ["trend", "what_changed", "ranking"]
    part = of(answer, "what_changed")
    assert (part.title, part.period_label, part.data["verdict"]) == ("What changed", "Last week, 14–20 Dec 2026", "changed")
    assert part.data["lines"][0]["kind"] == "orders"
    assert part.data["lines"][0]["tap"] is None


def test_what_changed_opens_the_day_it_names(week):
    rows = of(shown(week, *WHY), "what_changed").data["lines"]
    tap = tap_in(rows, kind="weekday")
    assert tap.label == "All sales, Tue 15 Dec 2026"
    assert opened(week, tap) == ("trend", "sales", metrics.ALL, ("2026-12-15",) * 2, ("2026-12-08",) * 2)


def test_what_changed_opens_the_dish_it_names(week):
    chai = week.query(MenuItem).filter_by(name="Masala Chai").one()
    for day in range(7, 14):
        paid_order(week, ist(2026, 12, day, 16), [(chai, 60)])
    rows = of(shown(week, *WHY), "what_changed").data["lines"]
    dish = ("trend", "sales", Scope("dish", "Masala Chai"), ("2026-12-14", "2026-12-20"), ("2026-12-07", "2026-12-13"))
    assert opened(week, tap_in(rows, kind="dish")) == dish
    assert next(r for r in rows if r["kind"] == "time")["tap"] is None


def test_what_changed_uses_the_usual_periods(week):
    (part,) = ready(week, block("what_changed"))
    assert days(part.period) == ("2026-12-01", "2026-12-22")
    assert days(part.compare_to) == ("2026-11-01", "2026-11-22")
    assert part.scope == metrics.ALL


def test_what_changed_on_its_own_gets_the_chart_before_it(week):
    answer = shown(week, WHY[1])
    assert types(answer) == ["trend", "what_changed", "ranking"]
    assert answer.headline.startswith("Sales were")


def test_what_changed_after_two_periods(week):
    pair = block("compare", side_a=side(LAST_WEEK), side_b=side(dates("2026-12-07", "2026-12-13")))
    answer = shown(week, pair, WHY[1])
    assert types(answer) == ["compare", "what_changed"]
    changed = show(week, answer.plan, change=Change(period=named("last_month")), now=NOW)
    a, b = changed.plan.blocks
    assert (a.side_a.period, a.side_b.period) == (b.period, b.compare_to)


def test_what_changed_goes_the_same_way_as_the_comparison(week):
    # The comparison turns itself round to run forwards, so the note has to as well.
    early, late = dates("2026-12-07", "2026-12-13"), LAST_WEEK
    pair = block("compare", side_a=side(early), side_b=side(late))
    answer = shown(week, pair, block("what_changed", period=early, compare_to=late))
    a, b = answer.plan.blocks
    assert (b.period, b.compare_to) == (a.side_a.period, a.side_b.period)
    assert of(answer, "what_changed").data["change_rupees"] < 0


def test_what_changed_can_be_sent_back(week):
    answer = shown(week, *WHY)
    again = show(week, answer.plan, now=NOW)
    assert [b.data for b in again.blocks] == [b.data for b in answer.blocks]


@pytest.mark.parametrize(
    ("change", "field", "value"),
    [
        ({"period": named("last_month")}, "period", ("2026-11-01", "2026-11-30")),
        ({"period": named("last_month")}, "compare_to", ("2026-10-01", "2026-10-31")),
        ({"compare_to": "four_weeks"}, "compare_to", ("2026-11-16", "2026-11-22")),
        ({"scope": scope("beverages")}, "scope", Scope("beverages")),
        ({"scope": scope("dish", "Masala Chai")}, "scope", Scope("dish", "Masala Chai")),
        ({"measure": "quantity"}, "period", ("2026-12-14", "2026-12-20")),
        ({"order": "falling"}, "period", ("2026-12-14", "2026-12-20")),
    ],
)
def test_what_changed_follows_the_page(week, change, field, value):
    page = shown(week, *WHY)
    changed = show(week, page.plan, change=Change(**change), now=NOW)
    assert types(changed) == ["trend", "what_changed", "ranking"]
    chart, part, _ = prepare(week, changed.plan.blocks, NOW)
    assert (part.period, part.compare_to, part.scope) == (chart.period, chart.compare_to, chart.scope)
    got = getattr(part, field)
    assert (got if field == "scope" else days(got)) == value


def test_all_time_has_nothing_to_have_changed_from(week):
    page = shown(week, *WHY)
    changed = show(week, page.plan, change=Change(period=named("all_time")), now=NOW)
    assert types(changed) == ["trend", "ranking"]


def test_what_changed_wants_no_other_fields(db):
    with pytest.raises(PlanError):
        ready(db, block("what_changed", measure="sales"))
