---
name: Lily Cafe POS
description: Order, bill and close-of-day tool for Lily Cafe by Mary's Kitchen.
colors:
  coffee-brown: "#6F4E37"
  coffee-dark: "#4A3728"
  coffee-light: "#A0826D"
  lily-green: "#8B9D83"
  lily-green-light: "#A8B89F"
  lily-green-deep: "#5A6655"
  lily-ink: "#5A6655"
  cream: "#F5E6D3"
  off-white: "#FAF8F5"
  neutral-background: "#FFFCF7"
  neutral-border: "#D4C4B0"
  neutral-text-dark: "#2C2420"
  neutral-text-body: "#43352D"
  neutral-text-light: "#6B5D54"
  neutral-text-muted: "#736459"
  chart-1: "#8A4B23"
  chart-2: "#0E8F6F"
  chart-3: "#B5730A"
  chart-4: "#2456B0"
  chart-5: "#8C3A78"
  chart-6: "#4F7A1F"
  success: "#276C2B"
  error: "#B3342A"
  warning: "#9E4A06"
  info: "#1565C0"
typography:
  display:
    fontFamily: "'Playpen Sans', ui-sans-serif, system-ui, sans-serif"
    fontSize: "2rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "normal"
  headline:
    fontFamily: "'Playpen Sans', ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "normal"
  title:
    fontFamily: "'Playpen Sans', ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "normal"
  body:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.35
rounded:
  sm: "6px"
  md: "8px"
  lg: "10px"
  xl: "12px"
  2xl: "16px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  touch: "48px"
components:
  button-primary:
    backgroundColor: "{colors.coffee-brown}"
    textColor: "{colors.cream}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "48px"
  button-primary-hover:
    backgroundColor: "{colors.coffee-dark}"
    textColor: "{colors.cream}"
  button-secondary:
    backgroundColor: "{colors.cream}"
    textColor: "{colors.coffee-brown}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "48px"
  button-success:
    backgroundColor: "{colors.lily-green-deep}"
    textColor: "{colors.off-white}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "48px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.neutral-text-light}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "48px"
  card:
    backgroundColor: "{colors.off-white}"
    rounded: "{rounded.xl}"
    padding: "16px"
  input-field:
    backgroundColor: "{colors.off-white}"
    textColor: "{colors.neutral-text-dark}"
    rounded: "{rounded.lg}"
    padding: "12px 16px"
  chip:
    backgroundColor: "{colors.cream}"
    textColor: "{colors.neutral-text-dark}"
    rounded: "{rounded.full}"
    padding: "8px 16px"
  chip-active:
    backgroundColor: "{colors.coffee-brown}"
    textColor: "{colors.cream}"
  badge:
    rounded: "{rounded.full}"
    padding: "4px 10px"
    typography: "{typography.label}"
---

# Design System: Lily Cafe POS

## Overview

**Creative North Star: "Mary's Kitchen Notebook"**

Playpen Sans, the notebook hand, gives the app a handwritten, homely warmth. Everything underneath it is plain and practical: table numbers, running orders, bills and cash counts, set in a sturdy sans on warm cream paper. The notebook is the kitchen's own. It is warm and a little personal, but it stays orderly, because the counter has to settle bills from it in a queue.

Density is moderate. Screens run from a phone-first waiter floor (table grid, bottom navigation, cart drawer) to a desktop counter and owner layout (collapsible roasted-brown sidebar with cards on cream). There is a full dark mode, toggled by a `.dark` class, which re-tones the palette to warm espresso rather than switching to neutral grey.

The system currently layers depth through soft shadows, gradient-filled primary buttons and hover lift. That is recorded below exactly as implemented and flagged as drift. It is more ornament than a billing tool needs.

**Motion** explains what changed; it never decorates or makes anyone wait. One decelerating curve (`--ease-settle`, `cubic-bezier(0.16, 1, 0.3, 1)`) and short timings: presses 120ms, state changes 200ms, overlays 250ms, theme fades 300ms. Entrances are `animate-fade-in` (scrims, banners), `animate-scale-in` (dialogs), `animate-slide-up` (bottom sheets) and `animate-row-in` (list rows). Changes on live lists use `animate-arrive`, `animate-highlight` and `animate-depart`. Money counts to its new value with `useCountUp`, and a finished action gets one `animate-draw` checkmark. The screen's one authored moment is the bill settling in the payment modal. Under `prefers-reduced-motion`, movement becomes a plain fade while colour and state changes stay.

