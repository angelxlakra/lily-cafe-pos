# Ask Fuller Answers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ask answers one question with 1 to 5 blocks (figure, trend, comparison, ranking, what changed) on one living page that the owner can tap and change in place.

**Architecture:** The model returns a plan of blocks and parameters. `blocks.py` validates it and fills each block from one shared calculation module, `metrics.py`. Code writes every sentence containing a figure. Taps and controls send a ready-made plan through the same validation, with no model call.

**Tech Stack:** FastAPI, SQLAlchemy, SQLite, Pydantic 2.12, OpenAI SDK 2.14 (strict structured output), React 18, Recharts 3, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-22-ask-fuller-answers-design.md`

## Global Constraints

- The model never writes a figure, and no results are sent to it. It gets the question, previous question and plan, date and catalogue.
- Ask only reads. Owner only, Lily only.
- Every block shows its period. Wording says where and when, never why.
- Paid orders only, on the IST day they were created. Whole café = `Order.total_amount` (includes GST). Any narrower scope, ranking or breakdown = `OrderItem.subtotal`, labelled "before GST".
- Dishes are grouped by the menu item's current name; same-named menu items count as one dish. Categories and beverage/food use the menu item's current values.
- No new dependency and no database change.
- `backend/tests/test_ask_digest.py` passes unchanged except for the `ReportContext` call named in Task 5.
- Python runs through `uv run`, from `backend/`. PRs target `pre-release`.
- The repo is public: no real sales figures, customer or staff names in tests, fixtures or screenshots.
- Every task ends with the whole suite green: `uv run pytest -q`, and for screens `npm test && npm run build`, on Node 22 or later. (`npm run lint` can't run: the repo has no ESLint config.)
- Deploy the server before the website.
- Don't commit `docs/ask-moodboard/`: the repo is public and the page holds other artists' paintings. It is at `/Users/angelxlakra/dev/lily-cafe-pos/docs/ask-moodboard/index.html`.

## Review Focus

1. **Asked before opening, with no sales yet today:** says "No sales yet today", never "down 100%". (Task 6)
2. **The earlier period starts before the first recorded order:** shown with "Records start 10 Nov 2025" using the real first date, so growth isn't overstated. (Task 6)
3. **Both sides of a comparison are the same:** asks what to compare instead of showing a row of zeros. (Task 4)
4. **The two periods overlap ("this week vs this month"):** shown, with "These periods overlap". (Task 6)
5. **A button tapped the next morning:** still opens the day it named, because taps carry real dates, not "yesterday". (Task 7)

## Before starting

- This plan and the spec are committed to `pre-release`, or new worktrees won't contain them.
- `OPENAI_API_KEY` is set in the worktree's `backend/.env` (Tasks 4, 5, 6 and 10 make real model calls).
- **Mockup: done.** On 2026-12-23 the owner chose the living page in the Scrapbook look. The clickable page is `/Users/angelxlakra/dev/lily-cafe-pos/docs/ask-living-page/index.html` (not in git), also private at https://claude.ai/artifact/HSdHJcCA1eq13AuFYqYTSy. Its figures and typed-question matching are fake: copy the look and behaviour, never the code that works out numbers.

## Pull requests

| PR | Tasks | What the owner notices |
|---|---|---|
| A | 1 | Dine-in and "today vs yesterday" figures are right |
| B | 2–3 | Nothing new |
| C | 4–8 | The living page: compare any two periods or dishes, tap and change in place, no dead ends |
| D | 9–10 | "Why" questions work, with "What changed" |

A must merge before D. B to D merge in order. Each starts from an up-to-date `pre-release` in its own worktree. C is one PR because Task 6 would leave the old screen saying "refresh the page" until Task 8 is in.

## Files

| File | Responsibility |
|---|---|
| `backend/app/ask/metrics.py` (new) | Measure × scope × period, as totals, by time, by dish, by category |
| `backend/app/ask/periods.py` | Cut-off time, previous period, fair alignment |
| `backend/app/ask/router.py` | Plan schema and prompt |
| `backend/app/ask/blocks.py` (new) | Plan validation, name matching, running blocks |
| `backend/app/ask/changes.py` (new) | `what_changed` |
| `backend/app/ask/taps.py` (new) | Tap targets, controls, suggestions |
| `backend/app/ask/service.py`, `captions.py` | Flow; headlines |
| `backend/tests/ask_helpers.py` (new) | `make_dish(db, name, category, *, beverage=False)`, `paid_order(db, when_ist, lines, *, gst_paise=0, parcel=False, status=OrderStatus.PAID)`; `lines` is `[(MenuItem, quantity)]` |
| `frontend/src/components/ask/blocks/{Trend,Compare,Ranking,WhatChanged}.tsx`, `AnswerPage.tsx`, `AskHome.tsx`, `Controls.tsx` (new) | One component per block, the page that arranges them, the opening page, the pills and toggles |

---

### Task 1: Correct the two shared analytics functions (PR A)

**Files:** Modify `backend/app/crud/crud_analytics.py` (`get_time_comparison_tool`, `get_parcel_vs_dinein_tool`). Test: `backend/tests/test_analytics_fixes.py`, plus `backend/tests/ask_helpers.py`.

**Interfaces:** Produces `get_time_comparison_tool(db, period, now: datetime | None = None)`, where `now` is timezone-aware. JSON shapes don't change.

- [ ] **Step 1: Write failing tests**

```python
def test_today_is_the_ist_day(db_session):
    # 01:00 IST on 20 Sep is still 19 Sep in UTC
    paid_order(db, ist(2026, 9, 20, 1), [(chai, 1)])          # ₹30
    r = json.loads(get_time_comparison_tool(db, "today_vs_yesterday", now=ist(2026, 9, 20, 2)))
    assert r["current"]["orders"] == 1 and r["previous"]["orders"] == 0

