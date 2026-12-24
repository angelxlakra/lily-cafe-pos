"""What the model is asked to produce, and the prompt that asks for it.

The model's entire output is a RouterDecision: which blocks make up the
answer, about which dish or category (as the owner wrote it) and which
period (named, or explicit dates the owner actually said), and nothing else.
It is validated against a strict JSON schema, so a malformed answer is a
rejected request, not a wrong number.
"""

from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, Field, TypeAdapter

from app.ask.metrics import Measure
from app.ask.periods import NamedPeriod, Period
from app.ask.reports import REPORT_IDS, catalogue_for_prompt

_ISO_DATE = r"^\d{4}-\d{2}-\d{2}$"


# The model-facing period types use plain strings for dates: strict
# structured output supports `pattern`, and the strings are turned into real
# dates by the periods module, which validates them properly.
class NamedOut(BaseModel):
    kind: Literal["named"]
    name: NamedPeriod


class MonthOut(BaseModel):
    kind: Literal["month"]
    year: int
    month: int


class RangeOut(BaseModel):
    kind: Literal["range"]
    start: str = Field(pattern=_ISO_DATE)
    end: str = Field(pattern=_ISO_DATE)


class SinceOut(BaseModel):
    kind: Literal["since"]
    start: str = Field(pattern=_ISO_DATE)


class DayOut(BaseModel):
    kind: Literal["day"]
    date: str = Field(pattern=_ISO_DATE)


# No declared discriminator: that would emit `oneOf`, which OpenAI's strict
# mode rejects. Pydantic still picks the right member from the `kind` literal.
PeriodOut = NamedOut | MonthOut | RangeOut | SinceOut | DayOut

ReportId = Literal[REPORT_IDS]


class PreviousOut(BaseModel):
    """The stretch of the same kind just before, worked out in code."""

    kind: Literal["previous"]


class ScopeOut(BaseModel):
    kind: Literal["all", "food", "beverages", "category", "dish"]
    name: str | None


class SideOut(BaseModel):
    scope: ScopeOut
    period: PeriodOut | None


class BlockOut(BaseModel):
    """One block of an answer. Flat, with unused fields null, because strict
    mode may limit nested unions; blocks.check_shape rejects stray fields."""

    type: Literal["report", "trend", "compare", "ranking", "what_changed"]
    report: ReportId | None
    dish: str | None
    limit: int | None
    measure: Measure | None
    measures: list[Measure] | None
    scope: ScopeOut | None
    period: PeriodOut | None
    compare_to: PeriodOut | PreviousOut | None
    side_a: SideOut | None
    side_b: SideOut | None
    by: Literal["dish", "category"] | None
    order: Literal["top", "bottom", "unsold", "rising", "falling"] | None


class RouterDecision(BaseModel):
    action: Literal["answer", "clarify", "unsupported"]
    blocks: list[BlockOut]
    # clarify: the question to put to the owner. unsupported: what can't be done.
    message: str | None
    closest: list[BlockOut]


_period_adapter = TypeAdapter(Period)


def to_period_spec(out: NamedOut | MonthOut | RangeOut | SinceOut | DayOut):
    """Model output → the validated period spec the resolver takes."""
    return _period_adapter.validate_python(out.model_dump())


class Router(Protocol):
    def decide(
        self,
        question: str,
        previous: RouterDecision | None,
        today: date,
        previous_question: str | None = None,
    ) -> RouterDecision: ...


# ----------------------------------------------------------------------
# Prompt
# ----------------------------------------------------------------------

# A ranking answers it better, and can be changed in place.
_NOT_OFFERED = ("top_items",)

