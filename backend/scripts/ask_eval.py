"""Run real questions through the Ask model and show the plans it makes.

This is how planning quality is judged: on the phrasings owners actually use,
against the real model. It costs a few cents and takes under a minute.

    uv run python scripts/ask_eval.py
    uv run python scripts/ask_eval.py "kal ka cash counter" "and today?"

The key in backend/.env is used unless the shell sets another one.
Each line shows the plan. One that isn't what was expected, or that the
server would refuse, is marked !!. Nothing here touches the database.
"""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

from app.ask.blocks import PlanError, check_shape
from app.ask.llm import OpenAIRouter
from app.ask.periods import today_ist
from app.ask.router import BlockOut, RouterDecision

# (question, expected blocks in order, most blocks allowed, period kind of the first block or None)
# "report:gst" names the card; no blocks means unsupported.
CASES: list[tuple[str, list[str], int, str | None]] = [
    ("how were my sales last week", ["report:sales_summary", "trend"], 2, "named"),
    ("which dish performed best since august this year", ["ranking:top"], 1, "since"),
    ("which day was the highest revenue day since may this year", ["report:best_days"], 1, "since"),
    ("give me all performance details about july", ["report:period_summary"], 1, "month"),
    ("tell me everything about masala chai", ["report:dish_details"], 2, None),
    ("how did chai do this month", ["report:dish_details"], 2, "named"),
    ("top 5 items last month", ["ranking:top"], 1, "named"),
    ("are we doing better than last week", ["compare"], 2, "named"),
    ("what should I reorder", ["report:inventory_status"], 1, None),
    ("kal ka cash counter dikhao", ["report:cash_counter"], 1, "named"),
    ("august mein kaunsi dish sabse zyada biki", ["ranking:top"], 1, "month"),
    ("is mahine ka GST kitna bana", ["report:gst"], 1, "named"),
    ("pichle hafte kitne orders cancel hue", ["report:cancellations"], 1, "named"),
    ("compare august and september", ["compare"], 2, "month"),
    ("which dish sells best on rainy days", [], 0, None),
    # The design's examples
    ("cash counter today", ["report:cash_counter"], 1, "named"),
    ("how were sales last week", ["report:sales_summary", "trend"], 2, "named"),
    ("chai vs coffee this month", ["compare"], 3, "named"),
    ("which dishes are dying", ["ranking:falling"], 1, None),
    ("pichle hafte sale kam kyun thi", ["trend", "what_changed"], 2, "named"),
    ("why was last week slow", ["trend", "what_changed"], 2, "named"),
    ("sales kyun badhi is mahine", ["trend", "what_changed"], 2, "named"),
    ("why did beverages drop in november", ["trend", "what_changed"], 2, "month"),
    # More of what owners ask, and how
    ("aaj ki sale kitni hui", ["report:sales_summary"], 1, "named"),
    ("आज कितनी बिक्री हुई", ["report:sales_summary"], 1, "named"),
    ("पिछले महीने सबसे ज़्यादा क्या बिका", ["ranking:top"], 1, "named"),
    ("is mahine sabse kam kya bika", ["ranking:bottom"], 1, "named"),
    ("which were the low performers of 2026", ["ranking:bottom"], 1, None),
    ("which dishes didn't sell at all last month", ["ranking:unsold"], 1, "named"),
    ("is mahine kaunsi dish bilkul nahi biki", ["ranking:unsold"], 1, "named"),
    ("which dishes are picking up this month", ["ranking:rising"], 1, "named"),
    ("beverages sales by day last month", ["trend"], 1, "named"),
    ("compare ramen and bao in november", ["compare"], 2, "month"),
    ("is hafte vs pichle hafte", ["compare"], 2, "named"),
    ("november aur october compare karo", ["compare"], 2, "month"),
    ("kitne log UPI se pay karte hain", ["report:payment_methods"], 1, None),
    ("sabse busy time kab hota hai", ["report:peak_hours"], 1, None),
    ("which category sells the most this month", ["ranking:top"], 1, "named"),
    ("average bill last month vs this month", ["compare"], 2, "named"),
    ("how much will we sell next week", [], 0, None),
    ("who is the best waiter", [], 0, None),
]