def test_yesterday_is_cut_at_the_same_time(db_session):
    # yesterday: one order at 11:00, one at 20:00; now is 12:00
    assert r["previous"]["orders"] == 1

def test_dine_in_is_dine_in_items_before_gst(db_session):
    # parcel line 10000 paise, dine-in line 20000 paise, GST 1500 paise
    assert r["parcel"]["revenue_rupees"] == 10000
    assert r["dine_in"]["revenue_rupees"] == 20000
    assert r["parcel"]["revenue_percentage"] == 33.33
    # that one mixed order counts on both sides, so each average is right
    assert r["parcel"]["order_count"] == 1 and r["dine_in"]["order_count"] == 1
```

- [ ] **Step 2:** `uv run pytest tests/test_analytics_fixes.py -v` → all three FAIL.
- [ ] **Step 3: Implement.** Week and month comparisons also use IST days, and the previous month is capped at its own last day. Dine-in revenue is the sum of lines with `is_parcel == False`; revenue percentages use the sum of both. A dine-in order is one with at least one dine-in line, so a mixed order counts on both sides and order percentages can pass 100% together; the docstring says so.
- [ ] **Step 4:** `uv run pytest -q` → all pass.
- [ ] **Step 5:** Commit `fix(analytics): IST days, fair comparison and dine-in before GST`.

---

### Task 2: Periods that compare fairly (PR B)

**Files:** Modify `backend/app/ask/periods.py`. Test: `backend/tests/test_ask_periods.py`.

**Interfaces:** Produces
- `ResolvedPeriod(start_day, end_day, label, until_utc: datetime | None = None)`; `end_utc` returns `until_utc` when set, so `end_iso` follows.
- `previous_of(spec, period: ResolvedPeriod, today: date) -> ResolvedPeriod`
- `align(a: ResolvedPeriod, b: ResolvedPeriod, now: datetime) -> tuple[ResolvedPeriod, ResolvedPeriod]`

- [ ] **Step 1: Write failing tests**

| Test | Expect |
|---|---|
| `previous_of` last_week (14–20 Dec 2026) | 7–13 Dec |
| `previous_of` month March 2026 | 1–28 Feb |
| `previous_of` this_month on 22 Dec | the whole of November (`align` does the cutting) |
| `previous_of` day Tue 15 Dec, today, or yesterday | the same weekday 7 days earlier |
| `previous_of` last_30_days, range or since | the same number of days immediately before |
| `previous_of` this_year | the whole of last year |
| `previous_of` all_time | `PeriodError("There is nothing earlier than all time to compare with")` |
| `align` this_month vs November, now 22 Dec 15:00 | b is 1–22 Nov, `until_utc` = 22 Nov 09:30 UTC, label "1–22 Nov 2026, up to 3 pm" |
| `align` 31 Mar 15:00 vs February | b stays 1–28 Feb, no cut-off |
| `align` two finished periods, or two running ones | both unchanged |
| `align` with b running and a finished | a is cut |

- [ ] **Step 2:** Run the file → new tests FAIL.
- [ ] **Step 3: Implement.** A period is running when `end_day` is today's IST date. The cut keeps the same number of elapsed days and the same time of day, and never passes the other period's own end.
- [ ] **Step 4:** Run the file → PASS.
- [ ] **Step 5:** Commit `feat(ask): previous and aligned periods`.

---

### Task 3: One set of calculations, and the old cards on it (PR B)

**Files:** Create `backend/app/ask/metrics.py`. Modify `backend/app/ask/reports.py`. Test: `backend/tests/test_ask_metrics.py`.

**Interfaces:** Produces

```python
class Measure(StrEnum): SALES="sales"; ORDERS="orders"; QUANTITY="quantity"; AVERAGE_ORDER="average_order"