**Key Characteristics:**
- Playpen Sans, the handwritten face, is used for headings and table numbers only. Everything operational is set in sans.
- Warm roasted-brown primaries on cream and off-white paper, with lily green for positive and settled states.
- Every tappable control is at least 48px. The floor is a touch surface.
- Money and counts are set in the plain sans with lined-up (tabular) digits.
- Dark mode is espresso-warm, never cool grey.
- Motion is short, decelerating and informative: counts roll, finished things get one checkmark, nothing bounces.

## Colors

A roasted-coffee palette on cream paper, with one botanical green borrowed from the lily logo.

### Primary
- **Roasted Coffee** (coffee-brown): primary actions, active chips, focus borders on inputs. It is the colour of "do this".
- **Espresso** (coffee-dark): the sidebar background and the deep end of the primary gradient. Hover state for primary buttons.
- **Milky Latte** (coffee-light): sidebar dividers, secondary button borders, hover borders on chips.

### Secondary
- **Lily Leaf** (lily-green): fills and tints for paid or settled states, available tables and positive indicators. Taken from the lily mark. Too light for text (2.7:1).
- **Pale Lily Leaf** (lily-green-light): lighter tints behind green states.
- **Deep Lily Leaf** (lily-green-deep): filled "done" controls with white icons, such as the count's ✓ and the success button.
- **Lily Ink** (lily-ink): Lily Leaf for text and icons on paper. It re-tones to a pale green in dark mode.

### Neutral
- **Cream Paper** (cream): secondary button fill, chips at rest, soft gradient backgrounds, text on dark brown.
- **Notebook White** (off-white): card and input surfaces.
- **Warm Page** (neutral-background): the page background under everything.
- **Pencil Rule** (neutral-border): input strokes, card hairlines and dividers.
- **Ink** (neutral-text-dark): headings and primary figures.
- **Body Ink** (neutral-text-body): default running text.
- **Faded Ink** (neutral-text-light) and **Margin Note** (neutral-text-muted): secondary labels, placeholders and meta.

### Functional
- **success / error / warning / info**: deep green, brick red, burnt amber and blue, used for status text, badges and destructive affordances, and as `/10` tints behind them. They are dark enough to read as text (at least 4.5:1 on paper, page and cream). In dark mode they re-tone lighter, so text on a solid status fill switches to dark (`dark:text-neutral-background`). They are semantic signals, not brand colours.

### Named Rules
**The Brown Means Go Rule.** Roasted Coffee is the only colour for the primary action on a screen. Settled or paid outcomes get Lily Leaf, not brown.

**The Readable Signal Rule.** Status and Lily Leaf text always uses a token that passes 4.5:1 (`text-success`, `text-warning`, `text-error`, `text-info`, `text-lily-ink`). Never hard-code a hex to get a darker shade.

**The Espresso Dark Rule.** Dark mode re-tones every token to warm brown-black (page `#1C1812`, surface `#2A2419`, raised `#3A3128`, text `#F5F0E8`). Never introduce neutral greys (`neutral-800` and similar) in dark mode.

## Typography

**Heading Font:** Playpen Sans 600, self-hosted in `/fonts/` (fallback: the system sans). Open licence (OFL), kept beside the files. The Latin file is 24 KB and includes ₹, fractions and arrows. The Hindi file is 90 KB and downloads only when a heading contains Hindi.
**Body Font:** the system sans (`ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto…`), in 400, 500, 600 and 700. Nothing is downloaded for body text, so screens paint immediately on a phone and the app works on a local network with no internet. Playpen Sans is the only face the app ships.
**Figures:** the system sans with tabular digits, set once on `body`. There is no monospace face, except for keyboard keys in the shortcuts help.

**Character:** a handwritten notebook heading over a plain working hand. The contrast is the brand. Playpen Sans supplies the personality so that nothing else has to.

**Stock and staff pages (`/admin/ops`)** follow the same heading rules. Titles inside their cards step down to 18px, and `ops.css` sets the sizes of their dense tables and forms.

