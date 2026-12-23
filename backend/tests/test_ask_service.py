"""The Ask service with the model replaced by canned decisions.

Covers what the code is responsible for: defaults, period resolution, dish
matching, the report actually running, and the state handed to the next turn.
"""

from datetime import UTC, date, datetime

import pytest

from app.ask.periods import IST
from app.ask.reports import REPORTS
from app.ask.router import RouterDecision
from app.ask.service import ask
from app.models.models import (
    Category,
    MenuItem,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentMethod,
)
from tests.ask_plans import FakeRouter, block, plan

TODAY = date(2026, 9, 20)
NOW = datetime(2026, 9, 20, 15, tzinfo=IST)


def decision(action="answer", message=None, **fields) -> RouterDecision:
    """One report, or a refusal."""
    return plan(*([block("report", **fields)] if fields else []), action=action, message=message)


def _ist(day: date, hour: int) -> datetime:
    """A naive-UTC timestamp for the given IST calendar day and hour, as stored."""
    return _to_naive_utc(datetime(day.year, day.month, day.day, hour, tzinfo=IST))


def _to_naive_utc(aware: datetime) -> datetime:

    return aware.astimezone(UTC).replace(tzinfo=None)


@pytest.fixture
def seeded(db_session):
    beverages = Category(name="Beverages")
    db_session.add(beverages)
    db_session.flush()

    masala = MenuItem(name="Masala Chai", price=3000, category_id=beverages.id, is_beverage=True)
    ginger = MenuItem(name="Ginger Chai", price=3500, category_id=beverages.id, is_beverage=True)
    coffee = MenuItem(name="Filter Coffee", price=4000, category_id=beverages.id, is_beverage=True)
    db_session.add_all([masala, ginger, coffee])
    db_session.flush()

    # Three paid orders on three IST days: 18 Sep ₹300, 19 Sep ₹900 (best), 20 Sep ₹600.
    sales = [
        (date(2026, 9, 18), masala, 10, 30000),
        (date(2026, 9, 19), coffee, 20, 90000),
        (date(2026, 9, 20), masala, 20, 60000),
    ]
    for n, (day, item, qty, total) in enumerate(sales, start=1):
        order = Order(
            order_number=f"A-{n}", table_number=n, subtotal=total, gst_amount=0,
            total_amount=total, status=OrderStatus.PAID, created_at=_ist(day, 11),
        )
        db_session.add(order)
        db_session.flush()
        db_session.add(OrderItem(
            order_id=order.id, menu_item_id=item.id, menu_item_name=item.name,
            quantity=qty, unit_price=item.price, subtotal=total, is_beverage=True,
        ))
        db_session.add(Payment(order_id=order.id, payment_method=PaymentMethod.UPI, amount=total))
    db_session.commit()
    return db_session


# ============================================================================
# Reports run, with the period the owner will see
# ============================================================================


def test_sales_defaults_to_today_and_labels_it(seeded):
    router = FakeRouter(decision(report="sales_summary"))

    result = ask(seeded, "how are sales", router, now=NOW)

    assert result.kind == "report"
    assert result.period_label == "Today, Sun 20 Sep"
    assert result.data["total_revenue_rupees"] == 600.0
    assert result.data["total_orders"] == 1


def test_named_period_is_resolved_in_code(seeded):
    router = FakeRouter(decision(
        report="sales_summary", period={"kind": "named", "name": "last_7_days"},
    ))

    result = ask(seeded, "sales this week", router, now=NOW)

    assert result.period_label == "Last 7 days, 14–20 Sep 2026"
    assert result.data["total_revenue_rupees"] == 1800.0
    assert result.data["total_orders"] == 3


def test_best_days_picks_the_right_day(seeded):
    router = FakeRouter(decision(
        report="best_days", period={"kind": "since", "start": "2026-09-01"},
    ))

    result = ask(seeded, "best day since 1 sep", router, now=NOW)

    assert result.data["best_day"] == {"date": "2026-09-19", "revenue_rupees": 900.0, "orders": 1}
    assert result.data["worst_day"]["date"] == "2026-09-18"
    assert result.data["trading_days"] == 3
    assert result.data["average_daily_revenue_rupees"] == 600.0