@dataclass(frozen=True)
class Scope:
    kind: Literal["all", "food", "beverages", "category", "dish"]
    name: str | None = None            # exact current menu or category name

@dataclass(frozen=True)
class Totals:
    sales_paise: int; orders: int; quantity: int
    def value(self, m: Measure) -> float      # rupees, or a count

@dataclass(frozen=True)
class Bucket: start: date; totals: Totals
@dataclass(frozen=True)
class Group: name: str; totals: Totals

ALL = Scope("all")
def totals(db, period, scope=ALL) -> Totals
def item_totals(db, period, scope=ALL) -> Totals        # always OrderItem.subtotal
def by_day(db, period, scope=ALL) -> list[Bucket]       # every day, zeros included
def bucketed(days: list[Bucket], size: Literal["day","week","month"]) -> list[Bucket]
def by_dish(db, period, scope=ALL) -> list[Group]
def by_category(db, period, scope=ALL) -> list[Group]
def trading_days(days: list[Bucket]) -> int             # days with at least one order
def first_order_day(db) -> date | None
```

- [ ] **Step 1: Write failing tests**
  - `test_whole_cafe_includes_gst`: subtotal 10000, GST 500, total 10500 → `totals` 10500 paise, `item_totals` 10000.
  - `test_ist_midnight`: orders at 23:59 and 00:01 IST fall on different days.
  - `test_scope_orders_counts_each_order_once`: one order with two lines of the same dish → `orders == 1`.
  - `test_renamed_dish_is_one_dish`: line printed "Chai", menu item now "Masala Chai" → one group, "Masala Chai", both sales.
  - `test_same_named_items_are_one_dish`: two `MenuItem` rows named "Brownie" → one group, summed.
  - `test_quiet_days_are_zero`: `by_day` over 7 days with 2 selling days → 7 buckets, `trading_days == 2`.
  - `test_all_time_starts_at_first_order`: `by_day` begins on `first_order_day`.
  - `test_cutoff_is_respected`: `until_utc` at 15:00 leaves out the 16:00 order.
  - `test_unpaid_and_cancelled_are_ignored`.
  - `test_cards_agree_with_metrics`: `sales_summary`, `best_days`, `top_items`, `category_performance`, `dish_details` equal `metrics` for the same period, with one renamed and one duplicated dish in the data.
- [ ] **Step 2:** Run → FAIL (no module).
- [ ] **Step 3: Implement `metrics.py`.** Aggregate in SQL and join order lines to `MenuItem` by id. Weeks start on Monday; week and month buckets are sums of days.
- [ ] **Step 4: Move the cards.** The five cards in the last test read these fields from `metrics`: sales, orders, average, days, dish quantity and revenue, category revenue and order count. Everything else in them (payment split, veg ratio, price) stays as it is, and so do their data keys. `dish_details` isn't in the spec's list; it is here because it looks up only the first of two same-named items and would disagree. The functions in `crud_analytics.py` don't change, since MCP uses them.
- [ ] **Step 5:** `uv run pytest -q` → all pass, including `test_ask_digest.py`.
- [ ] **Step 6:** Commit `feat(ask): shared sales calculations behind the cards`.

---

### Task 4: The plan and its checks (PR C)

**Files:** Modify `backend/app/ask/router.py`, `entities.py`. Create `backend/app/ask/blocks.py`. Test: `backend/tests/test_ask_plans.py`; extend `test_router_schema_is_strict_mode_safe`.

**Interfaces:** Produces, in `router.py`:

```python
class PreviousOut(BaseModel): kind: Literal["previous"]
class ScopeOut(BaseModel): kind: Literal["all","food","beverages","category","dish"]; name: str | None
class SideOut(BaseModel): scope: ScopeOut; period: PeriodOut | None

class BlockOut(BaseModel):              # one flat shape; unused fields are null
    type: Literal["report","trend","compare","ranking"]   # "what_changed" is added in Task 10
    report: BlockReportId | None; dish: str | None; limit: int | None
    measure: Measure | None; measures: list[Measure] | None
    scope: ScopeOut | None; period: PeriodOut | None; compare_to: PeriodOut | PreviousOut | None
    side_a: SideOut | None; side_b: SideOut | None
    by: Literal["dish","category"] | None
    order: Literal["top","bottom","rising","falling"] | None