### Sizes
Seven steps, set as Tailwind tokens: 13 (`text-xs`), 14 (`sm`), 16 (`base`), 18 (`lg`), 22 (`xl`), 28 (`2xl`) and 32px (`3xl`). They don't change with screen width. The one larger figure is today's sales on the Ask page.

### Hierarchy
- **Display** (Playpen 600, 32px, 1.25): the big table numbers on the waiter grid.
- **Headline** (Playpen 600, 28px, 1.35): page titles. A plain `h1` needs no classes.
- **Title** (Playpen 600, 22px, 1.4): sections, menu categories and dialog titles. A plain `h2` needs no classes. Pinned phone headers use this size for their `h1` too.
- **Small title** (Playpen 600, 18px): card and chart titles, `font-heading text-lg` on an `h3`. The smallest size for Playpen.
- **Item** (sans 600, 16px, 1.4): dish names. A plain `h3` is sans, because most of ours are dish names and labels.
- **Body** (sans 400, 1rem, 1.6): all operational copy and form text.
- **Label** (sans 600, 13px): badges, bottom-nav labels and sidebar sub-captions. The sidebar caption is uppercase with 0.3em tracking.

### Named Rules
**The Notebook Hand Is a Heading Rule.** Playpen Sans is only for headings, brand wordmarks and table numbers. Never use it below 18px, or for prices, buttons, form labels or anything someone has to read under pressure.

**The Honest Numbers Rule.** Rupee amounts, quantities and order numbers use the plain sans, whose digits line up in columns. Playpen's digits don't line up, so an amount inside a heading takes `font-sans`.

**The Room for Hindi Rule.** Playpen headings keep a line height of at least 1.35 wherever Hindi can appear, so the marks above and below the letters aren't cut off.

## Layout

The layout is mobile-first and follows an 8px rhythm. Tailwind's default spacing scale is used, with 4, 8, 16, 24 and 32px dominating. `--spacing-18` (72px) and `--spacing-88` (352px) are the only custom steps.

- **Waiter floor (phone):** a table grid that steps from 2 to 5 columns (`grid-cols-2 sm:3 md:4 lg:5`, 16px gap). There is a fixed bottom navigation bar with 48px items and a floating cart button, and content keeps a `pb-24` bottom pad to clear the bar.
- **Counter and owner (desktop):** a left sidebar that collapses to an icon rail, becomes an overlay drawer below `lg` (1024px), and has content cards on the Warm Page background.
- **Breakpoints:** Tailwind defaults (sm 640, md 768, lg 1024, xl 1280). `lg` is the sidebar and bottom-nav switch.
- **Tonight's count:** full screen with one pinned bar (exit, current category, progress) and the actions pinned at the bottom, in thumb reach. Category headings scroll with the list, and finished categories fold into a one-line summary.

**The 48px Floor Rule.** Every interactive control has a hit area of at least 48 × 48px (`--min-height-touch`, `touch-target-large`). This is non-negotiable on the waiter and count screens.

## Elevation & Depth

The system is currently a **soft-lift hybrid**. Cards carry a two-layer ambient shadow at rest. Primary buttons carry a coloured drop shadow and a gradient, and they rise by 1px on hover. Interactive cards rise by 2 to 3px, and `surface-glass` adds a 12px backdrop blur. Dark mode swaps shadows for a faint warm border (`rgba(184,145,106,0.15)`).

> **Flagged as drift.** Depth is expressed four ways at once: three shadow levels, gradients, hover lift and glass. That exceeds what a counter tool needs, and lift-on-hover does nothing on the touch devices where most use happens. Future work should converge on a flatter, tonal model rather than add more elevation.

### Shadow Vocabulary
- **Soft** (`0 2px 8px rgba(44,36,32,0.06), 0 4px 16px rgba(44,36,32,0.04)`): the default `<Card>`.
- **Medium** (`0 4px 12px rgba(44,36,32,0.08), 0 8px 24px rgba(44,36,32,0.06)`): the hover state of interactive cards.
- **Strong** (`0 8px 20px rgba(44,36,32,0.12), 0 16px 40px rgba(44,36,32,0.08)`): modals and prominent panels.
- **Button drop** (`0 8px 16px -10px rgba(79,50,35,0.6)`): primary button at rest.