def test_period_summary_composes_the_other_reports(seeded):
    router = FakeRouter(decision(
        report="period_summary", period={"kind": "month", "year": 2026, "month": 9},
    ))

    result = ask(seeded, "everything about september", router, now=NOW)

    assert result.period_label == "September so far, 1–20 Sep 2026"
    assert set(result.data) == {"sales", "orders", "top_items", "categories", "payments", "peak_hours", "best_days"}
    assert result.data["sales"]["total_revenue_rupees"] == 1800.0
    assert result.data["top_items"]["top_products"][0]["name"] == "Masala Chai"


def test_every_report_in_the_catalogue_runs(seeded):
    for report_id, report in REPORTS.items():
        extra = {}
        if report.needs_dish:
            extra["dish"] = "masala chai"
        router = FakeRouter(decision(report=report_id, **extra))

        result = ask(seeded, report_id, router, now=NOW)

        assert result.kind == "report", f"{report_id}: {result.message}"
        assert result.data is not None


# ============================================================================
# Dishes are resolved in code, never trusted from the model
# ============================================================================


def test_dish_is_matched_to_the_exact_menu_name(seeded):
    router = FakeRouter(decision(report="dish_details", dish="filter coffee"))

    result = ask(seeded, "how did filter coffee do", router, now=NOW)

    assert result.kind == "report"
    assert result.dish == "Filter Coffee"
    assert result.data["item_name"] == "Filter Coffee"
    assert result.decision.blocks[0].dish == "Filter Coffee"


def test_ambiguous_dish_asks_instead_of_guessing(seeded):
    router = FakeRouter(decision(report="dish_details", dish="chai"))

    result = ask(seeded, "how did chai do", router, now=NOW)

    assert result.kind == "clarify"
    assert "chai" in result.message
    assert set(result.candidates) == {"Masala Chai", "Ginger Chai"}


def test_unknown_dish_is_reported_not_invented(seeded):
    router = FakeRouter(decision(report="dish_details", dish="biryani"))

    result = ask(seeded, "how did biryani do", router, now=NOW)

    assert result.kind == "clarify"
    assert "biryani" in result.message
    assert result.candidates == []


def test_dish_report_without_a_dish_asks(seeded):
    router = FakeRouter(decision(report="dish_details", dish=None))
    assert ask(seeded, "dish", router, now=NOW).kind == "clarify"


# ============================================================================
# Model decisions the code refuses or bounds
# ============================================================================


def test_future_month_becomes_a_clarification(seeded):
    router = FakeRouter(decision(
        report="sales_summary", period={"kind": "month", "year": 2026, "month": 12},
    ))

    result = ask(seeded, "december sales", router, now=NOW)

    assert result.kind == "clarify"
    assert "December 2026" in result.message


def test_cash_counter_refuses_a_range(seeded):
    router = FakeRouter(decision(
        report="cash_counter", period={"kind": "named", "name": "last_week"},
    ))

    result = ask(seeded, "cash counter last week", router, now=NOW)

    assert result.kind == "clarify"
    assert "one day at a time" in result.message


def test_limit_is_clamped(seeded):
    router = FakeRouter(decision(report="top_items", limit=500))
    result = ask(seeded, "top 500", router, now=NOW)
    assert result.kind == "report"


def test_unsupported_and_clarify_pass_the_models_message_through(seeded):
    unsupported = FakeRouter(decision(action="unsupported", message="No weather data."))
    assert ask(seeded, "rainy days", unsupported, now=NOW).message == "No weather data."

    clarify = FakeRouter(decision(action="clarify", message="Sales or orders?"))
    assert ask(seeded, "numbers", clarify, now=NOW).message == "Sales or orders?"


# ============================================================================
# Follow-ups
# ============================================================================


def test_previous_decision_and_question_reach_the_model(seeded):
    previous = decision(report="dish_details", dish="Masala Chai")
    router = FakeRouter(decision(
        report="dish_details", dish="Masala Chai", period={"kind": "named", "name": "last_month"},
    ))

    ask(seeded, "and last month?", router, previous=previous,
        previous_question="how did masala chai do", now=NOW)

    question, prev, today, prev_q = router.calls[0]
    assert prev == previous
    assert prev_q == "how did masala chai do"
    assert today == TODAY


# ============================================================================
# Endpoint
# ============================================================================


def test_endpoint_is_owner_only_and_returns_a_report(client, test_db, auth_headers, owner_headers):
    from app.api.v1.endpoints.ask import get_router
    from app.main import app

    app.dependency_overrides[get_router] = lambda: FakeRouter(decision(report="inventory_status"))
    try:
        as_admin = client.post("/api/v1/ask", json={"question": "stock"}, headers=auth_headers)
        assert as_admin.status_code == 403

        as_owner = client.post("/api/v1/ask", json={"question": "stock"}, headers=owner_headers)
        assert as_owner.status_code == 200, as_owner.text
        body = as_owner.json()
        assert body["kind"] == "report"
        assert body["report_id"] == "inventory_status"
        assert body["decision"]["blocks"][0]["report"] == "inventory_status"
    finally:
        app.dependency_overrides.pop(get_router, None)


