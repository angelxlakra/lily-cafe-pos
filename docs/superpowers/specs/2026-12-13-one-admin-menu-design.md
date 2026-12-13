# One admin menu, daily jobs first

Status: built 2026-12-13; approved the same day (option A, with the two answers under "Decided").

## Why

The admin has two menus. "Inventory" in the sidebar opens a second menu holding stock, staff,
pay and recipes. Attendance, a daily job, takes the owner 2 clicks on a laptop and 5 taps on a
phone. Several names clash: Order / Active Orders, Setup / Settings.

## Goals

- One menu on every admin page. Daily jobs are one tap away on a phone and on a laptop.
- Each login sees only what it can use in the branch it is working in.
- One branch switch, in one place. No "Back to admin".

Not in scope: changing what any page does, page addresses, the waiter screens, or permissions.
The stock pages keep their plain spreadsheet look and branch colours; only their menu goes.

## The menu

`*` owner only, `(L)` Lily Cafe only, `(M)` Mary's Kitchen only.

| Group | Items, in order |
|---|---|
| Every day (always open) | Active orders (L), Daily sales (M), Cash counter, Attendance, Morning run, Daily sheet, Count |
| Stock | Inventory, Vendor orders (L), Transfers, Stock log, Waste log |
| Orders | Order history (L), Tables (L) |
| Staff and pay | Staff list\*, Pay\* |
| Menu and recipes | Menu (L), Recipes\* |
| Reports and setup | Analytics\* (L), Vendors\* (L), Items and categories\*, Cafe settings\* (L) |

- A group with nothing to show for this login and branch is left out.
- Groups start folded, except the one holding the current page. Opening one closes the other.
- Renamed, in the menu and in the page heading: Order → Vendor orders; Setup → Items and
  categories; Settings → Cafe settings; Staff → Staff list; Menu Management → Menu;
  Sales → Daily sales; Waiter View → Tables.
- A page inside another highlights its parent: a recipe highlights Recipes, a staff month Attendance.
- "Cash by day" and "Tools" stay out of the menu, as today.

## Laptop (1024px and wider)

The existing brown sidebar, on every admin page. At the top, the Lily Cafe / Mary's Kitchen
switch for the owner, or the branch name for other logins. Theme and Logout stay at the bottom.
Folded to icons, it shows the daily items and one icon per group; a group icon unfolds the
sidebar with that group open. The current branch still shows as a small badge.

## Phone and tablet (under 1024px)

    [ Orders ] [ Cash ] [ Attendance ] [ Count ] [ More ]     Lily Cafe
    [ Sales  ] [ Cash ] [ Attendance ] [ Count ] [ More ]     Mary's Kitchen

The bar is on every admin page. More opens the full menu with the branch switch, theme and
Logout. The menu buttons in page headers go. Save bars that sit at the bottom of a page
(Attendance, the staff month sheet) sit above the bar.

Tonight's count stays full screen with no menu, so nobody leaves a half-done count by accident.

## Approaches

- **A. One menu, daily jobs first (picked).** Fewest taps for daily work; rarer pages cost one more.
- **B. One menu, grouped by area, all visible.** Nothing hidden, but the owner sees over 20 items.
- **C. Two menus, renamed and reordered.** Least work; daily stock work on a phone stays as slow.

## How it's built

- One list of menu items (label, address, icon, group, who sees it) in one file. The sidebar, the
  phone menu and the phone bar all read it. One test covers owner and admin in both branches.
  Frontend tests need Node 22.6 or newer.
- `AdminLayout` wraps every admin page, stock pages included. `OpsLayout` shrinks to the wrapper
  that gives those pages their look; its top bar, drawer, bottom bar and their CSS are deleted.
- This reverses part of the 2026-11-02 decision in `docs/INVENTORY_PLAN.md` (stock pages have no
  POS sidebar). That file gets a decision line and a "What shipped" entry.
- Checked in the running app for owner and both admins, in both branches, on phone, tablet and
  laptop, light and dark. The wide tables (Daily sheet, Items and categories, Recipes) are checked
  with the sidebar open, since they lose 240px.

## Decided

- Morning run, Daily sheet and Count are daily jobs and stay in Every day.
- Mary's Kitchen does not show Vendor orders or Vendors. Their addresses and links are closed there
  too. This changes the inventory plan, which listed vendors for Mary's.

## Already done, separately

- Switching the owner to Mary's Kitchen now hides and blocks Lily-only pages.
- The main address opens the login, or the admin when signed in. Waiters use `/tables`.