### Named Rules
**The No New Shadows Rule.** Don't add shadow levels, glass surfaces or gradients. Reuse Soft, Medium and Strong, or go flat.

## Shapes

Corners are gently rounded and never sharp. Buttons are 6px (`btn`) or 8px (`rounded-lg`, the most common radius in the codebase). Inputs are 10px, cards and panels are 12px (`rounded-xl`), and large modals are 16px. Chips, badges, avatars and the sidebar collapse toggle are full pills or circles. Borders are thin hairlines in Pencil Rule. Inputs and chips use a slightly heavier 1.5px stroke so they read as touchable.

## Components

### Buttons
Tactile and confident, and sized for a thumb.
- **Shape:** gently rounded (6px), minimum 48 × 48px, 16px horizontal padding, weight 500.
- **Primary** (`btn-primary`): a 135° gradient from Roasted Coffee to Espresso, with Cream Paper text and a coloured drop shadow.
- **Hover / Active:** hover rises 1px and deepens the gradient. Active returns to 0. Disabled drops to 55% opacity with no shadow.
- **Secondary** (`btn-secondary`): Cream Paper fill, Roasted Coffee text and a Milky Latte border.
- **Success** (`btn-success`): a Lily Leaf gradient. Used for confirm payment, mark served and save count.
- **Destructive** (`btn-destructive`): a 12% red tint with a red border. Not solid red.
- **Ghost** (`btn-ghost`): transparent with Faded Ink text.
- **Divergent:** the `<Button>` React component (used 4 times) has its own variant set (solid `bg-success` or `bg-error`, `rounded-lg`, a focus ring). It is not canonical. The `.btn-*` utilities are the source of truth.

### Chips
- **Style:** pill, Cream Paper fill, 1.5px Pencil Rule border, 14px weight 500. Used for menu category filters and date quick filters.
- **State:** active switches to the Roasted Coffee gradient with Cream Paper text. Dark active flips to a light coffee fill with espresso text.

### Cards / Containers
- **Corner Style:** 12px.
- **Background:** Notebook White with a 50% Pencil Rule hairline. The `filled` variant uses Cream Paper.
- **Shadow Strategy:** Soft at rest, Medium on interactive hover (see Elevation & Depth).
- **Internal Padding:** 16px on phone and 24px from `sm` up. The `lg` variant is 24 to 32px.

### Inputs / Fields
- **Style:** full width, Notebook White, 1.5px Pencil Rule stroke, 10px radius, 12 × 16px padding, 1rem text.
- **Focus:** the border turns Roasted Coffee, the fill goes to white, and a soft 3px coffee halo appears.
- **Disabled:** Pencil Rule fill at 60% opacity.
- **Count input:** centred, bold 1.125rem numerals, spinners removed, max 100px wide. Used for inventory counts.

### Navigation
- **Sidebar (every admin page):** Espresso background, with the lily logo and the branch name in Playpen Sans. Daily jobs sit on top with icons; the rest are in groups that fold, one open at a time. The current page has a Roasted Coffee fill. It collapses to an icon rail, and below 1024px it is a drawer opened from More.
- **Bottom bar (admin, below 1024px):** four daily jobs and More, the waiter bar's size and layout with the sidebar's Roasted Coffee fill on the current tab. For the owner, More carries the branch name.
- **Bottom nav (waiter):** fixed and equal-width, with 24px icons over 13px semibold labels. The active tab has a Roasted Coffee gradient fill and a Cream Paper indicator bar along the top edge.

### Table Tile (signature)
This is the waiter's entry point. A square card carries the table number in Playpen Sans at 32px with a status pill underneath. Occupied tables show a soft blurred Lily Leaf glow in the corner. Tiles sit in a responsive 2 to 5 column grid.

### Count Row (signature)
One line per stock item in Tonight's Count. The name and a status line sit on the left. On the right, in right-thumb reach, are a 48px ✓ ("matches") and a `− value +` stepper with press-and-hold. Values display as ½, ¼ and ¾. The row tints Lily Leaf when checked and Cream when changed, and big differences get a burnt-amber warning. Finished categories fold into a one-line summary.

