"""A plan from the model, or from a client, is checked before anything runs."""

from datetime import date, datetime

import pytest

from app.ask.blocks import Clarify, PlanError, check_shape, prepare
from app.ask.metrics import Measure, Scope
from app.ask.router import AskPlan, BlockOut, build_plan_message, build_plan_prompt
from tests.ask_helpers import ist, make_dish

NOW = ist(2026, 12, 22, 15)  # a Tuesday, 3 pm


def named(name):
    return {"kind": "named", "name": name}


def month(m, year=2026):
    return {"kind": "month", "year": year, "month": m}


def scope(kind="all", name=None):
    return {"kind": kind, "name": name}


def side(period=None, kind="all", name=None):
    return {"scope": scope(kind, name), "period": period}


def block(type, **fields):
    return BlockOut(**{**dict.fromkeys(BlockOut.model_fields), "type": type, **fields})


PREVIOUS = {"kind": "previous"}


@pytest.fixture
def menu(db_session):
    make_dish(db_session, "Masala Chai", "Beverages", beverage=True)
    make_dish(db_session, "Ginger Chai", "Beverages", beverage=True)
    make_dish(db_session, "Chicken Ramen", "Ramen")
    return db_session


# ----------------------------------------------------------------------
# Shape: no database needed
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "blocks",
    [
        pytest.param([], id="none"),
        pytest.param([block("trend", measure="sales", limit=None, period=month(m)) for m in range(1, 7)], id="six"),
        pytest.param([block("trend", measure="sales", by="dish")], id="stray field"),
        pytest.param([block("trend")], id="missing field"),
        pytest.param([block("report", report="gst")] * 2, id="duplicate"),
        pytest.param(
            [block("report", report="period_summary"), block("report", report="gst")], id="summary with another"
        ),
        pytest.param(
            [block("trend", measure="average_order", scope=scope("food"))], id="average order of a narrower scope"
        ),
        pytest.param(
            [
                block(
                    "compare",
                    measures=["average_order"],
                    side_a=side(month(8)),
                    side_b=side(month(8), "dish", "Chicken Ramen"),
                )
            ],
            id="average order of a dish side",
        ),
        pytest.param([block("compare", measures=[], side_a=side(month(8)), side_b=side(month(9)))], id="no measures"),
        pytest.param([block("ranking", by="dish", order="rising")], id="rising against nothing"),
        pytest.param([block("ranking", by="dish", order="falling")], id="falling against nothing"),
        pytest.param(
            [block("ranking", by="category", order="top", scope=scope("dish", "Chicken Ramen"))],
            id="categories of one dish",
        ),
        pytest.param([block("trend", measure="sales", scope=scope("category"))], id="category without a name"),
    ],
)
def test_bad_shapes_are_refused(blocks):
    with pytest.raises(PlanError):
        check_shape(blocks)


def test_good_shapes_pass():
    check_shape(
        [
            block("report", report="cash_counter", period=named("today")),
            block("trend", measure="average_order", compare_to=PREVIOUS),
            block("compare", side_a=side(month(8)), side_b=side(month(9))),
            block("ranking", by="category", order="falling", scope=scope("food"), compare_to=PREVIOUS),
        ]
    )


def test_prepare_checks_the_shape_first(db_session):
    with pytest.raises(PlanError):
        prepare(db_session, [], NOW)


# ----------------------------------------------------------------------
# Names, periods and defaults
# ----------------------------------------------------------------------


def one(db, *blocks):
    ready = prepare(db, list(blocks), NOW)
    assert len(ready) == 1
    return ready[0]


def test_defaults_are_filled(menu):
    trend = one(menu, block("trend", measure="sales"))
    assert (trend.scope, trend.period.start_day, trend.compare_to) == (Scope("all"), date(2026, 12, 1), None)
    report = one(menu, block("report", report="top_items"))
    assert (report.period.label, report.limit) == ("December so far, 1–22 Dec 2026", 10)
    ranking = one(menu, block("ranking", by="dish", order="top"))
    assert (ranking.limit, ranking.period.start_day) == (10, date(2026, 12, 1))
    whole = one(menu, block("compare", side_a=side(month(8)), side_b=side(month(9))))
    assert whole.measures == (Measure.SALES, Measure.ORDERS, Measure.AVERAGE_ORDER)
    dishes = one(
        menu, block("compare", side_a=side(None, "dish", "ramen"), side_b=side(None, "dish", "masala chai"))
    )
    assert dishes.measures == (Measure.SALES, Measure.ORDERS)
    assert [s.scope.name for s in dishes.sides] == ["Chicken Ramen", "Masala Chai"]


def test_same_sides_asks(menu):
    for a, b in (
        (side(month(12)), side(named("this_month"))),  # said differently, still the same days
        (side(None, "dish", "ramen"), side(None, "dish", "Chicken Ramen")),
    ):
        with pytest.raises(Clarify, match="Those are the same thing. What should I compare it with?"):
            prepare(menu, [block("compare", side_a=a, side_b=b)], NOW)