class AskPlan(BaseModel):               # sits beside RouterDecision until Task 6
    action: Literal["answer","clarify","unsupported"]
    blocks: list[BlockOut]; message: str | None; closest: list[BlockOut]
```

`BlockReportId` is every report id except `compare_periods`. `what_changed` stays out of the schema and prompt until Task 10, so PR C never offers a block it can't fill.

In `blocks.py`: `class PlanError(ValueError)`, `class Clarify(Exception)` with `message` and `candidates`, `ReadyBlock` (a frozen dataclass: the `BlockOut` with periods resolved and aligned, names exact, defaults filled), and `check_shape(blocks: list[BlockOut]) -> None` (raises `PlanError`; no database), and `prepare(db, blocks: list[BlockOut], now: datetime) -> list[ReadyBlock]`, which calls `check_shape` first.

Fields allowed per type, everything else must be null:

| Type | Required | Optional (default) |
|---|---|---|
| report | report | period (the report's own), dish, limit (10) |
| trend | measure | scope (all), period (this_month), compare_to |
| compare | side_a, side_b | measures (`sales`, `orders`; plus `average_order` when both scopes are all) |
| ranking | by, order | scope (all), period (this_month), compare_to, limit (10) |
| what_changed (from Task 10) | none | scope (all), period (this_month), compare_to (previous) |

- [ ] **Step 1: Prove the schema with the real model before building on it.** Write the types, then make one throwaway direct call with `response_format=AskPlan`, a one-line prompt and "compare august and september". Expected: a parsed `AskPlan`. If strict mode rejects the schema, stop and report the error; don't loosen strict mode. `RouterDecision`, the prompt and the service are untouched in this task.
- [ ] **Step 2: Write failing tests**
  - `PlanError` for: 0 or 6 blocks; a field that doesn't belong to its type; duplicate blocks; `period_summary` with another block; `average_order` with a narrower scope; `rising` or `falling` without `compare_to`; ranking by category with a dish scope.
  - `test_same_sides_asks`: identical sides → `Clarify("Those are the same thing. What should I compare it with?")`.
  - An unclear dish raises `Clarify` with candidates; an unknown category raises `Clarify` listing category names.
  - A future month raises `Clarify` with the existing period wording.
  - A dish no longer on the menu still resolves.
  - `limit` is clamped to 1–50.
  - The schema test walks the new model and finds no `oneOf`.
- [ ] **Step 3:** Run → FAIL. **Step 4:** Implement; rename `match_dish` to `match_name`, used for dishes and categories, and remove repeated names before matching so an owner is never offered the same dish twice. Run → PASS.
- [ ] **Step 5:** Commit `feat(ask): block plans and validation`.

---

### Task 5: Prompt and model checks (PR C)

**Files:** Modify `backend/app/ask/router.py`, `llm.py`, `backend/scripts/ask_eval.py`. Test: `backend/tests/test_ask_plans.py`.

**Interfaces:** Produces `build_plan_prompt(today) -> str`, `build_plan_message(question, previous: AskPlan | None, previous_question) -> str`, and `OpenAIRouter.plan(question, previous, today, previous_question=None) -> AskPlan`. `OpenAIRouter.last_usage: tuple[int, int] | None` holds input and output tokens for both `decide` and `plan`. The old path keeps working.

- [ ] **Step 1: Record the baseline first.** Add `last_usage`, print time and tokens per question in `ask_eval.py`, and run it with today's prompt. Save the totals for the PR description.
- [ ] **Step 2: Write the new prompt.** Keep today's rules on periods, dish names, follow-ups and languages. Add: use the fewest blocks that answer the question; for "why" questions, use a sales trend against the previous period for now; copy category names as written; leave every field a block doesn't use as null; on `unsupported`, put up to two nearest blocks in `closest`. `compare_periods` is not in its catalogue. Examples are the six in the spec's table, without `what_changed`, plus a follow-up and a weather question.
- [ ] **Step 3: Move `ask_eval.py` to `plan`.** Each case is `(question, expected block types in order, max_blocks, period kind | None)`. Keep the 15 existing cases, with "compare august and september" now expecting `compare`. Add the six spec examples, any questions the owners have sent, and enough Hindi and Hinglish to reach at least 30. **Every returned plan also goes through `check_shape`, and a `PlanError` is a failure**, so the check can't pass a plan the server would refuse.
- [ ] **Step 4:** Run it. Expected: every case as expected, simple questions at one or two blocks. Fix the prompt, not the expectations. Put both sets of time and tokens in the PR description.
- [ ] **Step 5:** `uv run pytest -q` → PASS. Commit `feat(ask): prompt for block plans, with 30 checked questions`.

---

### Task 6: Fill the blocks and switch over (PR C)

**Files:** Modify `backend/app/ask/blocks.py`, `service.py`, `captions.py`, `router.py`, `llm.py`, `reports.py`, `digest.py`, `backend/app/api/v1/endpoints/ask.py`. Test: `backend/tests/test_ask_blocks.py`; update `test_ask_service.py`.

**Interfaces:** Produces `run_block(db, block: ReadyBlock) -> AnswerBlock`, `headline(blocks: list[AnswerBlock]) -> str | None`, and `ask(..., blocks: bool = False, now: datetime | None = None)`.

```python
class AnswerBlock(BaseModel):
    type: str; title: str; period_label: str | None; compare_label: str | None = None
    report_id: str | None = None; dish: str | None = None
    caption: str | None = None; data: dict | None = None; error: str | None = None