### Settling Bill (signature)
The payment modal's Remaining tile counts down as payments are added. When it lands on ₹0, the tile turns Lily Leaf, reads "Fully paid", a checkmark draws in, and Complete fills with brown from left to right. The button is enabled by the real balance, not by the animation.

### Charts (analytics)
- **Series colours** come from `chart-1` … `chart-6` in that fixed order, assigned to the entity rather than its rank, so a filter never repaints the survivors. There is no seventh colour: anything past six folds into "Other" or becomes small multiples.
- **The palette is validated**, not chosen by eye: every step clears the lightness band, the chroma floor, colour-vision separation and 3:1 against the chart surface. Dark mode has its own steps (`#C07F45`, `#31A085`, `#BE7F22`, `#5C92DC`, `#B3679F`, `#71A044`), not a flip of the light ones.
- **Magnitude uses one hue**, mixed toward the chart surface (the Busy Times heatmap). Never a rainbow.
- **Status stays status:** paid, active and cancelled use the success, warning and error tokens with labels, and those colours are never reused as "series 4".
- **Text wears text tokens.** Titles, values, axis labels and legends use Ink and Margin Note; colour belongs to the marks.
- **One measure per axis.** Rupees and units don't share a scale; use a second chart instead.
- **Colours are read from tokens at runtime** through `useChartTheme`, never branched on the theme inside a component.

### Ask page
A scrapbook page, not a chat: one answer fills the page, and a tap or a question turns to the next. These pieces belong to this page only (`.ask-*` in `index.css`):
- **Decoration:** a drawn Lily Leaf underline below the title, a cup on the opening page and on "can't answer" pages, and the day's sales on a slightly tilted note held with tape. Answers themselves carry only the underline, and “What changed” sits on a flat taped note.
- **Pills** say what the page is about (days, dish) and open a sheet to change it. Either/or choices stay visible worded toggles.
- **Bars are buttons**, not Recharts, because each one opens its day. The earlier period sits behind in Neutral Border. Above 7 bars, a tap picks the bar and a full-size row below opens it.
- **Rows** are at least 56px: name, figure, arrow.
- **Errors** appear beside the question box, in view at any scroll position. The page and the typed words stay.

### Badges
Pill-shaped, 13px weight 600, with semantic tints for order and payment status.

### Icons
Phosphor Icons. `duotone` is the default weight, with `bold` for emphasis and `fill` for active states. The payment method icons (cash, card, UPI) are PNGs in `/public/icons`.

## Do's and Don'ts

### Do:
- **Do** use the `.btn-*`, `card`, `chip`, `badge` and `input-field` utilities from `index.css` before writing new Tailwind stacks.
- **Do** keep every interactive control at 48px or larger.
- **Do** leave rupee amounts and counts in the plain sans; the digits already line up.
- **Do** use Lily Leaf for paid, served and available states, and Roasted Coffee for the next action.
- **Do** define dark-mode colours by re-toning tokens under `.dark`, keeping them warm.
- **Do** take chart colours from `useChartTheme` and the `chart-1…6` tokens, in fixed order.
- **Do** use the shared motion utilities (`animate-*`, `useCountUp`, `useListPresence`) and `--ease-settle` rather than new keyframes or curves.
- **Do** give every async surface a plain-language error with a retry (`describeApiError`), and never lose what someone typed.

### Don't:
- **Don't** set prices, buttons or form labels in Playpen Sans.
- **Don't** introduce cool neutral greys (`neutral-800`, `bg-white` without a dark override) in either theme.
- **Don't** add new shadow levels, glass panels or gradients. Depth is already over-expressed.
- **Don't** extend the `<Button>` component's divergent variant set. Align it with `.btn-*` or use the utilities directly.
- **Don't** add more `!important` dark-mode patches to `index.css`. Fix the token instead.
- **Don't** hard-code a hex or branch on `theme === 'dark'` inside a chart; the tokens already re-tone.
- **Don't** put two measures of different scale on one axis, or use a single-hue ramp to tell separate things apart.
- **Don't** use bounce or elastic curves, infinite loops, hover lift, or staggered reveals across long lists.
- **Don't** use browser `alert`/`confirm`. Use `ConfirmDialog` or an inline message.
- **Don't** mark a card with a thick coloured left edge. Use a thin tinted border.