# (first question, second, expected blocks for the second, what must hold for it)
PAIRS = [
    (
        "how did masala chai do this month",
        "and last month?",
        ["report:dish_details"],
        lambda one, two: two.blocks[0].dish == one.blocks[0].dish and two.blocks[0].period.name == "last_month",
    ),
    (
        "which dishes sold best this month",
        "top 3",
        ["ranking:top"],
        lambda one, two: two.blocks[0].limit == 3 and two.blocks[0].period == one.blocks[0].period,
    ),
    # A complete question must not inherit the period before it.
    ("kal ka cash counter", "when are we busiest?", ["report:peak_hours"], lambda _, two: two.blocks[0].period is None),
]


def as_run(*blocks: dict) -> RouterDecision:
    """A previous plan the way the page sends it back: real dates, and the dish list the server added."""
    empty = dict.fromkeys(BlockOut.model_fields)
    return RouterDecision(
        action="answer", blocks=[BlockOut(**{**empty, **b}) for b in blocks], message=None, closest=[]
    )


def dates(start: str, end: str) -> dict:
    return {"kind": "range", "start": start, "end": end}


WEEK = dates("2026-12-14", "2026-12-20")
WHOLE = {"kind": "all", "name": None}
TWO_WEEKS = {"scope": WHOLE, "period": WEEK, "compare_to": dates("2026-12-07", "2026-12-13")}
BEST_DISHES = {"type": "ranking", "by": "dish", "order": "top", "limit": 10}
SALES_LAST_WEEK = as_run(
    {"type": "trend", "measure": "sales", **TWO_WEEKS},
    {"type": "what_changed", **TWO_WEEKS},
    {**BEST_DISHES, **TWO_WEEKS},
)

LEAST_FOOD = {
    "type": "ranking", "by": "dish", "order": "bottom", "limit": 10,
    "scope": {"kind": "food", "name": None}, "period": dates("2026-01-01", "2026-12-23"),
}
LEAST_PERIOD = as_run(LEAST_FOOD).blocks[0].period

# (previous question, previous plan as run, follow-up, expected blocks, what must hold)
FOLLOW_UPS = [
    (
        "why was last week slow",
        SALES_LAST_WEEK,
        "and last month?",
        ["trend", "what_changed"],
        lambda two: two.blocks[0].period.kind in ("named", "month") and two.blocks[0].compare_to.kind == "previous",
    ),
    (
        "why was last week slow",
        SALES_LAST_WEEK,
        "only beverages",
        ["trend", "what_changed"],
        lambda two: two.blocks[0].scope.kind == "beverages" and two.blocks[0].period.start == "2026-12-14",
    ),
    (
        "which dishes sold best last week",
        as_run({**BEST_DISHES, "scope": WHOLE, "period": WEEK}),
        "top 3",
        ["ranking:top"],
        lambda two: two.blocks[0].limit == 3 and two.blocks[0].period.start == "2026-12-14",
    ),
    *(
        (
            "which were the low performers of 2026",
            as_run({**LEAST_FOOD, "order": order}),
            words,
            [f"ranking:{wanted}"],
            lambda two: two.blocks[0].scope.kind == "food" and two.blocks[0].period == LEAST_PERIOD,
        )
        for order, words, wanted in (
            ("unsold", "exclude those which did not have any sale", "bottom"),
            ("bottom", "exclude those which did not have any sale", "bottom"),
            ("bottom", "jo bilkul nahi biki woh dikhao", "unsold"),
        )
    ),
    # No field can do this, so it must say so rather than repeat the answer.
    ("which were the low performers of 2026", as_run(LEAST_FOOD), "leave out garlic naan", [], lambda two: bool(two.message)),
]


def name_of(block) -> str:
    detail = block.report or block.order
    return f"{block.type}:{detail}" if detail else block.type