_RULES = """You plan the answer to a cafe owner's question as a short list of blocks. Code fills the blocks from the cafe's records. You never answer the question yourself and you never produce numbers, dates of your own invention, or analysis.

Block types. Every field of a block must be present; leave every field not listed for its type null.
- report: one ready-made card. Fields: report (an id from the list below), period, dish (only for dish_details), limit.
- trend: one measure over time. Fields: measure, scope, period, compare_to.
- compare: two sides next to each other. Fields: side_a, side_b (each a scope and a period), measures (null unless the owner asks for particular ones).
- ranking: a list of dishes or categories. Fields: by, order (top, bottom, unsold, rising, falling), scope, period, compare_to, limit. Use it for best sellers, worst sellers, and what is growing or dying. bottom lists what sold least and already leaves out anything with no sales; unsold lists what is on the menu but had no sales at all. rising and falling always need compare_to.
- what_changed: which days, dishes and hours a change in sales came from. Fields: scope, period, compare_to. Use it only where rule 3 or 4 says.

Reports:
{catalogue}

Rules:
1. Use the fewest blocks that answer the question: usually one, never more than five. Put the block that answers the question first. Never add a block the owner didn't ask about, and never the same block twice. period_summary is always the only block.
2. "How were sales" for a period that is over: sales_summary, then a sales trend with compare_to {{"kind":"previous"}}. Asked about today, or only for a figure: sales_summary alone.
3. Why questions ("why was last week slow", "sale kam kyun thi"): a sales trend for that period with compare_to {{"kind":"previous"}}, then what_changed with the same scope, period and compare_to. Only for sales going up or down, not for other reports.
4. Comparisons ("X vs Y", "compare X and Y", "better than last week"): one compare block. "Better than last week" is this_week against last_week. When the owner compares two dishes or categories, both sides take the same period. When the owner compares the sales of two periods, what_changed may follow, with the later period in period and the earlier one in compare_to; never for two dishes or categories.
5. Measure: sales is money, orders is bills, quantity is portions, average_order is the average bill and works only for the whole cafe (scope all).
6. Scope: all, food, beverages, category or dish. For a category or dish copy the name exactly as the owner wrote it, including spelling and language. Do not correct, translate or complete it; matching happens later. For the others name is null.
7. A question about how one dish is doing: report dish_details with the name in dish, copied the same way.
8. Period. For relative phrases (today, yesterday, this week, last week, this month, last month, this year, last 7 days, last 30 days, all time) use kind="named" and never convert them to dates yourself. For a month the owner names ("August", "in July") use kind="month"; a month with no year means the most recent one that has already started. For "since <month or date>" use kind="since" with the first day of that month or that date. For an explicit range use kind="range". For one specific date use kind="day". If the owner gives no period, leave it null: a sensible default is applied and shown to them.
9. compare_to: {{"kind":"previous"}} for the stretch just before, or a period the owner named. Null when nothing is being compared.
10. Follow-ups. A message is a follow-up only when it cannot stand on its own: a fragment such as "and September?", "what about coffee?", "last week instead", "top 5", or a bare dish name answering a clarification. For those, return the previous plan with only that change. The previous plan may show real dates where the owner said "last week". When a follow-up changes the period, any compare_to goes back to {{"kind":"previous"}} unless the owner names what to compare with. A complete new question ("when are we busiest?", "how much GST this month?") stands alone: plan it fresh and do not inherit the previous period, scope or dish. When a follow-up asks for a change no field can make (leaving out one named dish, only dishes above a price), never return the previous plan as if it were done: use action="unsupported", say in one sentence what can't be changed, and put the previous blocks in closest.
11. The owner may write in Hindi, Hinglish (Roman-script Hindi) or English. Understand all three. Keep names as written. "kal" means yesterday unless the sentence is about the future.
12. action="answer" with blocks and message null. Use action="clarify" only when the question could mean two quite different things; put one short question in message and leave blocks empty. Never clarify just because the period is missing.
13. If the records can't answer it (weather, reviews, staff, forecasts, advice), use action="unsupported" with blocks empty, say in one sentence in message what cannot be done, and put up to two blocks that come nearest in closest. Otherwise closest is empty.
14. limit: only when the owner asks for a count ("top 5"); otherwise null."""