```

`AskResponse` gains `kind: "answer"`, `headline`, `blocks` and `plan` (the plan as run, every period as real dates). `AskRequest` gains `blocks: bool = False`; its `previous` that doesn't parse as the new plan becomes `None`.

This task makes the switch, in one commit: `AskPlan` is renamed `RouterDecision` and replaces the old one, `plan` becomes `decide`, and the old prompt goes. Also removed: `Comparison`, `compare_periods`, `needs_comparison`, `_compare` and its caption. `ReportContext` becomes `(period, dish, limit)`, and `digest._run` is updated to match.

Block data. Values are rupees or counts; `basis` is `"incl GST"`, `"before GST"` or null (null for anything that isn't money):

| Type | Data |
|---|---|
| trend | `measure, unit, basis, bucket, summary, points: [{date, label, value, previous, previous_date}]` |
| compare | `sides: [label, label], basis, rows: [{measure, unit, a, b, change, change_pct}], per_day: rows \| null, notes: [str]` |
| ranking | `by, order, basis, rows: [{name, quantity, sales, orders, previous_quantity, previous_sales}]` |

**Sentences** (`captions.py`). A block's sentence is its caption when it is alone. With several blocks, the first block's sentence is the headline.

| First block | Sentence |
|---|---|
| report | its existing caption |
| trend or compare, same scope, two periods | "Sales were ₹71,000, down 11% on the week before." |
| trend, one period | "Sales were ₹71,000 last week. Saturday 19 Dec was highest, at ₹16,000." |
| compare, different scopes | "Chicken Ramen is ahead of Chicken Bibimbap: ₹53,000 against ₹41,000 this month." If equal: "… are level at ₹X …" |
| ranking top, bottom | "Chicken Ramen sold best this month: 212 portions." / "Potato Wedges sold least this month: 3 portions." |
| ranking rising, falling | "Potato Wedges fell the most, from 64 portions to 41." If none: "No dish fell in this period." |
| what_changed (Task 9) | the change in item sales: "Item sales were down ₹9,000 (11%) on the week before." Its lines follow |

A scope is named first: "Beverages sales were …". The figure's measure follows the block: "Orders were 142, down …". The earlier period reads "the week before" or "the month before" for `previous` weeks and months, "the same day last week" for a day, "the 30 days before" for other lengths, and its own label ("August 2026") when the owner named it. A cut period adds "by the same point".

**One rule for "the same":** a change under `SAME_BELOW = 0.05` (defined in `captions.py`, used by Task 9 too) reads "about the same as the week before (₹X against ₹Y)". No percentage is written, so a headline and "What changed" can't disagree.

**GST in a comparison:** if either side is narrower than the whole café, both sides use `item_totals` and the block says "before GST".

- [ ] **Step 1: Write failing tests**
  - One test per row of the sentence table except `what_changed`, with the figures shown there.
  - `test_three_percent_is_the_same`: a 3% drop reads "about the same" in the headline, and nothing in the answer says "down".
  - `test_mixed_scopes_share_a_basis`: whole café against Beverages, with GST in the data → both sides before GST, `basis == "before GST"`.
  - Trend: up to 35 days gives daily points, up to 26 weeks weekly, longer monthly. Two periods line up by position, and the shorter one is padded with null, not zero.
  - Compare: 31 vs 30 days adds `per_day`, using trading days. A zero earlier side gives `change_pct` null and the note "No earlier sales to compare with".
  - Ranking: dishes by quantity, categories by sales. `bottom` includes dishes on the menu that sold none. `falling` lists only dishes that fell, biggest drop in quantity first.
  - `test_no_sales_yet_today`: empty today against last week → headline "No sales yet today."; no "100%" anywhere in the response.
  - `test_records_start_note`: earlier period begins before `first_order_day` → note "Records start 10 Nov 2025".
  - `test_overlap_note`: this week vs this month → note "These periods overlap".
  - `test_same_figure_everywhere`: sales for one period match across `sales_summary`, `trend` (summed) and `compare`.
  - One block keeps its caption and has no headline; two or more have a headline and no captions.
  - One block raising → its `error` is "This part couldn't load." and the others still show.
  - `PlanError` → `kind="unsupported"`, "I couldn't work that out. Try asking it another way."
  - Old client (`blocks` false): a single `report` returns today's shape exactly; anything else returns `clarify` with "Please refresh the page to see this answer."
  - An old-format `previous` is accepted and ignored. A non-owner gets 403.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3: Implement** the blocks, sentences and switch.
- [ ] **Step 4:** `uv run pytest -q` → PASS, and `uv run python scripts/ask_eval.py` still as expected after the rename.
- [ ] **Step 5:** Commit `feat(ask): answers made of blocks`.

---

### Task 7: Taps, controls and suggestions (PR C)

**Files:** Create `backend/app/ask/taps.py`. Modify `service.py`, `blocks.py`, `endpoints/ask.py`. Test: `backend/tests/test_ask_taps.py`.

**Interfaces:** Produces

```python
class Tap(BaseModel): label: str; plan: RouterDecision      # label becomes the title of the page it opens
class Controls(BaseModel):                                  # null = that control isn't shown
    period: str | None; scope: ScopeOut | None; sides: tuple[ScopeOut, ScopeOut] | None
    measure: Literal["sales","quantity"] | None; compare_to: Literal["previous","four_weeks"] | None
    order: Literal["top","rising","falling"] | None
