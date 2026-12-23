# Recipe chat — plan

Status: **step 1 built locally, uncommitted** (model `gpt-5.6-sol`, `RECIPE_MODEL`). Steps 2-3 not started. Step 1 as built differs from
the sketch below in two ways: saving calls the existing `/costing` endpoints from the page (no `/recipe-chat/commit`), and a
made item that doesn't exist yet is created from the chat with one tap (name from the draft, unit picked) instead of inline sub-recipes.
A message with several dishes becomes several cards (one model call): a strip of tabs with status badges, a one-line summary from the
server, per-card save that moves on to the next card, and a leave warning that counts the dishes still left. Saving is blocked until every
question is answered and every model-picked match is confirmed.
Conversations are saved on the server (`recipe_chat_sessions`, autosaved, the id in the page address) so she can leave, switch device
or come back; a chat is done when every card is saved, removed or handed off, kept a day more, and an unfinished one expires after 14
days. "Open in recipe page" sends the settled lines to the recipe page as unsaved rows; lines with open questions stay on the card. Not yet in `INVENTORY_PLAN.md`; when agreed it needs its own row in that
file's decisions log (it is an AI feature, and 2026-11-02 said "AI insights and alerts wait for a second pass").
PRs for this work target `pre-release`.

## What and why

Mary sets up a recipe for every dish and every kitchen-made item (sauces, masalas) by hand on the recipe page.
This adds a **recipe chat**: she types or pastes a recipe in Hindi, English or Hinglish, the AI turns it into a
draft (ingredients, amounts, batch yield, sub-recipes), matches each ingredient to an inventory item and a unit,
and she checks the draft before anything is saved. Anything it can't match, it asks about.

**Principle, copied from Ask: the model extracts, code decides.** The model reads the words and proposes. Code
checks every id, every unit and every number, writes every question the owner sees, and does the saving. The
model never invents an item id, a conversion, a price or a cost.

## What I read first

- `backend/app/models/costing_models.py`: `DishCosting` (a dish via `menu_item_id`, or a made item via
  `inventory_item_id`; exactly one) and `DishCostingIngredient(inventory_item_id, quantity, unit)`.
- `backend/app/api/v1/endpoints/costing.py`: `POST /costing/preview`, `POST /costing`, `PATCH /costing/{id}`.
  `_prepare` does the 404s, the 409 when a recipe already exists, the yield rule (`_batch_yield`) and the loop
  check (`costing_crud.find_cycle`). `create_costing` refuses menu dishes on Mary's Kitchen.
- `backend/app/utils/units.py`: knows **only** g, kg, ml, l, pcs (plus aliases like `gm`, `ltr`, `nos`).
  `to_item_unit` converts within a family, accepts the item's own unit even if unknown (`pkt`), and bridges
  through `pack_size`/`pack_unit` ("1 bottle = 700 ml"). It raises `IncompatibleUnitError` otherwise.
- `InventoryItem`: `unit`, `brand`, `count_mode` (`number` / `presence`), `pack_size`, `pack_unit`,
  `is_active`, `branch`, typed price. `POST /inventory/items/quick` adds a name+unit item flagged `needs_setup`
  and returns an existing active item on a case-insensitive name match.
- `frontend/src/ops/RecipePage.tsx` (707 lines): lines are `{key, itemId, quantity, unit}`. A presence item is
  saved as quantity 1 in its own unit (~line 185). `unitOptions(item)` decides which units a row offers.
  `NewMadeItemPage` creates a made item from name + unit + category, then opens its recipe.
- **Ask** (`backend/app/ask/`, `frontend/src/pages/analytics/AskView.tsx`): `llm.py` is the only place the model
  is called (OpenAI `chat.completions.parse` with a Pydantic schema, key `OPENAI_API_KEY`, model `ASK_MODEL`,
  default `gpt-5.6-luna`). `router.py` holds the schema and prompt; `service.py` validates and writes the
  clarifications; `entities.py` fuzzy-matches dish names with `difflib` and asks when the top two are close
  (`_CLEAR_MARGIN` 0.15, five candidates). The model sits behind a `Router` Protocol so tests use a fake.
  The previous decision is sent back with each turn, so "and last month?" works. No key set gives a 503.
  The UI is a thread plus a composer pinned above the admin bar.
- Project memory: one answer per row, show the maths behind a number, visible worded toggles instead of
  dropdowns, and presence items can't be costed.

## Decisions I'm proposing

