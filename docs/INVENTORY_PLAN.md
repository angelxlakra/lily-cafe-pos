# Inventory, costing and purchases — where the plan lives

The design for the inventory rework, dish costing and the purchase sheet lives in three
living documents, not in this file. They are editable and commentable, and they are the
source of truth. This file exists so anyone in the codebase can find them.

| Document | What's in it |
| --- | --- |
| [The plan (spine)](https://claude.ai/code/artifact/30397532-3e3f-4f74-bb49-2ba053856314) | The ledger identity, shared vocabulary, order of work, decisions log |
| [Hybrid stock count](https://claude.ai/code/artifact/118e2484-b467-4ef8-b622-096b050098db) | Item kinds, the count screen, the setup grid, pack size, migration |
| [Purchases and reconciliation](https://claude.ai/code/artifact/fd94a0a3-5dde-43f6-b47c-865b73685002) | The daily purchase sheet, where price comes from, waste, variance |
| [Dish costing screen](https://claude.ai/artifact/13qxuj8UoDnqMRZcrNik19) | Step 5's spec: the recipe sheet, named gaps, the backend it needs |

Start at the spine. When a spec and the spine disagree, the spine is wrong — fix it there.

## Decisions so far

Kept here as well as in the spine, because decisions are worth having in git history.

| Date | Decision |
| --- | --- |
| 2026-09-23 | The ✓ / − / + count row is not coming back; one answer per row. It failed testing with staff. |
| 2026-09-23 | Roll forward on `main`; keep the review sheet and server-saved counts. |
| 2026-09-23 | Start fresh rather than migrate. 278 adjustments over 6 days is setup noise, not history. |
| 2026-09-23 | Items split two ways: counted with a number, or answered yes/no. |
| 2026-09-23 | Pack size (`1 bottle = 700 ml`) bridges the count unit to the recipe unit. |
| 2026-09-23 | Wings are counted in portions, not pieces. |
| 2026-09-23 | Low stock exists to drive ordering, not to inform. |
| 2026-09-23 | Price comes from the purchase log; the typed price is a fallback. |
| 2026-09-23 | Bulk editing is an in-app grid with paste, not a CSV round-trip. |
| 2026-09-24 | No credit purchases — buying and paying are the same event. |
| 2026-09-26 | One unit per item — the one on the bill. Count, price and alert in it; never price in g or ml. |
| 2026-09-26 | The purchase sheet is the owners' table: Item · Unit qty · Rate · Purchased · In · Used · Remaining · Day-end · Wastage. Staff type rate × count (the owners' call, overriding "total only"); In is computed. |
| 2026-09-26 | The sheet's rows are only what was bought that day. |
| 2026-09-26 | Day-end on the sheet *is* tonight's count for that item — one number, one source. |
| 2026-09-26 | Each day's sheet is kept; staff see today's, only the owner opens other days. The sheet's day is the count night (to 04:00). |
| 2026-10-15 | Dish costing lives on the Menu page, owner only: a Cost column and a recipe sheet per dish. |
| 2026-10-15 | Yes/no items on a recipe are covered by overheads — shown, never costed, never a gap. |
| 2026-10-15 | No sub-recipes yet: a batch-made sauce is an inventory item with a typed price. |
| 2026-10-15 | Overhead defaults confirmed: labour 15%, fixed 10%, wastage 5%, packaging ₹0, target margin 65%. |
| 2026-10-15 | A suggested price rounds up to the next ₹10, and is offered only when every line is costed. |
| 2026-10-16 | An order suggestion brings stock back to twice the alert level; there is no separate par level yet. |
| 2026-11-02 | Inventory gets a fresh set of operational pages (see "Ops redesign"), with their own plain spreadsheet look, separate from the POS theme. Old tabs stay until the owners switch. |
| 2026-11-02 | Dish costing moves to its own pages, one table per dish. Reverses 2026-10-15 "costing lives on the Menu page" (the Menu chip keeps working; it reads the same rows). |
| 2026-11-02 | Sub-recipes are in: a kitchen-made item (Cajun masala, sauces, bao) is an inventory item with its own recipe, costed from it. Reverses 2026-10-15 "no sub-recipes yet". |
| 2026-11-02 | A purchase becomes the price only once an owner approves it. Owners' own entries are approved as they're made. Amends 2026-09-23 "price comes from the purchase log". |
| 2026-11-02 | Brand is a plain field on the item. Two brands stocked at once are two items; nothing enforces either way. |
| 2026-11-02 | AI insights and alerts wait for a second pass, after a couple of weeks of real prices. |
| 2026-12-07 | Prices and MRP are stored as typed ("₹58 / 400 g") and shown with a normalized rate; costing never rounds per gram. |
| 2026-12-07 | MRP is a reference only, owner-editable; the recipe page shows the discount against it. |
| 2026-12-07 | The waste log is free text, record only, append-only; corrections are linked new rows. Staff meals go here. |
| 2026-12-07 | Mary's Kitchen is a second branch in the same app; the login decides the branch, the owner switches. All purchases happen at Lily; Mary's gets stock by transfer, confirmed on receipt. |
| 2026-12-13 | One admin menu, daily jobs first. The stock and staff pages keep their look but lose their own menu; reverses the "no POS sidebar" part of 2026-11-02. |
| 2026-12-13 | Mary's Kitchen does not show Vendor orders or Vendors, since it buys nothing itself. Amends 2026-12-07, which listed vendors for it. |
| 2026-12-15 | Vendor orders is owner-only. The admin's count still lists what's low but no longer leads to Vendor orders. |

## Ops redesign (2026-11-02)

Agreed with the owner's developer on 2026-11-02, from the owners' two paper sketches (the daily
"ingredient / inventory calculator" and the dish costing table) and their WhatsApp sample data.
Mockups: [docs/ops-redesign-mockups/](ops-redesign-mockups/). This section is authoritative for the
new pages. Where the spine artifact disagrees on costing, sub-recipes or price approval, this wins.

**Why.** The owners tried the recipe sheet on the Menu page and the inventory tabs and found them
too hard to onboard. They do this by hand today on paper and in WhatsApp, and they picture a
Google Sheet: a table where people type some columns and the rest is worked out.

**Who.**
- The **manager** (admin login) buys chicken, vegetables and masalas and logs them on the daily
  sheet, on a phone or laptop. Staff count stock nightly on a phone.
- The **owners** (owner login) want the overview. They check every price change and approve it,
  and they can log purchases too. Phone and laptop both.

**Goals.** Owners see what each dish costs per portion and its margin, what changed today and which
dishes it hit, and stock as plain numbers. The manager logs a day's buying fast on a phone.

**Non-goals for this pass.** AI insights and alerts. A "made a batch" action (see Known gaps).
Retiring the old Inventory tabs or the Menu recipe sheet.

**Anti-goals.** Anything that needs the owners to understand pack-size bridging or units to get a
cost. A count screen that asks more than one answer per row.

### Three kinds of thing

1. **Bought ingredients** (onion, Amul butter, Ganesh maida): an inventory item with a brand and a
   price per pack, counted in inventory.
2. **Kitchen-made items** (Cajun masala, house sauces, bao): an inventory item that is never bought.
   It has its own recipe, and its cost per unit is the recipe's batch cost ÷ the batch yield. It's
   counted in inventory, has no menu price, and gets no overheads.
3. **Dishes**: a menu item with a recipe of ingredients and/or kitchen-made items. It has a cost per
   portion, a menu price and a margin, with overheads (packaging, labour, fixed, wastage) as today.

### Pages

All under `/admin/ops/…`, in a standalone layout (no POS sidebar, like `/admin/tools`), with a small
top bar linking the four pages. Light and dark, phone and laptop. The admin sidebar gets one entry.

| Page | Route | Who |
| --- | --- | --- |
| Recipes list | `/admin/ops/recipes` | owner |
| Recipe page (a dish or a made item) | `/admin/ops/recipes/dish/:menuItemId`, `/admin/ops/recipes/made/:itemId` | owner |
| Daily sheet | `/admin/ops/sheet` (today) and `?date=` | admin: today only; owner: any day, plus approvals |
| Inventory | `/admin/ops/inventory` | admin and owner |

**Recipe page.** Sketch 2's columns plus brand: *Ingredient · Brand · Amount used · Price per pack ·
Cost in recipe · % of food cost*. Under the lines: raw material for the batch, per portion and as %
of menu price, then *Packaging · Labour · Fixed cost · Wastage* (each a % of raw material or a ₹
amount, defaulting to 0 / 15 / 10 / 5%), then cost per portion, menu price, margin against target.
Top of the page: *Batch makes* (e.g. 4 cookies; for a made item, e.g. 1,012 g), raw material per
batch, cost per portion, menu price, margin.
- Typed by a person: ingredient, amount used, batch size, menu price, overheads. Worked out: cost
  in recipe, %, totals, margin. Typed and worked-out cells look different.
- **Price per pack** shows the item's current price as "₹99 / 10 g" with its source. When the item
  has no approved purchase, the owner can type it right in the cell, in that form: one entry sets
  price and pack together. If the item's unit is kg/g/L/ml, the price converts to the item's unit.
  Otherwise the pack size and pack unit are set from it (so "₹99 / 10 g" on a pkt item means
  1 pkt = 10 g at ₹99). The cell then reads "typed" until a purchase replaces it.
- A made item is a line like any other: *Cajun masala · 10 g · ₹1,541 / kg · ₹15.41*.
- A line with no price reads "no price yet", and totals show as "≥ ₹…".
- Overheads and menu price appear only on dishes. A made item's page shows batch cost, yield
  and cost per unit, plus a list of the dishes that use it.
- Brand is shown from the item and editable from this page.

**Recipes list.** One table of every dish and made item: *Name · Type · Cost / portion (made: per kg
or pc) · Menu price · Margin · vs last week · Status*. Status is below target / N prices missing /
no recipe / on target / costed. Totals at the top: below target, missing a price, no recipe yet,
average margin. Filters: All, Needs attention (worst first), Made here, No recipe. "+ New recipe"
creates a dish recipe for a menu item, or a new made item with its recipe. "vs last week" is the
change in cost per portion priced as of 7 days ago.

**Daily sheet.** Sketch 1's columns plus brand: *Item · Brand · Unit qty · Rate · Purchased · In (₹) ·
Out (used) · Remaining · Day-end · Wastage*, with "Spent today" at the bottom. The manager types item,
unit qty, rate, purchased and day-end. In, Out, Remaining and Wastage are worked out, exactly as on
today's Purchases tab (same endpoints, same rules). The new part, owner only: **price changes to
approve**. Each pending purchase whose price differs from the current one, or which is a new item,
shows: old → new per unit, % change, who bought it and how much, and its ripple. The ripple lists how
many dishes cost more, the range per portion, which drop below target, and which made items it
passes through ("Bao buns +₹0.40 → 3 dishes"). Buttons: Approve, Not this time, Approve all. A
purchase at the same price as the current one is approved without asking.

**Inventory.** Laptop: a table of plain numbers, *Item · Brand · In stock · Alert below · Price ·
Value · Counted*, grouped by category, with made items in their own group tagged "made". Filters:
All, Low, Made here, plus search. A side box has "Start tonight's count" and the last 7 nights (who,
and how many of all items were counted; tap for that night's changes). Phone: the count box on top,
then one row per item (name, brand · price; stock and alert on the right), touch-sized. "Start
tonight's count" opens the existing count screen (`/admin/ops/count`): number boxes, one
answer per row, Out / Have it for yes/no items. Staff accepted it, so it stays. "Edit all" opens the
existing setup grid (`InventorySetupGrid`) with a Brand column added.

### Backend

- `inventory_items.brand` (VARCHAR, nullable), via `_INVENTORY_ADDED_COLUMNS`. Returned on items,
  editable in the grid, the item form and the recipe page.
- **Price approval.** `inventory_transactions.price_status` (`pending` / `approved` / `rejected`;
  NULL means approved: rows from before the gate) and `price_reviewed_at`.
  - A purchase is saved `pending` when logged by admin, and `approved` when logged by an owner or
    when its unit price equals the current price.
  - `latest_priced_purchases` and the >30% jump check read approved rows only.
  - "Not this time" sets `rejected`: stock and the day's spend still count, it just never becomes
    the price.
  - Approving does **not** go through `/costing/reprice`, which writes `cost_per_unit` and would turn
    a purchase price into a typed one.
  - Endpoints: `GET /purchases/pending-prices` (with ripple), `POST /purchases/{id}/price-review`
    (`approve` / `reject`), and an approve-all.
  - Production has no purchases, so nothing to backfill.
- **Made-item recipes.** `dish_costings` gets a nullable `inventory_item_id` (unique), and
  `menu_item_id` becomes nullable. Exactly one of the two is set, checked in the API. SQLite can't
  drop NOT NULL in place, so the startup migration rebuilds the table once (copy rows, swap) when
  `menu_item_id` is still NOT NULL. Production has 0 rows. A made item's yield is stored as
  `yield_units` in the made item's own unit. It defaults to the summed line quantities when every
  line converts to that unit, and is typed otherwise (bao, a reduced sauce). Everything that walks
  `dish_costings` assuming a menu item (the Menu chip list, `usage.py`, reprice) must skip
  made-item recipes, or use them only through recursion.
- **Costing recurses.** When an ingredient has its own recipe, its unit price is that recipe's raw
  batch cost ÷ yield (no overheads), memoized per request. Saving a recipe that would use itself,
  directly or through another made item, is refused with the chain named. A made item's missing
  prices propagate as gaps.
- **Ripple is transitive.** `_get_reprice_impacts` counts a dish as affected when any line uses the
  changed item directly or through a made item, and reports the made items it passed through.
- **As-of pricing** for "vs last week": the latest approved purchase reviewed before the date (typed
  prices have no history, so they read as unchanged).
- **Check left behind:** one test seeds the WhatsApp sample. It asserts cookie (makes 4, ₹130):
  raw ₹150.21 a batch, ₹37.55 a cookie, ₹48.82 with default overheads, 62% margin. It asserts Cajun
  masala's priced lines total ₹1,559.11, with salt as a gap. It also asserts that a dish using
  10 g of masala picks up its cost, and that a self-referencing recipe is refused.

### Calls made by the developer, not the owners

Check these when reading. All are cheap to change.
- Brand lives on the item, not on each purchase line. A one-off purchase of another brand shows
  in the approval list (the price will differ) but doesn't change the item's brand.
- An owner's own purchases skip approval. A purchase at an unchanged price skips it too.
- Price and Value on the inventory page are visible to admin as well as owner. The manager types
  rates anyway. The recipe pages stay owner-only, as costing is today.
- The count screen and the setup grid are reused as they are (plus Brand), not redesigned this pass.
- The daily sheet is rebuilt in the new look on the existing purchase endpoints, rather than
  restyling `PurchaseSheetTab`.
- One PR to `pre-release`, built in this order: backend → recipe page → recipes list → daily sheet
  with approvals → inventory page.

### Known gaps after this pass

- **Nothing records "made a batch".** Sales × recipes take Cajun masala out of stock, but nothing
  takes the spices out when a batch is made. Until a "Made 1 batch" button exists on the made item's
  page (spices out, masala in), the daily sheet's Out and Wastage for spices used only inside made
  items read low or empty.
- **Typed prices have no history of their own.** A dish's history shows their effect, but an
  item's own price over time is not kept; "vs last week" sees only purchase-driven changes.
- AI insights and alerts (second pass).

## Next up

**New (2026-12-23): one name rule, and Save no longer locks.** Status: built, for `pre-release`.

- An active item's name can't be used twice, in any capitals or category. Two brands stocked at once
  are still two items (2026-11-02): a repeat is fine when both have a brand and they differ. Add item
  has a Brand box for this.
- The rule covers Add item, the checklist import, renaming and Restore (`_same_name` in
  `endpoints/inventory.py`). Adding a retired item's name says to restore it instead.
  The purchase sheet's quick add is the exception: staff can't restore, so it adds a new item, and
  that one then stops the retired one's Restore.
- Only new names are checked. Repeats already in the list can still be edited, and still need the owner pass below.
- Stock below zero (batches and the morning run can cause it) used to lock Save for the whole setup
  grid. Now only what was typed in the grid can stop a Save.

**New (2026-12-20): recipe chat.** Status: built, not released. Design and open questions are in
`docs/RECIPE_CHAT_PLAN.md`. The owner types a recipe in Hindi, English or Hinglish
(`/admin/ops/recipes/chat`); the model drafts one card per dish, and nothing is saved until every
line is settled.

- An item the AI picked stays "check" until the owner confirms it, and isn't carried to the recipe page before then.
- Adding an inventory item from the chat shows an editable name first and can be undone.
- A chat recipe opened on a dish that already has one lists what saving would change and take out.
- Still to do: run 15–20 of Mary's real recipes through it, the smaller design-audit findings, and
  the owners' agreement to reopen "AI waits" (2026-11-02).

**New (2026-12-16): Vendor orders folds.** Status: PR to `pre-release`.
Every vendor's order used to be open at once. Now each vendor is a card that opens on a tap.
Vendors set to "Morning run" (`vendors.on_morning_run`) sit together on top, open while there's
something to order. Once a vendor's order is on tomorrow's run and nothing on the card differs from
it, the card folds to "On the run for {day} · N items" with Preview. Other vendors and Unassigned
sit below, folded, each showing "N low · M to order". Open and closed cards are kept on the phone
for the day, like the ticks. Folding hides a card rather than removing it, so a half-typed order
or the everyday editor stays as it was.

**New (2026-12-13): one flow from count to order to morning run.** Status: built on `pre-release`.
The owners used to check stock in the app, copy an old WhatsApp message, trim it and type amounts,
then build the morning run separately. Now Vendor orders is the one place tomorrow is prepared.

- **Count.** A row says "Low" as soon as the number typed is under the alert level. The saved screen
  lists what's low by vendor and, for the owner, leads to Vendor orders.
- **Vendor orders.** Per vendor: everyday items and low items, ticked, then the rest of what they
  sell behind "Show all". Ticks and amounts write the message. Edits are kept on the phone for that
  day, so a trip to WhatsApp doesn't lose them.
- **Everyday items** (`inventory_items.daily_qty`, `daily_marys_qty`): "garlic, 250 g", ordered low
  or not. Set and removed under "Change everyday items" on the vendor's card, owner only. An
  everyday item that is also low starts at whichever amount is more.
- **Vendor type** (`vendors.on_morning_run`): "Delivers to us" (message only) or "Morning run"
  (message, a Lily / Mary's split, and "Add to run"). Existing vendors start as "Delivers to us".
- **`PATCH /market-runs/{date}`** changes only the items sent; 0 takes one off. Other vendors' items,
  notes and anything already bought are left alone. The Morning run page keeps its own full editor
  (`PUT`), which replaces every line not yet bought.
- Once a vendor is on tomorrow's run, the card shows the run rather than fresh suggestions. Something
  everyday or low that isn't on it reads "not on the run".
- Left out: filling today's run from Vendor orders (use the Morning run page), and a Mary's amount
  for yes/no items.

**New (2026-12-16): retired items can come back.** Status: PR to `pre-release`.
Retiring was already a soft delete (`is_active = false`): nothing was lost, but nothing showed it.
Items and categories now has a "Retired items" list with Restore, owner only. Restore is
`PATCH /items/{id}` with `is_active: true`; it brings back the item with its stock log, price
history, counts and recipe lines as they were. It's refused (409) while an active item has the
same name. Stock comes back at its last number, so count it before relying on it.

**New (2026-12-07): the December batch.** Agreed with the owners on 2026-12-06/07. Seven pieces:
six for Lily Cafe built in parallel (one PR each to `pre-release`), then Mary's Kitchen on top.
Each session updates only its own bullet's **Status:** line below.

**Branch convention (all pieces).** Every new table gets `branch String(20) NOT NULL default 'lily'`.
The Lily pieces don't filter or switch on it; Mary's Kitchen adds the token claim, a
`current_branch` dependency and the filters, and adds `branch` to existing tables.

1. **MRP and prices as typed.** Status: built, PR #84 to `pre-release` (https://github.com/angelxlakra/lily-cafe-pos/pull/84).
   - Typed prices and MRP are stored as the owner types them ("₹58 / 400 g": amount, pack qty,
     pack unit). Costing works from that at full precision; nothing rounds per gram. The 2-decimal
     per-g warning (orange outline in `InventorySetupGrid`) goes away and no item changes unit.
   - Everywhere a price shows (setup grid, Inventory page, recipe page): the typed form, with a
     normalized rate beside it (₹145 / kg, ₹60 / L, ₹12 / pc).
   - MRP is a permanent reference field on the item, owner-only, editable from the Inventory page
     and the recipe page; one value, so an edit anywhere shows everywhere. It never feeds costing.
   - Recipe page: cost at MRP, actual cost and the discount between them (₹ and %), per line and
     per portion. Lines with no MRP are left out of the discount and read "no MRP".
   - A recipe line in g/ml on a pcs/pkt item with no pack size is flagged "set pack size", never
     costed wrongly.
2. **Waste log.** Status: built, PR to `pre-release` (see "What shipped").
   - Free-text fields: date, item, quantity, consumed by, made by; plus recorded by (from login).
     Record only, stock untouched.
   - Admin and owner can add. Append-only, enforced in the database with triggers (as
     `dish_price_history`). A correction is a new row with `corrects_id` pointing at the old one,
     which shows "corrected by #n".
   - Replaces the old `WASTE` transaction-type idea and answers "staff meals: track them?" (yes, here).
3. **Daily sheet edit history.** Status: built (2026-12-07), PR to `pre-release`; see "What shipped".
   - Who can edit stays as is (admin today, owner any day). Every edit or delete of a purchase line
     needs a typed reason, from everyone.
   - Append-only table: old → new values, who, when, reason. Shown under that day's sheet.
4. **Vendor management.** Status: built (2026-12-07), PR to `pre-release`; see "What shipped".
   - Owner-only page: add, edit, delete. Delete archives (purchases keep the name).
   - Each vendor has its own order message template with placeholders (`{vendor}`, `{date}`,
     `{items}`); `{items}` is one line per item in one shared format ("Onion – 5 kg"). Copied to
     the clipboard as today.
5. **Attendance and salary.** Status: built, PR to `pre-release` (see "What shipped").
   - Staff (people, not logins): name, phone, monthly salary, overtime ₹/hour, joining date, branch.
   - Settings per branch: weekly off days, whether weekly offs are paid, paid leaves per month,
     carry-over.
   - Admin marks each day: present, half day, absent, leave, off, plus overtime hours.
   - Pay: salary ÷ days in month = day rate; half day = ½; absent and over-allowance leave unpaid;
     overtime = hours × rate. Advances logged when given; repayment typed on each month's payslip;
     running balance shown. Month payslip with a "paid" mark.
   - Mary's Kitchen has its own staff. The owners may name an attendance app to match later.
6. **Batch making.** Status: built (PR to `pre-release`); see "What shipped".
   - "Made a batch" on a made item's page: number of batches and actual yield (defaults to the
     recipe yield). Ingredients out per the recipe, actual yield in. Admin and owner.
   - Shows on the day's sheet; a yield under the recipe's reads as a yield loss. Closes the
     "nothing records made a batch" known gap.
7. **Mary's Kitchen (second branch).** Status: built (2026-12-07), PR to `pre-release`. Every
   branched table carries `branch` (existing rows are Lily's); one session listener filters every
   query by the request's branch, so new screens get isolation for free. Mary's cash counter takes
   its cash from the day's sales record. Purchases and menu-dish costings are refused at Mary's.
   Open: Mary's own dishes and their costing (the costing overview at Mary's still lists Lily's
   menu); a Mary's item whose unit is changed isn't converted on the next transfer.
   - Login decides branch: `lily_admin` → Lily, `mk_admin` → Mary's. One owner login sees both,
     with a Lily / Mary's switch.
   - Mary's: inventory and count, recipes and costing, waste log, staff and attendance,
     cash counter. No tables or orders. Item list seeded on production 2026-12-21 from Mary's own
     stock list (`scripts/seed_marys_inventory.py`): 76 items, 60 linked to Lily's so transfers add to them.
   - Daily sales entry: number of orders, cash, UPI, card; total and average per order worked out;
     total feeds Mary's cash counter.
   - Transfers Lily → Mary's: Lily logs what it sent (stock out); Mary's sees "on its way" and
     mk_admin taps Received, may change the quantity (short delivery noted). First transfer of an
     item creates the matching Mary's item. A transferred item takes Lily's price at send time (a
     made item its batch cost), which is where Mary's costing gets prices. All purchases happen at
     Lily.

**New (2026-11-03): dish price history (built; PR stacked on #77).** The owners want to see how each
dish's numbers moved over time, and why. Today the menu price, typed prices, recipes and the
café-wide charges are all overwritten in place.

- **One table, `dish_price_history`, only ever added to.** Each row is keyed by `menu_item_id` or
  `inventory_item_id`, a made item's id. The keys have no foreign keys, so deleting a recipe or a
  dish keeps its history. SQLite triggers refuse any UPDATE or DELETE.
- **Each row holds:**
  - when the change happened, who made it, the cause and an optional note;
  - the menu price, cost per portion, raw material cost, margin, target margin, suggested price
    and batch size;
  - a JSON copy of each charge (mode, value, amount);
  - a JSON copy of the recipe, with each ingredient's amount, unit and unit price at that moment.
- **Rows are written only when something changed.** One helper, `price_history.record(db, cause,
  actor, note)`, re-costs every recipe and compares each one to its latest row. It adds a row only
  where the numbers differ, or where a note was typed.
  - A made item's change (Cajun masala) reaches every dish that uses it, with no extra code.
  - The before and after ("Butter ₹0.58 → ₹0.62/g: cost per portion ₹48.82 → ₹49.30") come from
    comparing two rows when the history is read.
- **Hooks.** Each hook is a single call after the change is saved. If recording fails, the
  owner's change still goes through. These are the causes:
  - recipe saved
  - menu price changed: Menu page edit or "apply suggested price"
  - typed price changed: reprice, item edit, setup grid, pack price, item removed
  - purchase price approved: one at a time, approve-all, or an owner's own purchase
  - purchase edited or deleted
  - café-wide charges or target margin changed

  A path left unhooked would have its change blamed on the next hooked action, so all of them
  are hooked.
- **Baseline.** On first start, every existing recipe gets one "history starts here" row.
- **Owner-only reads:** `GET /costing/menu/{id}/history` and `/costing/item/{id}/history`.
- **Screen.** The recipe page (dishes and made items) gets a "Price history" section:
  - a small line of cost per portion against menu price, over time;
  - below it, the rows newest first. Each row has what moved, why, who and when, plus the note.
- The note is typed next to Save on the recipe page and next to "Apply suggested price".
- This closes the "typed prices have no history" gap at the level of the dish. Item-level
  history of typed prices is still a gap.
- Built as `backend/app/utils/price_history.py` (`record()` and `moves()`), the
  `DishPriceHistory` model, `ensure_price_history_guard` in `session.py`, and
  `frontend/src/ops/PriceHistory.tsx`. Tests: `backend/tests/test_price_history.py`.

**New (2026-11-03):** inventory is one place now, under `/admin/ops`; the old page redirects.

**New (2026-11-02):** the ops redesign above is built (see "What shipped"), with its PR to
`pre-release`. Next for it: the owners enter real recipes on `/admin/ops/recipes`. Then come the
known gaps: a "Made a batch" action and a history for typed prices.

Read this first in a new session. Last checked 2026-10-18 against `origin/pre-release`
(`767cff3`) and `origin/main` (`6c75aa4`).

**Where things stand.** Steps 1–5 and 7 are built. The first batch (setup grid, hybrid
count) reached `main` in #59 and is live. Production's backend reports commit `c99044b`,
which is that merge. The second batch is 26 commits on `pre-release` that have never been
deployed: the purchase sheet, pack size in costing, the dish costing screen, vendors and order
messages, and the unit fix. `main` has 4 commits `pre-release` lacks (the waiter order review
and chit centring). A trial merge is clean.

**The bottleneck is owner data entry, not code.** Reconciliation is the payoff, and it can't
read true until purchases have been logged, recipes entered, and a clean week of counts and
purchases has run on top of them. Code for step 6 can be written in parallel, but nobody
should read its numbers before then.

**Production data, from a read-only snapshot on 2026-10-18:**

| What | Count | So |
| --- | --- | --- |
| Active inventory items | 173 (21 yes/no) | — |
| Items with a price above ₹0 | **0** | Every dish cost reads as gaps until purchases are logged or prices typed |
| Purchases ever logged | **0** | No price history exists. Nothing can misprice from the old g → kg unit changes, so that re-pricing step is dropped |
| Recipes (`dish_costings`) | **0** of 112 menu items | Used / Remaining / Wastage on the sheet and all of reconciliation are empty until recipes exist |
| Nightly counts | 5 of the last 7 days, last on 2026-10-16 | The count habit is in place |
| `digest.enabled` / `smtp.enabled` | `false` / `false` | The digest is already off in production; no action needed before deploying |

Starting `pre-release` against the snapshot applied its migrations cleanly: the four new
transaction columns and the `vendors` table. That's a dry run of the production deploy.

### Critical path

1. **Land `pre-release` on `main` and deploy** (dev, then owner). See "Landing
   `pre-release`" below.
2. **Start logging purchases on the Purchases tab** (staff, daily from the deploy). That's
   where prices come from, and production has none. Two weeks of logging prices the items
   bought often. Type prices in the setup grid only for things bought rarely.
3. **Enter real recipes on the Menu page** (owner). Start with the dishes that sell most and
   the expensive middle of the list: chicken, cheese, bulk sauces. Reconciliation only covers
   items that appear in a recipe.
4. **Name the opening count** (owner). The first full count after recipes exist is the opening
   balance. Reconciliation starts the week after it. Until then, every week's variance is
   setup noise.
5. **Build the waste log, then step 6, reconciliation** (dev). They can be built during 2–4, against a local copy of production (see "Testing locally on a
   copy of production").
   Prompts are under "Session prompts".
6. **First week of variance = a recipe-accuracy test** (owner). Fix recipes where the gap is
   a portioning difference, not a loss.

### Pending work, not on the critical path

| Work | Size | Blocked by | Notes |
| --- | --- | --- | --- |
| Waste log: `WASTE` type + `reason`, one button on the Purchases tab | ~½ day | — | Not built; `TransactionType` has only PURCHASE / USAGE / ADJUSTMENT. Reasons: spoiled, spilled, burnt / remade, staff meal, returned. Without it every variance is anonymous. |
| Reconciliation (step 6) | ~1½ days | waste log; recipes for real numbers | Weekly, worst-first, in rupees. |
| Cash link: day's purchase total as a named deduction on the cash counter | ~½ day | owner answer: paid from the till or separate cash? | Unbuilt. `expected_closing` deducts nothing for cash purchases today. |
| Settings toggle for the morning digest | ~½ day | — | Low priority: production already has `digest.enabled = false`. The code default is still `true` and there's no UI, so turning it on is a DB edit plus a restart. |
| Per-item stock target in order suggestions | small | — | Optional. Replaces "twice the alert level" (2026-10-16). |
| Test isolation from the local `.env` | small | — | `load_dotenv()` lets `backend/.env` usernames and passwords leak into tests: 14 failures locally, 3 with `ADMIN_USERNAME=admin OWNER_USERNAME=owner` set. The code is fine; `main` fails the same way. Pin test credentials in `conftest.py`. |

### Open questions for the owner

From the Purchases doc. Each one changes what gets built.

- **Where does purchase money come from: the till or separate cash?** This decides the cash
  link. It also matters because across 194 closed days the drawer read about ₹3,000 *over*
  expected. That deserves its own investigation.
- **Staff meals: track them or ignore them?** If the kitchen feeds staff daily, that shows up
  as unexplained variance every week unless it's logged under its own reason.
- **Photograph bills?** Useful in disputes, but it costs storage and adds a step at entry.
  Nothing is built for it.
- **Who logged a purchase.** Every row already stores `recorded_by`. Check whether the sheet
  should show it before calling this settled.

### Walkthrough of the owner screens (2026-10-18)

13 recipes and 22 item fixes were entered through the UI, on a local copy of production, to see where
it fights a real kitchen. Everything found, plus the recipes and estimated prices used, is in
[UI_WALKTHROUGH_NOTES.md](UI_WALKTHROUGH_NOTES.md). The ones that matter most:

- **Recipe lines defaulted to the count unit**, so "200" of soda meant 200 bottles and a ₹100 cooler read
  ₹16,909 a portion. Fixed in #73, along with offering g/ml for piece-counted items and pack size on the
  item form.
- **Nothing sanity-checks a number.** Not a ₹22,220 noodle packet in the grid, and not a line costing 40×
  the dish's menu price.
- **A unit change across families (pcs → kg) leaves stock untouched**, so 1202 g read as 1202 kg. Same-family
  changes are converted correctly.
- **Yes/no items on a recipe still ask for a quantity**, and every next ingredient needs the mouse.
- **The data needs an owner pass before reconciliation:** duplicate items (COCOA POWDER, CARAMEL/CAREMAL,
  KIT KAT, RAMEN/JAPANESE NOODLE, FRIES/FRENCH FRIES), CHEST BONELESS holding grams in `pcs`, and nightly
  counts that cover about a third of the list.

### Testing locally on a copy of production

Enter test data here, never in production. Snapshot production read-only with SQLite's
backup API into `backend/prodcopy.db` (gitignored, like every `*.db`). Use the same method as
`scripts/refresh-dev-db-from-prod.sh`, but download the file instead of installing it on
staging. Then start the `backend-prodcopy` and `frontend-local` configurations in
`.claude/launch.json`. The backend serves the copy on :8000 with MCP off. The frontend pins
`VITE_API_BASE_URL=http://localhost:8000`, so it can't reach production by accident. The copy
holds customer data: delete it when you're done.

## What shipped

Shipped already: the typed-input count row (`6b8cbf6`), the setup grid (1), yes/no items in
the nightly count (2): the Out / Have it row, the model-level clamp, review sheet and stock log;
the purchase sheet (3), pack size in costing (4), the dish costing screen (5), and vendors with
the order messages (7).

**Attendance and salary (2026-12-07)**, December batch item 5, on `claude/attendance-salary-4f2fbe`.
- **Pages:** Attendance (`/admin/ops/attendance`, any login): one row per staff for a day, one
  worded status toggle (Present / Half day / Absent / Leave / Off) plus overtime hours, saved with
  one Save. Staff and Pay (`/admin/ops/staff`, `/admin/ops/pay`, owner only): staff with salary,
  ₹/hour overtime, joining date and last working day (paid up to and including it); the branch's rules (weekly off days, paid or not, paid
  leaves a month, carry-over); each month's payslips with the maths written out, advances and
  the paid mark. The API enforces it: admin can mark days but never sees pay.
- **Tables:** `staff`, `attendance_settings` (one row per branch), `attendance` (unique per staff
  and day), `staff_advances`, `payslips`. Each has `branch`.
- **Pay:** worked out by `app/utils/payroll.py`. Day rate = salary ÷ days in the month, never
  rounded; only the net is rounded, to the rupee. Days before joining don't count.
  - **Unmarked days:** an unmarked weekly-off weekday counts as Off. Any other unmarked day pays
    nothing and shows as "not marked" (no default-present).
  - **Leave:** paid while the allowance lasts, in date order. Carry-over starts from the first
    month with any mark, so time from before the app tracked attendance earns no banked leave.
  - **Advances:** balance = advances − repayments typed on payslips. A repayment can't exceed it.
  - **Marked paid:** the month's figures are stored on the payslip and frozen. That month's days
    and repayment can't change until the owner unmarks it.
- **Check:** `tests/test_attendance_pay.py` holds a hand-worked October with half days, unpaid
  leave, overtime and a repayment (net ₹12,868), and the same month through the API.

**One admin menu (2026-12-13).** Design: `docs/superpowers/specs/2026-12-13-one-admin-menu-design.md`.
- One sidebar on every admin page, daily jobs on top and the rest in folded groups; phones and
  tablets get a bottom bar (Orders or Sales, Cash, Attendance, Count, More). "Back to admin" is gone.
- A group with one page shows as that page. On phones the owner's More button names the branch.
- Unsaved attendance marks are kept in the browser tab until saved or discarded.
- The menu is one list, `frontend/src/utils/adminNav.ts`: add a page there. Test:
  `frontend/tests/adminNav.test.ts`.
- Renamed: Order → Vendor orders, Setup → Items and categories, Staff → Staff list,
  Settings → Cafe settings, Menu Management → Menu. Addresses are unchanged.
- The menu and page guards follow the branch the owner picked, so Lily-only pages close at Mary's.
- `/` opens the login (or the admin when signed in). Waiters use `/tables`.

**Waste log (2026-12-07).** `/admin/ops/waste`, admin and owner, in the nav for both.
- Table `waste_log`: day (defaults to the business day), item, quantity, consumed by, made by, all
  free text; recorded_by from the login, created_at, `corrects_id`, `branch`. Stock is not touched.
- Append-only: no edit or delete endpoint, and SQLite triggers (created with the table, via an
  `after_create` hook on the model) refuse UPDATE and DELETE.
- "Correct this" prefills a new entry with `corrects_id`; the old row reads "corrected by #n", the
  new one "corrects #m". `corrects_id` is unique, so a row is corrected once; to fix a correction,
  correct the correction.
- The log is newest first, From/To filter (last 30 days by default). Tests: `tests/test_waste_log.py`.

**Daily sheet edit history (2026-12-07).** Every edit or delete of a purchase line needs a reason,
from everyone; the API refuses a missing or blank one (422) before touching stock.
- **Table `purchase_edits`**, append-only (SQLite triggers, `ensure_purchase_edit_guard`), no
  foreign keys so a deleted line keeps its history: purchase id, item, the sheet's business date,
  edit/delete, the unit, `changes` JSON (`{field: [old, new]}`, only fields that changed; a delete
  has new = null), reason, who, when, `branch`.
- **Who can edit is unchanged:** today's sheet only, until tonight's count takes the line in, for
  admin and owner alike (`_editable_purchase`). The owner reads any day's history with that sheet.
- **Sheet:** a changed cell is held until a reason is typed in a line under the row (several cells
  under one reason; Save/Cancel, Enter/Escape); Remove asks the same way. "Edit history" lists the
  day's changes under the sheet: old → new, who, when, why. Day-end count cells need no reason.

**Vendor management (December batch, 4).** An owner-only **Vendors** page (`/admin/ops/vendors`):
list, add, edit (name, phone, notes, order message) and delete. Delete archives (`archived_at`):
past purchases keep the name, `GET /vendors` and so every picker leaves the vendor out, and items
that had them as usual vendor go back to Unassigned. Typing an archived vendor's name again (daily
sheet or Add) brings the same vendor back, history joined. `PATCH`/`DELETE /vendors` are owner-only;
`POST` stays open to admin for the daily sheet but keeps only the name unless the owner sends it.
Each vendor's `message_template` takes `{vendor}`, `{date}` (today, "7 Dec 2026"), `{items}` and
`{greeting}`; blank means the default, which is exactly today's message
("{greeting}. Please send tomorrow:" then the items). `{items}` is one line per item in today's
format ("• Onion — 5 kg", the name alone for yes/no items), kept so the default didn't change. The
API refuses a template without `{items}`. The editor shows a live preview with sample items and
buttons to insert each placeholder; the Order page's Copy uses the vendor's template.

**Batch making (2026-12-07).** Closes "nothing records made a batch".
- `POST /batches` (admin and owner): ingredients × batches out, actual yield (default batches ×
  recipe yield) into the made item, in one commit. Units convert with `to_item_unit`, the same
  bridge (pack size) as sales usage. Yes/no lines aren't deducted. A line that can't convert
  refuses the whole batch with "Set a pack size first: …"; nothing moves.
- Recorded as a `batches` row (batches, expected and actual yield, unit, who, `branch`) plus
  `BATCH` stock transactions carrying `batch_id`. Expected yield is stored, so a later recipe
  edit can't change a past batch's yield loss.
- Daily sheet: "Batches made" lists the day's batches (expected, actual, yield loss, ingredients
  out, who). An ingredient's Out adds what batches took. Opening now falls back to the night's
  first move of any kind, not the first purchase line (a batch before the purchase broke it).
- Admins log a batch from the daily sheet ("Made a batch of …" chips, from
  `GET /batches/made-items`, no costs). Owners also get "Made a batch" on the made item's recipe page.
- Known limits: stock columns are 2-decimal, so 15 g out of a kg item reads 0.01 kg; stock may
  go below 0 if a batch uses more than the system thinks is there; a made item bought the same
  day doesn't add its batch yield to that row's Remaining. No undo: a wrong batch is fixed with a
  correction on the Stock log.
- Built as `app/models/batch_models.py`, `app/api/v1/endpoints/batches.py`,
  `frontend/src/ops/Batches.tsx`. Tests: `backend/tests/test_batches.py`.

**Inventory in one place (2026-11-03).** The old Inventory page is gone; everything it did now
lives under `/admin/ops`.
- **Moved:** the daily count tab became the Inventory page's count box (with "Continue" when a
  draft exists), the count itself is `/admin/ops/count`, the purchase tab is the Daily sheet, and
  Order and Stock log moved as they were. Items and categories (with count order) are sections
  of Setup, owner only.
- **Four calls:** no separate count landing page; no single-item edit form (the Setup grid edits
  everything, a small Add item form stays); categories and count order sit on Setup; the Stock
  log keeps usage and correction but drops "record a delivery", since the Daily sheet does that.
- **Old URLs redirect:** `/admin/inventory` goes to `/admin/ops/inventory`, `?tab=` goes to that
  tab's ops page (an unknown tab goes to Inventory), `/admin/inventory/count` goes to
  `/admin/ops/count`. The sidebar has one Inventory entry; the Ops entry is gone.

**Ops redesign (2026-11-02)**, on branch `claude/ops-redesign`, with its PR to `pre-release`.
- **Pages** under `/admin/ops`, in their own light/dark look and built for phone and laptop:
  - the recipe page for dishes and made items, with pack-price entry ("58/100g") and adding a new
    ingredient from the picker;
  - the Recipes list, with status, margin and "vs last week";
  - the New made item page, which points to an item already in stock instead of duplicating it;
  - the Daily sheet, where the owner approves prices, with the ripple per change;
  - the Inventory page, with the count box, a Counted column and Edit all.
- **Backend:**
  - `price_status` on purchases (only approved prices count; owner and unchanged-price lines are
    approved straight away, and yes/no items never wait);
  - made items costed recursively, with a cycle guard and an automatic yield;
  - the transitive ripple, `GET /costing/overview` and `POST /items/{id}/pack-price`;
  - `brand`, `has_recipe` and `last_counted` on items.
- **Checked on the production copy:** the WhatsApp cookie comes to ₹150.21 a batch and ₹48.82 a
  portion (62%). A +21% butter purchase showed "1 dish costs more, ₹3.9 a portion" and, once
  approved, moved the cookie to ₹52.72 (59%).
- Menu costing still works. The old Inventory tabs are gone (see "Inventory in one place").

Purchase sheet (3), backend only: `total_amount` and `vendor_id` on purchase rows, a minimal
`vendors` table, `POST /transactions/purchase/check` (the >30% jump warning, dry run) and
`GET /purchases?business_date=` (the day's lines and total). Price resolution lives in
`backend/app/utils/pricing.py`; items return `current_price`, `price_source`, `price_as_of`,
and dish costing now prices from it. Every stock movement records the unit it was entered in
(`inventory_transactions.unit`), and a purchase is read in the item's unit as it is now: after a
g → kg change, "4000 g for ₹480" still prices at ₹120/kg and shows as 4 kg on the day's sheet. A
purchase in a unit the item can no longer convert from (pcs → kg) is passed over for the typed
price. Rows from before the column existed were backfilled with their item's unit at the time.

Purchase sheet screen (3), shipped as the **Purchases** tab in Inventory, built to the owners'
paper sketch: an editable table per day plus a keyboard-first new line (item ⏎ rate ⏎ count ⏎;
unit qty defaults to 1). Rows carry `pack_count`, so unit qty = quantity ÷ count and rate =
total ÷ count — only totals are stored. Items still in g/ml are entered in kg/L. The picker ranks
by what gets restocked (`GET /purchases/frequent`); an unknown item is added inline via
`POST /items/quick` and flagged `needs_setup` ("New" in the setup grid until the owner saves it).
Same-day corrections: `PATCH`/`DELETE /purchases/{id}`, refused once a count has taken the line in.
Day-end writes one line into tonight's count (`PUT /counts/tonight/items/{id}`). Used / Remaining /
Wastage come from sales × recipes (`app/utils/usage.py`) and read "needs recipe" until recipes
exist — prod has none yet, so those columns fill in only after the dish costing UI (5).

Pack size (4), backend: dish costing now bridges a recipe unit to the item's unit through its
pack size (`to_item_unit` in `backend/app/utils/units.py`, shared with the sheet's Used column),
so 30 ml of chilli oil counted in 700 ml bottles costs 30/700 of a bottle. A line that only a
pack size would fix comes back with `needs_pack_size: true` and a warning naming the question
("1 bottle = how many ml?"); yes/no items and unknown units (tbsp) never ask. The prompt itself
is the dish costing UI's job (5): ask when that flag is set, save it through the setup grid's
pack columns, and re-cost.

Dish costing screen (5), shipped on the **Menu** page, owner only: a Margin chip per dish
(`54% · below 65%`, `≤ 54% · 2 gaps`, `+ Recipe`) and a "Needs attention" filter that lists
below-target dishes worst first, then dishes with gaps, then dishes with no recipe. The chip opens
the recipe sheet (`frontend/src/components/costing/RecipeSheet.tsx`): ingredients with quantity
and unit, a live cost from `POST /costing/preview`, each price's source and date, a named reason
on every line that isn't costed, the pack-size question asked on the line itself, per-dish
overheads and target, and "Use ₹X as the menu price" behind a confirmation. Unsaved changes are
kept on the device. Every costing route is now owner-only, and a recipe in the item's own unit
(1 packet of a packet item) always costs, even for units the converter doesn't know.

Vendors and order messages (7): each item has an optional usual vendor (`default_vendor_id`), set
in the setup grid's Vendor column, where "+ New vendor…" adds one. A new **Order** tab in Inventory
groups what's below its alert level by vendor, A to Z, with Unassigned last, and renders one
paste-ready message per vendor ("Good evening. Please send tomorrow: • Hot sauce — 3 bottles")
with a Copy button. The count's "Count saved" screen leads there, and the Daily count tab says how
many items are low. Quantities are suggestions back to twice the alert level, rounded up to whole
units or hundreds of g/ml, and editable; a line can be left out; yes/no items go by name alone.
The owner can add or change a vendor's phone on the same screen (`PATCH /vendors/{id}`).
Copy-paste only: nothing is sent automatically.

**MRP and prices as typed (2026-12-07, December batch item 1).**
- **Stored as typed.** `inventory_items` gains `price_amount/qty/unit` and `mrp_amount/qty/unit`
  ("₹58 / 400 g" is 58, 400, g). Costing reads the typed price at full precision (₹99 / 7 g ×
  700 g costs ₹9,900.00, not ₹9,900.03); an approved purchase is read unrounded too.
  `cost_per_unit` stays, as a 4-place cache for the SQL that multiplies by it.
- **One writer.** A model hook keeps the two in step: a bare `cost_per_unit` write (grid number,
  reprice, create) becomes "₹v / item unit"; a unit change keeps the typed form and works the
  cache out again. The old g -> kg conversion rounded prices to paise; that is gone, as is the
  grid's orange per-g warning. A bare price on a pcs -> kg change still carries over as before.
- **API.** `PATCH /inventory/items/{id}` and the grid's bulk PATCH take `typed_price` and `mrp`
  ({price, pack_quantity, pack_unit}, null clears); owner-only like every item write. Items
  return `typed_price`, `mrp`, `mrp_rate` and, for a purchase price, `price_bill` (total,
  quantity, unit, packs). `POST /items/{id}/pack-price` stores the typed form and no longer clears
  or overwrites a pack size; it fills an empty one for a packet priced by weight.
- **MRP never costs.** Each costed line carries `mrp_cost`; the breakdown carries `mrp_cost` and
  `mrp_actual_cost` over the lines with an MRP. An MRP edit writes no price-history row; a typed
  price re-entered in another form at the same rate (₹58/400 g → ₹145/kg) writes none either.
- **Screens.** Setup grid, Inventory page and recipe page show the price as typed (a purchase as
  billed: "₹480 / 4 kg · 2 packs") with the rate under it (₹145 / kg, ₹60 / L, ₹12 / pc). MRP is
  a column on the Inventory and recipe pages, typed by the owner, read-only for others. The recipe
  page shows each line at MRP with the discount (₹ and %), and a total row per batch and per
  portion; lines without one read "no MRP". A g line on a packet with no pack size reads "set
  pack size" (the backend already refused to cost it). Made items have no MRP.
- **Checked in the browser** on a fresh seeded DB: the cookie with butter at ₹58 / 400 g costs ₹14.50
  for 100 g before and after butter moves g -> kg; MRPs of ₹65 / 400 g and ₹250 / 400 g show
  −₹1.75 (10.8%) and −₹7.50 (12.0%), −₹2.31 a portion (11.7%) over both.
- **On a phone** the Inventory page gives MRP its own labelled line (owner: a box; others: shown
  when set). Price stays in the row's subtitle, as before.
- **Deploy step:** run `price_history.record(db, "baseline", "system", "full-precision prices")`
  once after deploying, so purchase prices read unrounded don't write rows on the next change.

## Session prompts

Self-contained, so a fresh session needs no other context. Prompts for shipped steps were
removed. Their history is in git (`git log -p docs/INVENTORY_PLAN.md`). Branch from
`pre-release` and target PRs there. The two prompts both touch inventory files, so run them
one after the other, or in separate worktrees.

### Waste log

```
In /Users/angelxlakra/dev/lily-cafe-pos, branch from pre-release. Add a waste log.

Read docs/INVENTORY_PLAN.md, then "Waste, logged rather than inferred" and "Data model"
in the linked Purchases and reconciliation doc.

Add WASTE to TransactionType and a nullable `reason` column on inventory_transactions
through the idempotent ADD COLUMN path in app/db/session.py. Reasons are a fixed list:
spoiled, spilled, burnt / remade, staff meal, returned, plus an optional note. Waste lowers
stock like any movement and must show in the stock log. Keep it in the one transactions
table: the ledger is a sum over movements.

UI: one button on the Purchases tab, a few seconds per entry. It's for the tray that got
thrown out, not a spilled spoonful. Staff can log, same as purchases. Show staff meal
separately from waste wherever totals appear.

Done = staff log a thrown-out tray in seconds, stock drops, the stock log names the reason.
```

### Reconciliation (step 6)

```
In /Users/angelxlakra/dev/lily-cafe-pos, branch from pre-release. Build weekly stock
reconciliation. The waste log should already be merged; check first.

Read docs/INVENTORY_PLAN.md, then the "Reconciliation" section of the Purchases doc.
Reuse app/utils/usage.py (sales × recipes, the sheet's Used column) and units.py's
to_item_unit. Don't write a second expected-consumption path.

opening + purchased − waste − counted = consumed; dishes sold × recipe = expected;
the gap is unexplained. Count nights run to 04:00 (app/core/business_day.py).

WEEKLY, not daily: daily variance at this scale is noise. Only list items where every term
exists, and never yes/no items. A missed count breaks the chain, so mark that week
incomplete rather than assuming the previous number. Present it as "these five don't add
up, worst first, in rupees", not a ledger dump. Say in the UI that early variance reflects
recipe accuracy, not theft. Owner only.

Done = a weekly variance list the owner can act on.
```

## Landing `pre-release`

This lands the second batch. The first landed in #59. Checked 2026-10-18:

- The trial merge of `pre-release` into `main` is clean. Merge `main` into `pre-release`
  first so the PR carries the 4 commits `main` has.
- The frontend builds. The backend suite passes apart from the `.env` leak noted in
  "Pending work".
- Schema changes are additive: a `vendors` table; `total_amount`, `vendor_id`, `pack_count`
  and `unit` on `inventory_transactions`; `default_vendor_id` and `needs_setup` on items.
  The `unit` backfill only fills `WHERE unit IS NULL`, so running it twice is safe.
- `orders`, `payments`, `print_jobs`, `cash_counter`, `auth` and `admin` aren't touched.

Order:

1. `scripts/refresh-dev-db-from-prod.sh`, then `scripts/deploy-backend.sh dev`. Click
   through Purchases, Order and a dish's recipe sheet on staging.
2. Merge to `main`. Vercel ships the frontend on push.
3. `scripts/deploy-backend.sh prod`, outside service hours. The script refuses anything but
   `origin/main` and confirms the live commit afterwards.
4. Check: `curl -s https://lily-cafe-pos.fly.dev/ | jq -r .commit` equals
   `git rev-parse origin/main`, and `GET /api/v1/inventory/purchases?business_date=…`
   answers rather than 404s.

**Morning digest.** Already off: production's `app_settings` has `digest.enabled = false`
(checked 2026-10-18), so this deploy starts nothing. To turn it on, set the row to `'true'`
over `flyctl ssh console -a lily-cafe-pos`, then restart the app, because the boot check is
what creates the task.

## Deploying, and knowing what's deployed

The frontend auto-deploys from `main` on Vercel. The backend deploys only by hand, through
`scripts/deploy-backend.sh <prod|dev>`. Don't run `flyctl deploy` directly. It builds from
the working directory rather than git, and the local `fly.toml` names the *dev* app. Both
have already caused outages (2026-09-26: a "successful" release without the count routes,
and the cafe lost a night's count to a 404).

`GET /` returns the commit the image was built from. `"unknown"` means an unstamped build.
After any backend change, hit the new endpoint rather than trusting the release status.

Images v26 and earlier carry a copy of a developer's local `.env` (fixed in #56). It was
inert in production, but those images still hold it.

## Not covered here

`docs/master-project-document.md` predates this work — its header still reads October 2024.
Treat it as background, not as the current plan for inventory.