def problem(plan: RouterDecision, expected: list[str], most: int, kind: str | None) -> str | None:
    if not expected:
        return None if plan.action == "unsupported" and not plan.blocks else "expected unsupported"
    if plan.action != "answer":
        return f"expected an answer, got {plan.action}"
    try:
        check_shape(plan.blocks)
        if plan.closest:
            check_shape(plan.closest)
    except PlanError as error:
        return f"the server would refuse this: {error}"
    names = [name_of(b) for b in plan.blocks]
    if names[: len(expected)] != expected or len(names) > most:
        return f"expected {expected}, at most {most}"
    first = plan.blocks[0]
    period = first.side_a.period if first.side_a else first.period
    if kind and (period is None or period.kind != kind):
        return f"expected a {kind} period"
    return None


def timed(question: str, previous: RouterDecision | None = None, previous_question: str | None = None):
    router = OpenAIRouter()  # one each: last_usage belongs to a single call
    start = time.perf_counter()
    plan = router.decide(question, previous, today_ist(), previous_question)
    return plan, time.perf_counter() - start, router.last_usage


def show(question: str, result, wrong: str | None = None) -> None:
    plan, seconds, (tokens_in, tokens_out) = result
    print(f"{'!!' if wrong else '  '} {question!r}  ({seconds:.1f}s, {tokens_in}+{tokens_out} tokens)")
    if wrong:
        print(f"     {wrong}")
    for label, blocks in (("", plan.blocks), ("closest ", plan.closest)):
        for block in blocks:
            print(f"     {label}{block.model_dump_json(exclude_none=True)}")
    if plan.message:
        print(f"     {plan.action}: {plan.message!r}")


def run_pair(pair):
    first, second, expected, holds = pair
    one = timed(first)
    two = timed(second, one[0], first)
    wrong = problem(two[0], expected, len(expected), None)
    return one, two, wrong or (None if holds(one[0], two[0]) else "didn't carry over what it should")


def run_follow_up(case):
    asked, previous, question, expected, holds = case
    result = timed(question, previous, asked)
    wrong = problem(result[0], expected, 3, None)
    return result, wrong or (None if holds(result[0]) else "changed more, or less, than was asked")


def main(argv: list[str]) -> int:
    from app.core.config import settings

    if not settings.OPENAI_API_KEY:
        print("Set OPENAI_API_KEY (in backend/.env or the environment) to run this.")
        return 2
    print(f"Today (IST): {today_ist():%A %-d %B %Y}\n")

    if argv:
        previous = previous_question = None
        for question in argv:
            result = timed(question, previous, previous_question)
            show(question, result)
            previous, previous_question = result[0], question
        return 0

    with ThreadPoolExecutor(6) as pool:
        pairs = pool.map(run_pair, PAIRS)
        follow_ups = pool.map(run_follow_up, FOLLOW_UPS)
        singles = list(pool.map(lambda case: timed(case[0]), CASES))
        pairs, follow_ups = list(pairs), list(follow_ups)

    failures = 0
    for (question, *expected), result in zip(CASES, singles, strict=True):
        wrong = problem(result[0], *expected)
        failures += bool(wrong)
        show(question, result, wrong)
    for (first, second, *_), (_, two, wrong) in zip(PAIRS, pairs, strict=True):
        failures += bool(wrong)
        show(f"{first} → {second}", two, wrong)
    for (asked, _, question, *_), (result, wrong) in zip(FOLLOW_UPS, follow_ups, strict=True):
        failures += bool(wrong)
        show(f"{asked} (as run) → {question}", result, wrong)

    results = [*singles, *(result for result, _ in follow_ups), *(r for one, two, _ in pairs for r in (one, two))]
    seconds = sorted(r[1] for r in results)
    average = [sum(r[2][i] for r in results) / len(results) for i in (0, 1)]
    total = len(CASES) + len(PAIRS) + len(FOLLOW_UPS)
    print(f"\n{total - failures}/{total} as expected")
    print(
        f"{len(results)} calls: median {seconds[len(seconds) // 2]:.1f}s, slowest {seconds[-1]:.1f}s, "
        f"{average[0]:.0f}+{average[1]:.0f} tokens each"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