def test_endpoint_reports_missing_configuration(client, owner_headers, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    response = client.post("/api/v1/ask", json={"question": "sales"}, headers=owner_headers)
    assert response.status_code == 503


def _openai_error(cls, status_code, code):
    import httpx

    response = httpx.Response(status_code, request=httpx.Request("POST", "https://api.openai.com"))
    return cls("refused", response=response, body={"code": code})


def test_a_failed_model_call_says_what_is_wrong(client, owner_headers):
    """An expired key once reached the owner as "Couldn't reach the server. Check the Wi-Fi"."""
    import openai

    from app.api.v1.endpoints.ask import get_router
    from app.ask.llm import NoDecision
    from app.main import app

    class Broken:
        def __init__(self, error):
            self.error = error

        def decide(self, *args):
            raise self.error

    try:
        for error, says in [
            (_openai_error(openai.AuthenticationError, 401, "expired_secret_key"), "AI key"),
            (_openai_error(openai.RateLimitError, 429, "insufficient_quota"), "AI key"),
            (_openai_error(openai.RateLimitError, 429, "rate_limit_exceeded"), "Try again"),
            (NoDecision("The model returned no decision"), "Try again"),
        ]:
            app.dependency_overrides[get_router] = lambda: Broken(error)
            response = client.post("/api/v1/ask", json={"question": "sales"}, headers=owner_headers)
            assert response.status_code == 502
            assert says in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_router, None)


# ============================================================================
# The schema sent to OpenAI must satisfy strict mode
# ============================================================================


def test_router_schema_is_strict_mode_safe():
    """OpenAI strict mode rejects `oneOf`; a discriminated union emits it."""
    from openai.lib._parsing._completions import type_to_response_format_param

    param = type_to_response_format_param(RouterDecision)
    assert param["json_schema"]["strict"] is True

    def walk(node):
        if isinstance(node, dict):
            assert "oneOf" not in node, node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(param["json_schema"]["schema"])


def test_period_kinds_still_parse_without_a_discriminator():
    for raw in (
        {"kind": "named", "name": "last_week"},
        {"kind": "month", "year": 2026, "month": 8},
        {"kind": "since", "start": "2026-08-01"},
        {"kind": "range", "start": "2026-09-01", "end": "2026-09-10"},
        {"kind": "day", "date": "2026-09-18"},
    ):
        parsed = decision(period=raw).blocks[0].period
        assert parsed.kind == raw["kind"]


# ============================================================================
# Captions — written by code, from the report's own numbers
# ============================================================================


def test_every_report_gets_a_caption_on_real_data(seeded):
    from app.ask.captions import caption_for

    for report_id, report in REPORTS.items():
        extra = {}
        if report.needs_dish:
            extra["dish"] = "filter coffee"
        result = ask(seeded, report_id, FakeRouter(decision(report=report_id, **extra)), now=NOW)

        assert result.kind == "report", report_id
        assert result.caption, f"{report_id} has no caption"
        assert result.caption == caption_for(report_id, result.data, result.period_label, result.dish)
        assert result.caption.endswith("."), report_id


def test_caption_quotes_the_cards_numbers(seeded):
    result = ask(seeded, "sales", FakeRouter(decision(
        report="sales_summary", period={"kind": "named", "name": "last_7_days"},
    )), now=NOW)

    assert result.caption == "₹1,800 from 3 paid orders in the last 7 days — ₹600 per order, mostly UPI."


def test_best_day_caption_names_the_days(seeded):
    result = ask(seeded, "best day", FakeRouter(decision(
        report="best_days", period={"kind": "since", "start": "2026-09-01"},
    )), now=NOW)

    assert result.caption == (
        "Best day so far in September was Sat 19 Sep at ₹900; the quietest was Fri 18 Sep at ₹300. "
        "Average ₹600 a day over 3 trading days."
    )


def test_captions_survive_empty_data():
    from app.ask.captions import caption_for

    for report_id in REPORTS:
        text = caption_for(report_id, {}, "Today, Sun 20 Sep", None)
        assert text is None or isinstance(text, str), report_id


