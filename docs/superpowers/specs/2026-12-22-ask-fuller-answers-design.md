# Ask: fuller answers from model-planned blocks

**Date:** 2026-12-22
**Status:** Approved 2026-12-23. The chat screen was replaced by one living page, in the Scrapbook look, the same day.
Step 0 (the two corrected figures) is built. Plan: `../plans/2026-12-23-ask-fuller-answers.md`.
**Replaces:** §1 (multi-step questions) and §2 (drill-down) of `2026-09-20-ask-v3-composed-questions-design.md`.
That design's other parts (reorder suggestions, pins, sharing, target, voice, insight line) still stand as later work.

"Proposed" marks a choice made in this document rather than one agreed in conversation.

## Why

Ask answers each question with one of 20 fixed reports: one card, one caption, then nothing. The owners should get
a complete answer: the figure, how it compares, what moved, and somewhere to go next.

Three gaps cause most of the "minimal" feeling:

- A question that needs two reports can't be answered. "Compare August and September" is refused by design.
- Nothing says what changed. The owner sees sales are down and has to go looking.
- Answers stop. There is nothing to tap, and an unsupported question is a dead end.
- It looks like an old chat system, and changing one detail means typing the question again.

## Goals

1. One question gives one answer made of 1 to 5 blocks, chosen for that question.
2. Any two past periods, dishes or categories can be compared.
3. "Why was last week slow?" shows what moved most, in plain words.
4. Every answer, including "I can't answer that", offers a next step.
5. A simple question still gets a short answer. "Cash counter today" stays one card.
6. The period, comparison and dish can be changed in place, without retyping.

## Not in this project

- New subjects: dish profit, purchases, staff, waste, Mary's Kitchen. They come next, as new blocks on this base.
- Pinning, sharing, saved chats, voice, scheduled answers.
- Forecasts, advice, or free-form SQL.
- Any action that changes data. Ask only reads.

## What would make this a failure

- A wrong number, or two numbers in one answer that disagree without saying why.
- A stated cause the data can't support ("sales fell because of the rain").
- Every answer becoming a long dashboard.

## Rules that don't change

- **The model never writes a figure.** It chooses blocks and parameters. Code computes numbers and writes every
  sentence that contains one.
- **Sales data stays on the server.** The model gets what it gets today: the question, the previous question and
  plan, the date, and the catalogue. No results are sent to it.
- **Every block shows its period**, so a misread question is visible.
- Owner only, Lily only, as today.

## Approaches considered

| | How | Trade-off |
|---|---|---|
| A. Answer packs | Model picks one of a few fixed bundles | Quickest, but still a fixed menu |
| **B. Model-planned blocks (chosen)** | Model picks and arranges blocks, code fills them | Handles new combinations with one model call. It plans before seeing data, so it can't react to a surprise; the "what changed" block covers most of that |
| C. Model investigates | Model reads results and decides what to check next | Best for open "why" questions. Slower, costs more, sends sales figures to OpenAI, and can misstate a number |

B can grow into C later, since C would use the same blocks.

## What the owner sees