def test_the_later_side_comes_first(menu):
    ready = one(menu, block("compare", side_a=side(month(8)), side_b=side(month(9))))
    assert [s.period.start_day.month for s in ready.sides] == [9, 8]


def test_unclear_dish_asks_with_candidates(menu):
    with pytest.raises(Clarify) as caught:
        prepare(menu, [block("trend", measure="sales", scope=scope("dish", "chai"))], NOW)
    assert sorted(caught.value.candidates) == ["Ginger Chai", "Masala Chai"]


def test_dish_report_without_a_dish_asks(menu):
    with pytest.raises(Clarify, match="Which dish"):
        prepare(menu, [block("report", report="dish_details")], NOW)


def test_unknown_category_lists_the_categories(menu):
    with pytest.raises(Clarify) as caught:
        prepare(menu, [block("trend", measure="sales", scope=scope("category", "Sushi"))], NOW)
    assert caught.value.candidates == ["Beverages", "Ramen"]


def test_future_month_asks_with_the_period_wording(menu):
    with pytest.raises(Clarify, match="January 2027 has not started yet"):
        prepare(menu, [block("trend", measure="sales", period=month(1, 2027))], NOW)


@pytest.mark.parametrize("bad", [month(13), {"kind": "day", "date": "2026-02-31"}])
def test_impossible_dates_ask(menu, bad):
    with pytest.raises(Clarify, match="date"):
        prepare(menu, [block("trend", measure="sales", period=bad)], NOW)


def test_nothing_before_all_time_asks(menu):
    with pytest.raises(Clarify, match="nothing earlier than all time"):
        prepare(menu, [block("trend", measure="sales", period=named("all_time"), compare_to=PREVIOUS)], NOW)


def test_one_day_report_refuses_a_month(menu):
    with pytest.raises(Clarify, match="one day at a time"):
        prepare(menu, [block("report", report="cash_counter", period=month(8))], NOW)


def test_dish_off_the_menu_still_resolves(menu):
    make_dish(menu, "Plum Cake", "Bakes").is_available = False
    menu.flush()
    ready = one(menu, block("trend", measure="sales", scope=scope("dish", "plum cake")))
    assert ready.scope == Scope("dish", "Plum Cake")


def test_a_shared_name_is_not_offered_twice(menu):
    make_dish(menu, "Masala Chai", "Beverages")
    ready = one(menu, block("trend", measure="sales", scope=scope("dish", "masala chai")))
    assert ready.scope.name == "Masala Chai"
    with pytest.raises(Clarify) as caught:
        prepare(menu, [block("trend", measure="sales", scope=scope("dish", "chai"))], NOW)
    assert len(caught.value.candidates) == 2


@pytest.mark.parametrize(("asked", "got"), [(0, 1), (-3, 1), (500, 50), (5, 5)])
def test_limit_is_clamped(menu, asked, got):
    assert one(menu, block("ranking", by="dish", order="top", limit=asked)).limit == got


# ----------------------------------------------------------------------
# Fair comparisons
# ----------------------------------------------------------------------


def test_running_month_is_compared_to_the_same_point(menu):
    ready = one(menu, block("trend", measure="sales", compare_to=PREVIOUS))
    assert ready.compare_to.end_day == date(2026, 11, 22)
    assert ready.compare_to.until_utc == datetime(2026, 11, 22, 9, 30)


def test_a_named_month_is_cut_like_the_previous_one(menu):
    ready = one(menu, block("compare", side_a=side(named("this_month")), side_b=side(month(11))))
    assert ready.sides[1].period.end_day == date(2026, 11, 22)


def test_different_kinds_of_period_are_left_whole(menu):
    ready = one(menu, block("compare", side_a=side(named("this_week")), side_b=side(month(11))))
    assert ready.sides[1].period.end_day == date(2026, 11, 30)
    assert ready.sides[1].period.until_utc is None


def test_plan_type_is_what_the_model_returns():
    plan = AskPlan(action="answer", blocks=[block("report", report="gst")], message=None, closest=[])
    assert AskPlan.model_validate_json(plan.model_dump_json()) == plan


def test_prompt_offers_only_what_can_be_planned():
    prompt = build_plan_prompt(date(2026, 12, 22))
    assert "compare_periods" not in prompt
    assert "- top_items" not in prompt  # a ranking answers it, and can be changed in place
    assert "what_changed" not in prompt  # not until it can be filled
    assert "2026-08-01" in prompt
    assert not [left for left in ("{year}", "{catalogue}", "{august_first}", "{{") if left in prompt]


def test_follow_up_carries_the_plan_without_empty_fields():
    plan = AskPlan(action="answer", blocks=[block("report", report="gst")], message=None, closest=[])
    message = build_plan_message("and last month?", plan, "gst this month")
    assert "Previous question: gst this month" in message
    assert "null" not in message
    assert build_plan_message("gst", None, None) == "Question: gst"