def test_indian_grouping():
    from app.ask.captions import rupees

    assert rupees(0) == "₹0"
    assert rupees(999) == "₹999"
    assert rupees(1000) == "₹1,000"
    assert rupees(28392) == "₹28,392"
    assert rupees(128027) == "₹1,28,027"
    assert rupees(12345678) == "₹1,23,45,678"
    assert rupees(-1500) == "₹-1,500"


def test_caption_rounds_like_the_card():
    """7654.5 must read ₹7,655, as Intl.NumberFormat shows it — not Python's
    half-to-even ₹7,654. Seen live: caption and card disagreed by a rupee."""
    from app.ask.captions import pct, rupees

    assert rupees(7654.5) == "₹7,655"
    assert rupees(1732.5) == "₹1,733"
    assert rupees(2.5) == "₹3"
    assert rupees(-2.5) == "₹-3"
    assert pct(12.5) == "13%"


def test_period_phrases_read_naturally():
    from app.ask.captions import during

    assert during("Today, Sun 20 Sep") == " today"
    assert during("Yesterday, Sat 19 Sep") == " yesterday"
    assert during("Last week, 7–13 Sep 2026") == " last week"
    assert during("This week so far, 14–20 Sep 2026") == " this week so far"
    assert during("September so far, 1–20 Sep 2026") == " so far in September"
    assert during("2026 so far, 1 Jan – 20 Sep 2026") == " so far in 2026"
    assert during("Last 7 days, 14–20 Sep 2026") == " in the last 7 days"
    assert during("August 2026") == " in August 2026"
    assert during("1 Aug – 20 Sep 2026") == " between 1 Aug and 20 Sep 2026"
    assert during("Fri 18 Sep 2026") == " on Fri 18 Sep 2026"
    assert during("14–20 Dec 2026") == " between 14 and 20 Dec 2026"
    assert during("1–22 Nov 2026, up to 3 pm") == " between 1 and 22 Nov 2026"
    assert during("All time") == ""


# ============================================================================
# Pages that were open before answers became blocks
# ============================================================================

REFRESH = "Please refresh the page to see this answer."


def test_an_open_old_page_still_gets_a_single_report(seeded):
    result = ask(seeded, "sales", FakeRouter(decision(report="sales_summary")), now=NOW)
    assert (result.kind, result.report_id, result.title) == ("report", "sales_summary", REPORTS["sales_summary"].title)
    assert result.decision.blocks[0].period.date == "2026-09-20"
    assert result.blocks is None


@pytest.mark.parametrize(
    "blocks",
    [
        [block("trend", measure="sales")],
        [block("report", report="gst"), block("report", report="cancellations")],
    ],
)
def test_an_open_old_page_is_asked_to_refresh_for_the_rest(seeded, blocks):
    result = ask(seeded, "q", FakeRouter(plan(*blocks)), now=NOW)
    assert (result.kind, result.message) == ("clarify", REFRESH)


def test_a_plan_that_makes_no_sense_is_refused_politely(seeded):
    result = ask(seeded, "q", FakeRouter(plan()), now=NOW, blocks=True)
    assert result.kind == "unsupported"
    assert result.message == "I couldn't work that out. Try asking it another way."


@pytest.fixture
def post(client, owner_headers):
    from app.api.v1.endpoints.ask import get_router
    from app.main import app

    fake = FakeRouter(decision(report="inventory_status"))
    app.dependency_overrides[get_router] = lambda: fake

    def send(headers=owner_headers, **body):
        return client.post("/api/v1/ask", json={"question": "stock", **body}, headers=headers), fake

    yield send
    app.dependency_overrides.pop(get_router, None)


def test_an_old_previous_is_accepted_and_ignored(post):
    old = {"action": "report", "report": "gst", "period": None, "dish": None, "comparison": None, "limit": None,
           "message": None}
    response, fake = post(previous=old, previous_question="gst", blocks=True)
    assert response.status_code == 200, response.text
    assert fake.calls[0][1] is None


def test_a_new_previous_reaches_the_model_and_blocks_come_back(post):
    first, _ = post(blocks=True)
    body = first.json()
    assert (body["kind"], body["headline"], len(body["blocks"])) == ("answer", None, 1)
    _, fake = post(previous=body["plan"], blocks=True)
    assert fake.calls[1][1].blocks[0].report == "inventory_status"


def test_blocks_are_for_the_owner_only(post, auth_headers):
    assert post(headers=auth_headers, blocks=True)[0].status_code == 403