One page that changes, not a chat. The owner chose this from a clickable mockup on 2026-12-23
(private page: https://claude.ai/artifact/HSdHJcCA1eq13AuFYqYTSy; made-up figures).

```text
‹ Back                                       Recent

Why was last week slow?                        <- the question is the page title
[ Last week v ]  [ All sales v ]               <- change in place

Sales were ₹X, down Y% on 7–13 Dec.            <- headline (code)
Bills including GST
[ Sales | Items sold ]  [ Week before | 4 weeks earlier ]
[ bars, day by day; tap one to open that day ]
How this adds up

What changed                                   <- what_changed
  Tuesday                          −₹X  ›
  Masala Chai                      −₹X  ›
  These overlap, so they don't add up to the total. Item sales before GST.

Dishes   [ Best | Rising | Falling ]
  Chicken Ramen     59 sold        ₹X  ›

[ Ask or change something…            ] [ Ask ]
```

- **Opening:** today's sales so far against the same weekday last week, the last seven days, then "Worth a look": the
  morning digest's warnings, last week, and the dish that rose most. Three questions to try. It uses ready-made plans,
  so opening the page makes no model call.
- **What was asked comes first.** "Which dishes sold best" leads with the dish list and puts the chart after it.
- **Going deeper.** A bar, a dish or a row under "What changed" opens its own page. Back returns to the page before, as it
  was, and so does the phone's own Back button.
- **Changing in place.** The two pills and the toggles replace the answer without leaving the page. The title then says what
  is shown ("Best dishes, last week"), because the original question may no longer match.
- **Two dishes** have their own page, with a pill for each dish and one for the period.
- **Typing** stays for new questions and changes, in English, Hindi or Hinglish. "And last month?" changes the current page.
  A new question starts fresh.
- **Recent** lists the last eight pages. It is kept only while Ask is open, since Ask saves no questions.

Phone first, one column; two columns on a desktop. Up and down use a word or sign as well as colour. Charts have a text
summary for screen readers, and every bar is a real button.

### The Scrapbook look

The app's own colours and type, with four additions, used only here:

- a hand-drawn green underline below the page title;
- a small line-drawn coffee cup beside the title on the opening page and when Ask can't answer;
- today's sales on a paper note held with tape, very slightly tilted;
- "What changed" on a taped paper note, not tilted.

Prices, buttons, charts and lists stay plain. No new shadows or gradients, and no painting from the moodboard. The
additions work in dark mode and don't move. `DESIGN.md` records them when the page is built.

## The blocks

The model chooses from five. The headline, the controls and the page's dish list are not among them:
code adds those.
A one-block answer keeps that card's existing caption as its only sentence, with no separate headline.

| Block | Shows | Parameters |
|---|---|---|
| `report` | One of the existing report cards, except `compare_periods`, which `compare` replaces | report, period, dish, limit |
| `trend` | A measure by day, week or month, with an optional second period | measure, scope, period, compare_to |
| `compare` | Two sides next to each other with the difference | measures, side A, side B (each a scope and a period) |
| `ranking` | Dishes or categories: top, bottom, rising or falling | by, order, scope, period, compare_to, limit |
| `what_changed` | What moved most between two periods | scope, period, compare_to |

- **Measure:** `sales`, `orders`, `quantity`, `average_order`.
- **Scope:** everything, food, beverages, one category, or one dish. Dish and category names are copied as the owner
  wrote them and matched in code, as dishes are today.
- **compare_to:** `previous`, or any period the owner named.

Measures that make no sense for a scope are rejected: `average_order` only works for everything, and `quantity`
works for any scope, because the page offers "Items sold" for the whole café too. `orders` for a scope means orders containing it. `rising` and `falling` need `compare_to`.

### Examples

| Question | Plan |
|---|---|
| cash counter today | report(cash_counter) |
| how were sales last week | report(sales_summary), trend(compare_to previous) |
| compare August and September | compare(sales, orders, average_order), trend, what_changed |
| chai vs coffee this month | compare(chai, coffee), trend per dish |
| which dishes are dying | ranking(dish, falling, last 30 days vs previous) |
| pichle hafte sale kam kyun thi | trend, what_changed |

## The plan the model returns

`RouterDecision` becomes:

```text
action    answer | clarify | unsupported
blocks    1 to 5 blocks            (answer)
message   one sentence, no figures (clarify, unsupported)
closest   0 to 2 blocks            (unsupported: the nearest thing Ask can show)
```

Code checks everything and trusts nothing:

- 1 to 5 blocks, every id and parameter valid, no duplicates. `period_summary` must be the only block.
- An unclear or unknown dish or category turns the whole question into a clarification, as today.
- A bad period becomes a clarification with the existing wording.
- If a plan still fails validation, Ask says it couldn't work that out and offers suggestions. It never shows part of
  a plan as if it were the whole answer.
- If a valid block fails while running, the others show and that block says it couldn't load.

**One flat block shape** (proposed). A block is a single object: a `type`, plus every parameter as a nullable field. Code
rejects a field that doesn't belong to its type. This avoids unions nested several levels deep, which strict mode may
limit. `test_router_schema_is_strict_mode_safe` is extended to cover it, and step 1 makes one real call with the full
schema before any block is built.

The prompt tells the model to use the fewest blocks that answer the question, and to add `what_changed` only when the
owner asks why, or asks for a comparison of sales.

## How numbers are worked out

One new module, `backend/app/ask/metrics.py`, computes measure × scope × period for every new block, so blocks can't
disagree with each other. Results are aggregated in SQL.

**Old cards use it too.** `sales_summary`, `best_days`, `top_items` and `category_performance` show the same figures as the
new blocks, so inside Ask they read from this module and keep their data shape. Otherwise a card and a chart in one answer
could differ. The morning digest reads some of the same reports, so its tests must still pass.

**Days** are IST calendar days, using `periods.py`. An order belongs to the day it was created, and only paid orders count,
as now. A period that is still running needs exact start and end times rather than whole days, so `ResolvedPeriod` gains
an optional cut-off time.

**Money.** An order's total includes GST and is rounded down to a rupee. A dish line is before GST. They can't be mixed:

- Everything: paid order totals, including GST. This matches the existing sales card.
- Any scope, ranking or breakdown: item sales before GST, labelled "before GST".
- `what_changed` uses item sales before GST throughout, so its parts share one basis. The headline above it can differ
  slightly in percentage; the label explains it.

**Dishes** are grouped by the menu item's current name, not by the name printed at the time, so a rename doesn't look like one
dish dying and another appearing. Two menu items with the same name count as one dish. A dish counts in the category it is in now.

**Comparing fairly**

- `previous` is the stretch just before, of the same kind: week to week, month to month. For a single day it is the
  same weekday a week earlier (proposed), as the morning digest already does. "Today vs yesterday" still works because the
  owner named both.
- If a period is still running, the other side is cut to the same point: 1–22 December up to 3 pm against
  1–22 November up to 3 pm. The label says so.
- If the lengths still differ (31 days vs 30), the average per trading day is shown too.
- A trend lines the two periods up by position: first day against first day. Days with no sales show as zero.
- Nothing before means "no earlier sales to compare with", not "up 100%".

### `what_changed`

1. Work out the change in item sales. Under 5% either way, say sales were about the same and stop.
2. Split it into fewer or more orders, and smaller or bigger orders. With N orders of average A, the change is
   `(N1 − N0) × A0 + N1 × (A1 − A0)`, which always adds up exactly.
3. Look for where it happened: weekday, dish, category, time of day, and dine-in or parcel items. In each, find the
   largest mover in the same direction as the total.
4. Show the orders line plus up to three movers (two weekdays count as one, with a row each), largest first, only if a mover accounts for at least 20% of the change.
   Don't show a category and a dish inside it when the dish explains most of the category.
5. If nothing reaches 20%, say the change was spread evenly.
6. If cancelled orders' value rose by at least 20% of the drop, add a line on cancellations.

Weekdays are compared by average per occurrence, so a month with five Saturdays isn't "a better Saturday". The weekday
line is left out for periods under seven days.

The wording says where and when, never why. The 5% and 20% limits are proposed starting points, kept as named constants
to tune on real weeks.

## Taps, controls and dead ends

These replace the row of follow-up buttons in the first version of this design. The controls, the tappable rows and the
dish list already offer the same steps.

- **Taps.** A bar opens that day, week or month. A dish opens that dish over the same two periods. A row under "What
  changed" opens the day, dish or category it names; a time of day or parcel row is not tappable.
- **Controls.** Changing a pill or toggle sends the current plan and the one change. Code applies it to every block it fits.
  A control is shown only when it applies: a cash counter card has a period but no dish.
- **Dish list.** Code adds one to any sales answer that has none: all dishes, or the rest of its category for one dish.

None of these uses the model, so they are quick and cost nothing. The server validates each plan exactly like a model plan.
The next typed question can follow on from whatever page is open.

An unsupported question shows the one-line reason, then rows made from `closest`. If there are none, three standard
questions are offered.

## API and rollout

- `POST /ask` accepts either `question` or `plan`, plus `previous` and `previous_question`. A `plan` may carry one `change`.
- The response gains `kind: "answer"` with `title`, `headline`, `plan`, `controls`, `blocks` (each with type, title, period
  labels, data, and optional caption) and `suggestions`.
- The website and the server deploy separately, so versions will briefly mix. The new client sends `blocks: true`. Without
  it, the server returns the old shape for a single report and an "update the page" message for anything else. An
  old-format `previous` is ignored, not rejected.
- No database change and no new dependency. Charts use Recharts, already installed.

## Existing problems this touches

Found while reading the code, not yet reproduced with data:

1. **`get_time_comparison_tool` counts days in UTC, not IST,** and "today vs yesterday" compares today so far with all of
   yesterday, so sales look down until closing. The new `compare` block replaces it inside Ask.
2. **`get_parcel_vs_dinein_tool` overstates dine-in.** It subtracts parcel items before GST from order totals including GST.
   It needs fixing at the source.

The MCP server (`backend/app/mcp/tools.py`) uses both functions too, so they are fixed at the source in a separate PR, which
corrects both places. That PR lands before step 3, because `what_changed` can sit beside the dine-in card.

## Files

| Area | Change |
|---|---|
| `backend/app/ask/metrics.py` | new: the shared calculations |
| `backend/app/ask/blocks.py` | new: block types, validation, running a plan |
| `backend/app/ask/changes.py` | new: `what_changed` |
| `backend/app/ask/router.py`, `service.py`, `captions.py`, `entities.py` | plan schema and prompt, new flow, headlines, category matching |
| `backend/app/api/v1/endpoints/ask.py` | accepts a plan |
| `frontend/src/components/ask/` | one component per new block; existing renderers stay |
| `frontend/src/pages/analytics/AskView.tsx`, `src/api/ask.ts` | the living page, controls, tapping |
| `backend/scripts/ask_eval.py` | new questions |

The morning digest keeps working as it is.

## Testing

- **Numbers:** hand-worked cases for each measure and scope, including GST rounding, IST midnight, a renamed dish, a
  running period, unequal months and an empty earlier period.
- **`what_changed`:** built-up weeks with a known answer: fewer orders, smaller orders, one bad day, one dish, an even
  spread, no real change. The two parts of the split must add up to the change.
- **Agreement:** the same measure, scope and period gives the same figure in every block and in every old card that
  shows it.
- **Plans:** invalid ones are rejected, including plans sent directly by a client. Non-owners are refused.
- **Model:** at least 30 questions in English, Hindi and Hinglish against the real model. All 15 existing cases must keep
  a correct answer, except "compare august and september", which should now work. Simple questions must stay at one or
  two blocks. Note time and tokens per question, compared with today.
- **Taps and controls:** each one gives a valid plan, never calls the model, and the title always matches the answer.
- **Screen:** phone and desktop, light and dark, long dish names, empty results, one failed block.

## Order of work

Each step is usable and can ship by itself.

1. **Calculations** with tests, the old cards moved onto them, and the schema check. Nothing new is visible.
2. **The living page** with `report`, `trend`, `compare` and `ranking`, taps, controls and no dead ends.
3. **`what_changed`.** "Why" questions work, and its note appears on the page.

The mockup needed before step 2's screens was shown on 2026-12-23, and the owner chose Scrapbook.

## To decide

1. **Save questions?** Ask keeps none, so nobody can see where it lets the owners down. Recommended: store the question,
   the plan and whether it was answered, for 90 days, visible to the owner only. It needs one small table, so it is left
   out unless approved.
2. **Real questions.** Two or three from the owners would test the block list before it is built.