class Change(BaseModel):                                    # exactly one field set, else 422
    period: PeriodOut | None; scope: ScopeOut | None; side_a: ScopeOut | None; side_b: ScopeOut | None
    measure: Literal["sales","quantity"] | None; compare_to: Literal["previous","four_weeks"] | None
    order: Literal["top","rising","falling"] | None

def controls(blocks: list[ReadyBlock]) -> Controls
def apply_change(plan: RouterDecision, change: Change, now: datetime) -> RouterDecision
def page_title(blocks: list[ReadyBlock]) -> str             # "All sales, last week"; "Best dishes, last week"; "Masala Chai or Filter Coffee?"
def add_dish_list(blocks: list[ReadyBlock]) -> list[ReadyBlock]
def suggestions(db, closest: list[BlockOut], now: datetime) -> list[Tap]   # at most 3
```

`AskRequest` takes exactly one of `question` or `plan`; both or neither → 422. `change` needs `plan`. `AskResponse` gains `title`, `controls` and `suggestions`. For a typed question `title` is the question; for a tap, its label; after a change, `page_title`. Trend points and ranking rows gain `tap: Tap | null`.

| Tap | Plan |
|---|---|
| a day on a trend | `trend(sales)` by time of day and `ranking(dish, top)` for that day, against the same weekday a week earlier, same scope |
| a week or month on a trend | `trend(sales)` and `ranking(dish, top)` for it, against the one before, same scope |
| a dish | `trend(sales)` for that dish, same two periods |
| a category | `trend(sales)` and `ranking(dish, top)` within it, same two periods |

Every tap plan carries real dates on both sides, never `named` and never `previous`, because "the 22 days before" 1–22 December is not 1–22 November. A one-day `trend` uses the five times of day in Task 9's movers table; add `by_part(db, period, scope) -> list[Bucket]` to `metrics.py`.

`apply_change` sets the field on every block that accepts it. A new period resets `compare_to` to the aligned previous one. `four_weeks` is offered only up to 7 days, and moves the period back 28 days. `add_dish_list` adds `ranking(dish, top)` to an answer with a sales `trend` and no ranking, when there are fewer than 5 blocks: every dish in scope, or for one dish, its category.

- [ ] **Step 1: Write failing tests**
  - One test per row of the tap table, checking the plan, not just the label.
  - `test_taps_carry_real_dates`: a plan made on 22 Dec for "this month" still compares with 1–22 Nov when it runs on 23 Dec.
  - Every tap, suggestion and changed plan passes `prepare`.
  - One test per `Change` field. Changing the period on "which dishes sold best this month" gives the title "Best dishes, last week"; then `order: falling` gives "Falling dishes, last week".
  - `test_controls_only_when_they_fit`: `report(cash_counter)` has a period and nothing else; a month has no `compare_to`; a two-dish comparison has `sides` and no `scope`.
  - `test_dish_list_added_once`: a sales trend gains one; a cash counter card doesn't; an answer with a ranking doesn't gain a second.
  - `test_plan_skips_the_model`: posting a `plan` never calls the router, and works with no `OPENAI_API_KEY`.
  - A tampered plan is refused like a bad model plan; a non-owner gets 403.
  - Unsupported with no usable `closest` → "Sales today", "Best sellers this month", "Compare this week with last week".
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; the model client is created only when there is a question. **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5:** Commit `feat(ask): taps and in-place changes without the model`.

---

### Task 8: The living page (PR C)

**Files:** Create `frontend/src/components/ask/AnswerPage.tsx`, `AskHome.tsx`, `Controls.tsx`, `blocks/Trend.tsx`, `blocks/Compare.tsx`, `blocks/Ranking.tsx`, `answer.ts`. Modify `src/api/ask.ts`, `AskView.tsx`, `renderers.tsx` (remove `ComparePeriods`), `index.css`, `DESIGN.md`, `CHANGELOG.md`. `TodayCard.tsx` goes; its warnings move to `AskHome`. Test: `frontend/tests/askAnswer.test.ts`.

**Interfaces:** Consumes Tasks 6 and 7. `answer.ts` produces, as plain functions:

```ts
changeWord(change: number | null, pct: number | null): string
buildRequest(input: {question: string} | {plan: Plan; change?: Change}, open: Page | null): AskRequest
type Page = {title: string; response: AskResponse; scrollY: number}
openPage(stack: Page[], page: Page): Page[]        // a tap or a question
replacePage(stack: Page[], page: Page): Page[]     // a control
addRecent(recent: Page[], page: Page): Page[]      // newest first, one per title, at most 8
```

- [ ] **Step 1: Failing tests:** `changeWord(-9, -11.25)` → "down 11%"; `changeWord(-2, -3)` → "about the same"; `changeWord(5, null)` → "no earlier sales". `buildRequest({plan}, page)` has no `question` key; `buildRequest({question}, page)` carries `previous` and `previous_question`. `replacePage` keeps the stack's length; `openPage` adds one; `addRecent` drops the older page with the same title and stops at 8.
- [ ] **Step 2: Build the page** to match the mockup. Requests send `blocks: true`. The old `kind: "report"` view stays, for an older server.
  - Order: title, pills, headline and GST label, the block that answers the question, then the rest. An answer that starts with a ranking leads with the dish list.
  - Pills open a sheet: periods; or scopes, with a search box over the dishes. Toggles are worded, never dropdowns.
  - "How this adds up" shows orders × average for both periods, whole café and sales only.
  - A dish page has "Compare with another dish".
  - Back restores the earlier page from memory, with its scroll position, without a request. The phone's Back button does the same, through `history.pushState`.
  - While loading, the title changes at once and controls are disabled. If a request fails, the last page stays, with `describeApiError`, a retry, and the typed words still in the box.
  - Every bar is a button, and each chart has `data.summary` as its label. Everything tappable is at least 48px. After a tap, focus moves to the new page; after a change, it stays on the control.
- [ ] **Step 3: Build the opening page** from one ready-made plan: `compare` today with the same weekday last week, `trend` for the last 7 days, `compare` last week with the week before, `ranking(rising, limit 1)` for this month. "Worth a look" lists the digest's warnings first. Each part that fails is left out, not shown as an error.
- [ ] **Step 4: Add the Scrapbook look** as the spec's list and nothing more: title underline, cup, taped note for today, and the same note style ready for "What changed". Colours come from existing tokens and re-tone in dark mode. Add a short "Ask page" section to `DESIGN.md`, saying these are for this page only.
- [ ] **Step 5:** `npm test && npm run build` → pass.
- [ ] **Step 6: Check in the browser** against a local database, at 360px and desktop, light and dark: open Ask, tap a bar, change the period, tap a dish, compare it with another, press Back all the way out, then type "and last month?" and a question about rain. Also a one-card question, a 40-character dish name, an empty result, one failed block, and the server switched off. Nothing scrolls sideways, and the title always matches the answer. Repeat the taps with the keyboard only and with reduced motion on.
- [ ] **Step 7:** Commit `feat(ask): one living page in place of the chat`.

---

### Task 9: Work out what changed (PR D)

**Files:** Create `backend/app/ask/changes.py`. Modify `blocks.py`, `captions.py`. Test: `backend/tests/test_ask_changes.py`.

**Interfaces:** Produces `what_changed(db, period, earlier, scope=ALL) -> dict` with `verdict` (`"changed" | "flat" | "spread" | "no_earlier"`), `change_rupees`, `change_pct`, `lines: [{kind, text, name, change_rupees, tap}]`, `notes`, `basis`. Also `split_change(s0, n0, s1, n1) -> tuple[float, float]`, the orders part and the size part. Constant `MOVER_SHARE = 0.20`; `SAME_BELOW` comes from `captions.py`.

All figures are item sales before GST. `D = S1 − S0`; `N` is orders and `A = S / N`. The orders part is `(N1 − N0) × A0`, the size part is `N1 × (A1 − A0)`.

| Case (drop shown; a rise mirrors it) | Orders line |
|---|---|
| Orders part is at least 2/3 of D | "Mostly fewer orders, not smaller ones" |
| Size part is at least 2/3 of D | "Mostly smaller orders, not fewer" |
| In between | "Fewer orders, and smaller ones too" |
| The parts pull opposite ways | "Fewer orders, though each was bigger" or "Smaller orders, though there were more" |

Movers, one per kind, with share = the mover's change ÷ D, same direction only:

| Kind | How | Text |
|---|---|---|
| weekday | (average per occurrence now − then) × occurrences now. Add a second weekday if it also passes 20%. Skipped under 7 days | "Tuesday 15 Dec", or "Tuesdays" when the period holds several |
| dish, category | change in sales | "Masala Chai fell the most of any dish" |
| time | before 12, 12–3, 3–6, 6–9, after 9 | "Evenings, 6 to 9 pm, fell the most" |
| parcel | parcel lines against dine-in lines | "Parcel orders fell more than dine-in" |

Each mover also carries its own change in rupees, shown beside it. Its `tap` is Task 7's plan for that dish or category, or for the day when the period holds only one of that weekday. Two weekdays are two lines, each with its own tap, and count as one of the three movers. Time and parcel lines have `tap` null.

- [ ] **Step 1: Write failing tests**, each a built-up fortnight with a known answer: fewer orders; smaller orders; one bad Tuesday; one falling dish; an even spread (`spread`: "The change was spread evenly, with no single cause standing out"); a 4% change (`flat`: "Only a small change, and nothing stands out", nothing else); an empty earlier period; five Saturdays against four with identical Saturdays, which must not name Saturday. Also:
  - `test_split_adds_up`: the two parts of `split_change` sum to `s1 - s0` within 1 paisa, over 200 seeded random cases.
  - A category is dropped when one dish explains at least half of its change.
  - A month of bad Tuesdays says "Tuesdays" with no tap; a week with one bad Tuesday names the date and taps to it.
  - Every tap passes `prepare` and carries real dates.
  - At most three movers, largest share first, and none under 20%.
  - Cancelled value (`OrderStatus.CANCELED`, `Order.subtotal`) up by at least 20% of a drop adds "Cancelled orders also went up, by ₹X". Never on a rise.
  - Two or more lines add the note "These overlap, so they don't add up to the total."
  - No text contains "because", "due to" or "caused".
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement, including its `run_block` case and sentence. The model can't choose it until Task 10. **Step 4:** Run → PASS.
- [ ] **Step 5: Try it on real weeks.** Run it over the last 8 full weeks of a local copy of the database and read the wording. Tune the two constants only if a line is misleading. Keep the output out of git and the PR.
- [ ] **Step 6:** Commit `feat(ask): work out what changed between two periods`.

---

### Task 10: Show what changed, and the final check (PR D)

**Files:** Create `frontend/src/components/ask/blocks/WhatChanged.tsx`; modify `AnswerPage.tsx`, `backend/app/ask/router.py`, `blocks.py`, `CHANGELOG.md`, `backend/scripts/ask_eval.py`. Test: `backend/tests/test_ask_plans.py`.

- [ ] **Step 1:** Add `what_changed` to the schema, `check_shape` and `prepare`, with a test for its defaults. In the prompt, use it only for "why" or a comparison of sales, and restore it in the spec's examples. Update the "compare august and september" case to allow it. Add eval cases "why was last week slow", "pichle hafte sale kam kyun thi", "sales kyun badhi is mahine", each expecting `what_changed`. Run → as expected.
- [ ] **Step 2:** Build "What changed" on its taped note: the orders line, then one row per mover with its change, tappable when it has a `tap`. The notes and "before GST" sit in small text beneath. `flat`, `spread` and `no_earlier` show their one sentence. It comes after the chart on a phone and beside it on a desktop.
- [ ] **Step 3:** `npm test && npm run build`, `uv run pytest -q` and `uv run python scripts/ask_eval.py` → all pass. In the browser, phone and desktop, light and dark: each verdict, then ask why last week was slow, open Tuesday, open a dish, go Back twice, and type "and last month?".
- [ ] **Step 4:** Commit `feat(ask): show what changed`.

---

## Left out

The row of follow-up buttons from the first version of the spec. The controls, tappable rows and dish list cover the same steps.

Saving owners' questions for 90 days. The spec leaves it out unless approved, because it needs a new table. If approved, it is one small extra PR after C.