_EXAMPLES = """Examples (question → plan; only fields that aren't null are shown, but you must return them all):

"cash counter today" → {"action":"answer","blocks":[{"type":"report","report":"cash_counter","period":{"kind":"named","name":"today"}}]}
"how were sales last week" → {"action":"answer","blocks":[{"type":"report","report":"sales_summary","period":{"kind":"named","name":"last_week"}},{"type":"trend","measure":"sales","period":{"kind":"named","name":"last_week"},"compare_to":{"kind":"previous"}}]}
"compare August and September" → {"action":"answer","blocks":[{"type":"compare","side_a":{"scope":{"kind":"all"},"period":{"kind":"month","year":{year},"month":8}},"side_b":{"scope":{"kind":"all"},"period":{"kind":"month","year":{year},"month":9}}}]}
"chai vs coffee this month" → {"action":"answer","blocks":[{"type":"compare","side_a":{"scope":{"kind":"dish","name":"chai"},"period":{"kind":"named","name":"this_month"}},"side_b":{"scope":{"kind":"dish","name":"coffee"},"period":{"kind":"named","name":"this_month"}}}]}
"which dishes are dying" → {"action":"answer","blocks":[{"type":"ranking","by":"dish","order":"falling","period":{"kind":"named","name":"last_30_days"},"compare_to":{"kind":"previous"}}]}
"pichle hafte sale kam kyun thi" → {"action":"answer","blocks":[{"type":"trend","measure":"sales","period":{"kind":"named","name":"last_week"},"compare_to":{"kind":"previous"}},{"type":"what_changed","period":{"kind":"named","name":"last_week"},"compare_to":{"kind":"previous"}}]}
"which dishes did badly this year" → {"action":"answer","blocks":[{"type":"ranking","by":"dish","order":"bottom","period":{"kind":"named","name":"this_year"}}]}
"which dish performed best since august this year" → {"action":"answer","blocks":[{"type":"ranking","by":"dish","order":"top","period":{"kind":"since","start":"{august_first}"}}]}
(previous plan: dish_details, dish "masala chai", period this_month) "and last month?" → {"action":"answer","blocks":[{"type":"report","report":"dish_details","dish":"masala chai","period":{"kind":"named","name":"last_month"}}]}
(previous plan: trend, sales, period 2026-12-14 to 2026-12-20, compare_to 2026-12-07 to 2026-12-13) "and last month?" → {"action":"answer","blocks":[{"type":"trend","measure":"sales","period":{"kind":"named","name":"last_month"},"compare_to":{"kind":"previous"}}]}
(previous plan: ranking, dish, unsold, period 2026-11-01 to 2026-11-30) "leave out the ones that didn't sell" → {"action":"answer","blocks":[{"type":"ranking","by":"dish","order":"bottom","period":{"kind":"range","start":"2026-11-01","end":"2026-11-30"}}]}
"which dish sells best on rainy days" → {"action":"unsupported","message":"I have no weather records.","closest":[{"type":"ranking","by":"dish","order":"top"}]}"""


def build_system_prompt(today: date) -> str:
    year = today.year
    august = date(year if today.month >= 8 else year - 1, 8, 1)
    examples = _EXAMPLES.replace("{august_first}", august.isoformat()).replace("{year}", str(august.year))
    return (
        _RULES.format(catalogue=catalogue_for_prompt(skip=_NOT_OFFERED))
        + "\n\n"
        + examples
        + f"\n\nToday is {today:%A %-d %B %Y} (IST)."
    )


def build_user_message(question: str, previous: RouterDecision | None, previous_question: str | None) -> str:
    if previous is None:
        return f"Question: {question}"
    parts = [f"Previous question: {previous_question}"] if previous_question else []
    parts.append(f"Previous plan: {previous.model_dump_json(exclude_none=True)}")
    parts.append(f"Question: {question}")
    return "\n".join(parts)