1. **One strict structured-output call per chat turn**, through the same OpenAI client and key as Ask. Follow
   `router.py`'s strict-mode rules (no `oneOf`, every field present, `null` when unused). A separate
   `RECIPE_MODEL` env var that defaults to `ASK_MODEL` lets the model change without touching Ask.
2. **It is a text box, not a voice feature.** No microphone button, no audio, no speech-to-text call. If she
   wants to speak, she uses whatever dictation her phone or PC already has and the text lands in the box. The
   app only ever receives text, so cost is text tokens only.
3. **Saving uses the existing path only** (preview, then `POST /costing` or `PATCH /costing/{id}`). The cycle
   check, yield rule, price history and Mary's-branch refusal all stay in force. History note: "via recipe chat".
4. **Matching uses the active inventory catalogue inside the prompt**, not fuzzy code. `difflib` cannot bridge
   pyaaz → Onion or adrak → Ginger; the model can. Code then verifies what the model returned.
5. **The owner approves every non-obvious match** (see "Matching"). Save stays disabled while any question is open.

## Screens

Owner only, like the rest of costing. Route `/admin/ops/recipes/chat` (name open). Phone first.

**1. Recipe chat** (lifted from AskView: scrolling thread, composer pinned at `--admin-bar`).
- Differences from Ask: a `<textarea>` not an `<input>` (recipes run to a paragraph; Ask caps at 500
  chars, this allows about 2,000), and an explicit **Send**. Never auto-send: text pasted or dictated in
  from elsewhere arrives in bursts. Keep the textarea from being re-rendered while text is being inserted.
- Empty state: one line of examples ("Chicken bao, 4 pieces: 200 g maida, ek chammach sugar, Cajun masala 10 g…")
  and a hint that long, pasted or dictated text is fine.
- Her text stays editable until sent, so she can fix a mis-heard word before it costs a call.
- Top of the thread: "What is this recipe for?" as a visible worded toggle, **A dish we sell | Something we
  make for other recipes**. It is asked only if the first message doesn't say.

**2. The draft card** (pinned under the thread, collapsible; the main thing on screen).
- Header: the subject (dish matched to the menu, or the made item's name) and **Batch makes N** (portions for a
  dish; amount in the item's unit for a made item).
- One row per line: **what she said** (small, grey), **matched item**, **amount + unit**, **cost**. Showing the
  heard phrase beside the match is the safety net for misheard numbers ("dhai sau" read as 250).
- Row states: **Matched** (plain), **Check** (amber: the model picked this item and it isn't an exact name
  match; one tap confirms), **Question** (red: nothing saved until answered). Presence items read "not costed".
- Tap a row to change item, amount or unit. The item picker is the existing search.
- Footer: the maths, as on the recipe page: *raw material ₹X ÷ N portions = ₹Y per portion*, and the menu price
  and margin for a dish. Cost comes from `POST /costing/preview`; the chat never computes money itself.
- **Save recipe** (disabled while a Question is open) and **Open in recipe page** (hands the draft to the
  existing editor as unsaved lines, for price entry and fine edits; a small change to `RecipePage`, not a second
  editor).

**3. Questions** are chips in the thread, written by code from real names (the Ask rule). Examples:
"Which butter? [Amul butter] [Local butter] [Something else]", "How many grams is 1 chammach of haldi?",
"Cajun masala already has a recipe. [Just use it] [Replace its recipe]".

**Entry points:** a "Tell it" button beside "+ New recipe" on the Recipes list, and "Redo with chat" on an
existing recipe. On a PC the same page, same layout, wider draft card.

## The AI step (one call per turn)

**Input to the call** (the system prompt is the same until inventory changes, so keep its order stable and let
the provider's prompt cache serve it):
- Rules and examples (Hindi number words, spoon measures, "makes N", sub-recipe phrasing).
- The **catalogue**: every active item on the current branch as `id | name | brand | unit | pack | kind
  (number/presence/made)`, and the menu dishes as `id | name | has recipe`.
- User message: today's text, the previous turns' decisions (Ask's `previous`/`previous_question` pattern, so
  "Amul wala" answers an open question), and the current draft with each line's `locked` flag.

**Output** (a Pydantic schema, strict):
- `subject`: `{kind: dish|made|unknown, menu_item_id|null, name_as_said, new_made_item_name|null}`
- `yield`: `{amount|null, unit_as_said|null}`
- `lines[]`: `{heard, name_as_said, item_id|null, alternatives[] (ids), quantity|null, unit_as_said|null,
  group (which sub-recipe it belongs to, or null), note|null}`
- `sub_recipes[]`: `{name, item_id|null, yield}` for a sauce or masala she describes inline
- `questions[]`: only for things the model alone knows ("I couldn't tell if 'ek' was 1 or a brand")
- `ignored[]`: things she said that this feature doesn't set (labour %, menu price), echoed back so nothing
  vanishes silently

**What code does with it, in order** (no further model call):
1. Every `item_id` must exist, be active and belong to the current branch. Otherwise it becomes a Question.
2. Matching classification (below).
3. Units through `units.to_item_unit`. Failure becomes a unit Question.
4. Merge into the draft: **locked** lines (ones she confirmed or edited) can't be changed or dropped by the
   model. This stops turn 3 quietly undoing what she approved in turn 2.
5. Build a `DishCostingIn`, call the preview, attach `share_percent` and gaps to the rows.
6. Generate the questions from real names and candidates.

**Calls per recipe:** typically 1 to 3 turns (write it, answer questions, small fixes). There is no second model
call for "resolving"; answering a question is another turn of the same call. A cheaper alternative for pure
confirmations (tap a chip) is no call at all: the client sets the line and re-previews.

## Matching

- **Exact:** the spoken name equals the item's name, or name+brand, after the usual normalization
  (lowercase, punctuation stripped, as `entities._normalize`). Shown as Matched.
- **Model-picked:** the model chose an id that isn't an exact name match (pyaaz → Onion). Shown as **Check**; one
  tap to confirm. This is the rule that keeps a wrong match visible rather than silent.
- **Ambiguous:** two or more plausible items (butter vs Amul butter vs white butter). Reuse `match_dish`'s rule:
  if the best doesn't beat the runner-up by `_CLEAR_MARGIN`, show up to five candidates as chips. The model
  supplies `alternatives`; code supplies the rule and the labels (name + brand + unit).
- **Unknown:** no id. Offer: pick from search, **Add as new item** (the existing `/items/quick`: a `needs_setup`
  item with no price, so the line shows "no price yet" and the totals read "≥ ₹…"), or skip the line.
- Retired items (`is_active = false`) are not in the catalogue. If she names one, say so rather than reviving it.
- Same name on two units or brands: the catalogue shows both; the model must return one id or none.
- **Made items** are inventory items, so "Cajun masala" matches like any other; the row is tagged *made*.

## Units

Items are counted in one unit; the recipe line must convert to it through `to_item_unit`. Cases:

| She says | What happens |
| --- | --- |
| grams, kilo, ml, litre, pieces, "ek kilo", "paav" (250 g), "aadha" | Maps to g/kg/ml/L/pcs by code; unknown words never map by guess. |
| Item is in kg, she says g | Converts (`convert`), no question. |
| Item is `pcs`, she says grams | Needs `pack_size`; else Question: "How much does one X weigh?" |
| "2 onions" and onion is counted in kg | Not convertible. Question: "About how many grams is one onion?" |
| chammach, tsp, tbsp, cup, katori, chutki, mutthi, glass, "half packet" | `units.py` has none of these. Always a Question ("How many grams is 1 chammach of haldi?"). The answer is saved on the line as grams. |
| Item has its own odd unit (`pkt`) | Own unit always works (`to_item_unit` allows it); other units need a pack size. |
| Presence item (curry leaves, chilli oil) | Quantity 1 in the item's own unit, never asked, shown "not costed" (the RecipePage rule). |
| Hindi numbers: sawa (1¼), dedh (1½), dhai (2½), saadhe teen (3½) | Model returns a decimal; the heard phrase is shown beside it so a slip is visible. |
| Ranges ("2-3 mirchi"), "swaad anusaar", "thoda" | No quantity. Question; never pick the midpoint silently. |

What is saved is always a real unit `units.py` understands. The model may *suggest* a gram weight for a spoon
or a piece, but it is shown as an **estimate** the owner must tap to accept; it is never silently costed.
(Whether to remember accepted spoon/piece weights per item is an open question.)

## Sub-recipes

A made item is an inventory item with its own recipe, costed from it (decision 2026-11-02).
1. **She names a made item that exists:** it is a line like any other.
2. **She describes a sauce inline that doesn't exist** ("garlic mayo: 100 g mayo, 3 cloves garlic, makes 120 g"):
   the draft becomes a tree, a new made item plus its recipe plus the parent line. Its unit comes from its yield
   unit; its category is asked (as `NewMadeItemPage` does). The made item is created **before** the recipe that
   uses it, and everything commits in one server transaction (below) so a failure doesn't leave a half-made
   item.
3. **She describes one that exists with different amounts:** never overwritten silently. Question: use as is,
   or replace its recipe?
4. **Loops:** `find_cycle` refuses; the chat shows the chain it names ("Garlic mayo → Aioli → Garlic mayo").
5. **Yield:** a dish needs `yield_units`, so a missing "makes N" is a Question. A made item may leave it blank
   and use the auto yield (sum of its lines) when every line converts to its unit; otherwise it is asked.
6. Mary's Kitchen: menu dishes are refused there (`create_costing`). The chat offers made items only on that
   branch and says why.

## Saving

A new owner-only endpoint `POST /recipe-chat/commit` takes the approved draft and, in one database
transaction, creates any new made items, then their recipes, then the parent recipe, using the same CRUD and
validation as `/costing` (so 409, yield, cycle and branch rules apply unchanged). It takes a client-generated key
so a double-tap can't create two made items. Response: the saved recipe(s) and a link to the recipe page.
If the dish already has a recipe, the draft shows **added / changed / removed** against it and the commit is a
`PATCH`, only after she picks Replace; a plain create would return 409.

New code mirrors `app/ask/`:
`backend/app/recipe_chat/{schema,catalogue,llm,resolve,service}.py` plus
`api/v1/endpoints/recipe_chat.py` (`POST /turn`, `POST /commit`; 503 when `OPENAI_API_KEY` is empty, as Ask).
Frontend: one page, one draft-card component, the chip renderer, an API module and a small hook.

## Draft state

Held by the client (stateless server, like Ask): the draft JSON, her messages and the last decision, kept in
`localStorage` so a phone switching to another app and back doesn't lose it. Cleared on save or "Start
over". Nothing is stored server-side in v1 (open question below).

## Edge cases

- **Mis-hearing:** "chicken wings" → "chicken wins", 15 vs 50. Her text is editable before send; the heard
  phrase sits beside every match. A line that dominates cost (`share_percent` high, or cost above the menu
  price) is flagged "check this amount", which also catches 250 kg typed for 250 g.
- **Self-correction mid-sentence** ("200 nahi 250"): the model is told the last number wins; the heard phrase
  shows what it took.
- **Same ingredient named twice:** merge or keep two lines? Ask, since both are valid.
- **Per batch vs per portion:** "for one plate" vs "for 10 plates" is the commonest error. The card always
  shows *Batch makes N* and the per-portion maths, and the first message with an unclear basis gets a Question.
- **Dish not on the menu:** the chat can't create menu items. It says so and offers the made-item route or
  "add it on the Menu page first".
- **Recipe already exists:** diff and Replace/Cancel, never a silent overwrite.
- **Water, ice and "oil for frying":** water isn't inventory and is ignored (listed under *left out*); frying oil
  is only a line if it's an item and she gives an amount.
- **Devanagari vs Roman transcripts:** both go to the model as typed; item names stay as they are in inventory.
- **Presence items:** never given an amount, never costed.
- **Gaps:** an unpriced item adds "no price yet" and totals read "≥ ₹…", as today.
- **No key / model down / timeout:** 503 or a retry message; her text is kept in the box.
- **Branch:** the catalogue and the commit use the logged-in branch; ids from another branch are refused.
- **Access:** owner only (recipes are). The key never reaches the browser.
- **Privacy:** recipe text and item names go to the model provider, as Ask's questions do. No customer data.
- **Prompt injection:** input is the owner's own text; regardless, model output is only ever ids/numbers
  validated by code and never executed or put into SQL.

## Rough cost

I could not read production data, so this is a formula plus stated assumptions. **Look up the real
`gpt-5.6-luna` rates before trusting any rupee figure.**

```
tokens per turn = catalogue (N items × ~15) + rules/examples (~1,500) + draft and history (~600) + her text (~300)
                  + output (~500–900)
cost per recipe = turns (1–3) × (input tokens × input rate + output tokens × output rate)
```

Assumed **N ≈ 250** active items (about 3,750 catalogue tokens; to be checked against production). That is
about **6,000 input and 700 output tokens** a turn. Illustrative rates only (not Luna's): at a small-model rate of
$0.25 / $1.25 per million tokens, a turn is about $0.002 (₹0.2); at a mid-tier $3 / $15, about $0.03 (₹2.5).
Three turns a recipe is under ₹1 on the small rate and under ₹8 on the mid one; setting up 100 recipes is tens
to a few hundred rupees. Prompt caching on the stable catalogue prefix lowers the input side further. Either way
this is a rounding error next to the time saved; the real cost is the build and the checking.

## Testing

- A fake extractor behind a Protocol (as `Router` in Ask), so the whole service runs without a network.
- Unit tests (no model): id validation, ambiguity rule, unit conversion and the spoon/piece Questions, locked
  lines surviving a model turn, branch refusal, the cycle chain, double-commit idempotency.
- **One seeded end-to-end test:** a Hinglish masala made item ("do chammach haldi, ek chammach jeera, makes
  50 g") with a spoon-unit Question, then a dish using it ("masala 10 g"), saved, then the cost asserted.
  Same style as the existing WhatsApp-sample test in `test_costing.py`.
- **Real-model check (manual, not in CI):** 15–20 of Mary's actual recipes as recorded text. Pass bar: at least
  90% of lines correct without edits, and **zero silent wrong matches** (every wrong one was in a Check or
  Question state).

## Model choice (spike run 2026-12-16)

Ran 7 made-up Hinglish recipe snippets (30-item synthetic catalogue, answers known in advance) through six OpenAI
models with strict structured output. Script is throwaway, not in the repo. **Tiny sample; treat as a smoke test,
not a benchmark.** Gemini was not tested (no key in the session).

| Model | Score (of 58) | Silent picks of an ambiguous item | s/recipe |
| --- | --- | --- | --- |
| gpt-5.4-mini | 55 | 2 (picked Amul butter; picked red chilli powder) | 1.9 |
| gpt-5.6-luna (Ask's model) | 56 | 1 | 3.4 |
| gpt-5.6-sol | 56 | 1 | 2.5 |
| gpt-5.6-terra | 56 | 1 | 2.6 |
| gpt-6.2-sol | 53 | 1 | 3.8 |
| gpt-6.3-astra | 56 | 1 | 3.5 |

- Every model got items, Hindi number words (dedh, dhai, sawa, aadha), self-correction ("200 nahi 250"), ranges and
  "swaad anusaar" right. About 760 input and 140-230 output tokens per recipe on a 30-item catalogue.
- The one shared miss: "lal mirch" was matched straight to Red chilli powder when Kashmiri chilli powder also existed.
  Debatable, but it is exactly why a model-picked match shows **Check** and is never accepted silently.
- Only the cheapest model (mini) silently picked between two butters, which is the failure that matters.

**Pick: `gpt-5.6-sol` as the default `RECIPE_MODEL`** (ties on score, fastest of the top group); `gpt-5.6-luna` is a
fine fallback since Ask already uses it. Rerun this on 15-20 of Mary's real recipes before relying on it.
Prices were not checked.

## Order of work

0. **Spike (smoke test done above; real-recipe run still to do):** a script that runs 15–20 real Hinglish recipes through the real model against a copy
   of the real catalogue. Decides the model, the true catalogue size and the real cost before any UI.
1. **Single recipe:** dish or made item, matching, units and spoon questions, preview, commit, phone UI.
2. **Sub-recipes inline** and "redo with chat" with the diff.
3. **Aliases** (a confirmed pyaaz → Onion is remembered), remembered spoon and piece weights.

## Open questions for Mary and the developer

1. **Model/provider:** stay on OpenAI via the existing key (recommended, zero new infra), or add Anthropic as a
   new dependency and secret? Either sits behind the same Protocol.
2. **Catalogue size:** how many active items on each branch? It sets prompt size and cost.
3. **Spoon and piece weights:** accept the model's estimate once per recipe, or remember per item
   ("1 tsp haldi = 3 g") so it's asked once ever? Remembering needs a small table.
4. **Aliases:** save confirmed corrections (pyaaz → Onion)? Probably step 3, not v1.
5. **Is the chat kept?** Session-only (proposed) vs keeping her text on the recipe for audit and for
   building the test set. Keeping it is useful but is new stored data.
6. **Separate model env var** (`RECIPE_MODEL`) or share `ASK_MODEL`?
7. **Dishes not on the menu yet:** stop and send her to the Menu page, or let the chat create the menu item?
8. **Replacing a recipe:** always confirm with the diff (proposed), or allow "add these lines" as well?
9. **Language of the app's questions:** English (the app's language) or mirror her Hinglish?
10. **Where it lives:** under Recipes (proposed) or also reachable from Ask?
11. **Decisions log:** this reopens the 2026-11-02 "AI waits" decision; the log row needs the owners' agreement.
