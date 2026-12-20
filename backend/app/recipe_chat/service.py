"""Turn the model's reading of a recipe into a draft the owner can check.

The model only proposes. This module decides what is matched, what needs a tap
and what must be asked, and writes every question from real names. The same
`settle` runs on every request, with or without a model call, so tapping a
candidate or typing an answer is re-checked here and never trusted from the browser.
"""

import re
import uuid
from difflib import SequenceMatcher
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ask.entities import match_dish
from app.crud import costing_crud
from app.db.session import branch_of
from app.models.costing_models import DishCosting
from app.models.inventory_models import InventoryItem
from app.models.models import MenuItem
from app.recipe_chat.llm import ExtractedRecipe, Extractor, OpenCard, PriorLine
from app.utils.units import IncompatibleUnitError, is_measure, normalize, to_item_unit

MAX_CANDIDATES = 5


class Candidate(BaseModel):
    id: int
    name: str
    brand: str | None = None
    unit: str | None = None


class Line(BaseModel):
    """One ingredient. The client sends back what it knows; the server re-derives the rest."""

    key: str = ""
    heard: str = ""
    name_as_said: str = ""
    brand_as_said: str | None = None
    item_id: int | None = None
    alternatives: list[int] = Field(default_factory=list)
    quantity: float | None = None
    unit: str | None = None
    # Set when the owner touched the line (picked an item, typed an answer): the model can't change it any more.
    locked: bool = False
    # Set when the owner confirmed the item ("Check" tapped, or picked from the chips).
    confirmed: bool = False
    # Worked out here:
    item_name: str | None = None
    item_unit: str | None = None
    status: Literal["ok", "check", "ask"] = "ask"
    candidates: list[Candidate] = Field(default_factory=list)
    question: str | None = None
    # Shown beside a Check, e.g. a brand that differs from the item's.
    note: str | None = None
    not_costed: bool = False


class Subject(BaseModel):
    kind: Literal["dish", "made", "unknown"] = "unknown"
    name: str | None = None
    menu_item_id: int | None = None
    item_id: int | None = None
    locked: bool = False
    # Worked out here:
    status: Literal["ok", "ask"] = "ask"
    candidates: list[Candidate] = Field(default_factory=list)
    can_create: bool = False
    existing_costing_id: int | None = None
    question: str | None = None


class Draft(BaseModel):
    """One recipe card."""

    key: str = ""
    # Set by the page after this card was saved; the server only carries it.
    saved: bool = False
    # Set by the page when the card was continued on the recipe page; the server only carries it.
    handed_off: bool = False
    subject: Subject = Field(default_factory=Subject)
    batch_makes: float | None = None
    batch_locked: bool = False
    lines: list[Line] = Field(default_factory=list)
    ignored: list[str] = Field(default_factory=list)
    # Worked out here:
    batch_question: str | None = None
    questions: list[str] = Field(default_factory=list)
    ready: bool = False


_IS_WORD = re.compile(r"[^a-z0-9 ]+")


def _norm(text: str | None) -> str:
    return _IS_WORD.sub(" ", (text or "").lower()).strip()


def _pretty(n: float) -> str:
    return f"{n:g}"


def _similar(name: str, items: dict[int, InventoryItem], skip: set[int]) -> list[InventoryItem]:
    """Inventory items that look like `name`, best first. The code's own suggestions, whatever the model offered."""
    wanted = _norm(name)
    if not wanted:
        return []
    words = set(wanted.split())
    scored = []
    for item in items.values():
        if item.id in skip:
            continue
        have = _norm(item.name)
        have_words = set(have.split())
        score = 1.0 if have == wanted else 0.85 if (words <= have_words or have_words <= words) else SequenceMatcher(None, wanted, have).ratio()
        if score >= 0.6:
            scored.append((score, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _, item in scored[:MAX_CANDIDATES]]


def _suggest(line: Line, items: dict[int, InventoryItem], alternatives: list[InventoryItem], skip: set[int]) -> list[Candidate]:
    """What the model offered first, then look-alikes from the inventory, without repeats."""
    pool = [*alternatives, *_similar(line.name_as_said or line.heard, items, skip | {i.id for i in alternatives})]
    return [_candidate(i) for i in pool[:MAX_CANDIDATES]]


def _candidate(item: InventoryItem) -> Candidate:
    return Candidate(id=item.id, name=item.name, brand=item.brand, unit=item.unit)


def build_catalogue(db: Session) -> tuple[str, dict[int, InventoryItem]]:
    """The active items of this branch, in a stable order, as the prompt's catalogue."""
    items = db.query(InventoryItem).filter(InventoryItem.is_active).order_by(InventoryItem.id).all()
    made = {i for (i,) in db.query(DishCosting.inventory_item_id).filter(DishCosting.inventory_item_id.isnot(None)).all()}
    rows = [
        f"{i.id} | {i.name} | {i.brand or ''} | {i.unit} | {'made' if i.id in made else 'yes/no' if i.is_presence else ''}".rstrip(" |")
        for i in items
    ]
    return "\n".join(rows), {i.id: i for i in items}


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------

def _settle_item(line: Line, items: dict[int, InventoryItem], by_name: dict[str, list[InventoryItem]]) -> InventoryItem | None:
    """Decide how sure the item match is. Returns the item only when one is chosen."""
    item = items.get(line.item_id) if line.item_id else None
    if line.item_id and item is None:
        line.item_id = None  # retired, from another branch, or invented: never kept
    alternatives = [items[i] for i in dict.fromkeys(line.alternatives) if i in items and i != line.item_id]

    if item is None and line.brand_as_said:
        # The model gave up between two butters, but she named the brand: that settles it.
        said_name, brand_said = _norm(line.name_as_said), _norm(line.brand_as_said)
        pool = {i.id: i for i in [*alternatives, *by_name.get(said_name, [])]}
        named = [i for i in pool.values() if _norm(i.name) == said_name and _norm(i.brand) == brand_said]
        if len(named) == 1:
            line.item_id = named[0].id
            return _settle_item(line, items, by_name)

    if item is None:
        line.status, line.item_name, line.item_unit = "ask", None, None
        line.candidates = _suggest(line, items, alternatives, set())
        line.question = f"Which item is “{line.name_as_said or line.heard}”?" if line.candidates else f"I couldn't find “{line.name_as_said or line.heard}” in your inventory."
        return None

    line.item_name, line.item_unit = item.name, item.unit
    line.candidates, line.note = [], None
    said, brand_said = _norm(line.name_as_said), _norm(line.brand_as_said)
    # Older drafts and models put the brand inside the name ("amul butter").
    branded = lambda i: {_norm(f"{i.brand} {i.name}"), _norm(f"{i.name} {i.brand}")} if i.brand else set()
    name_ok = lambda i: said == _norm(i.name) or said in branded(i)
    same_name = [i for i in by_name.get(_norm(item.name), []) if i.id != item.id]

    if same_name and not line.confirmed:
        # Two butters: only her naming the brand picks one, whatever the model chose.
        by_brand = [i for i in [item, *same_name] if (brand_said and _norm(i.brand) == brand_said) or said in branded(i)]
        if len(by_brand) == 1:
            item = by_brand[0]
            line.item_id, line.item_name, line.item_unit = item.id, item.name, item.unit
            line.status, line.question = "ok", None
            return item
        line.status, line.item_id, line.item_name, line.item_unit = "ask", None, None, None
        line.candidates = [_candidate(i) for i in [item, *same_name][:MAX_CANDIDATES]]
        line.question = f"Which {item.name}?"
        return None

    if line.confirmed:
        line.status = "ok"
    elif name_ok(item):
        if brand_said and item.brand and _norm(item.brand) != brand_said:
            line.status = "check"
            line.note = f"You said {line.brand_as_said}; this one is {item.brand}."
        else:
            line.status = "ok"
    else:
        line.status = "check"
        line.candidates = _suggest(line, items, alternatives, {item.id})
    line.question = None
    return item


def _canonical_unit(unit: str, item: InventoryItem) -> str:
    if unit.strip().lower() == item.unit.strip().lower():
        return item.unit
    u = normalize(unit)
    return "L" if u == "l" else u


def _settle_amount(line: Line, item: InventoryItem) -> None:
    line.not_costed = item.is_presence
    if item.is_presence:
        # A yes/no item is one thing, never an amount (it is covered by overheads).
        line.quantity, line.unit, line.question = 1.0, item.unit, None
        return
    ask_in = ("ml" if normalize(item.unit) in ("ml", "l") else "g") if is_measure(item.unit) else item.unit
    if line.quantity is None or line.quantity <= 0:
        line.question = f"How much {item.name}? (in {ask_in})"
        return
    line.quantity = round(line.quantity, 4)
    unit = (line.unit or "").strip()
    if not unit and not is_measure(item.unit):
        unit = item.unit  # "bao bun 4": a bare count of something counted in pieces
    try:
        if not unit:
            raise IncompatibleUnitError("no unit")
        to_item_unit(line.quantity, unit, item.unit, item.pack_size, item.pack_unit)
    except IncompatibleUnitError:
        said = f"{_pretty(line.quantity)} {unit}".strip()
        line.question = f"How many {ask_in} is {said} of {item.name}?"
        return
    line.unit, line.question = _canonical_unit(unit, item), None


# ---------------------------------------------------------------------------
# Subject and batch
# ---------------------------------------------------------------------------

def _settle_subject(db: Session, subject: Subject, kind_hint: str | None) -> None:
    if subject.kind == "unknown" and kind_hint in ("dish", "made"):
        subject.kind = kind_hint
    subject.candidates, subject.can_create, subject.existing_costing_id = [], False, None

    if subject.kind == "unknown":
        subject.status, subject.question = "ask", "Is this a dish you sell, or something you make for other recipes?"
        return

    if subject.kind == "dish":
        if branch_of(db) != "lily":
            subject.status, subject.question = "ask", "Mary's Kitchen has no menu dishes to cost. Choose “Something we make”."
            return
        menu = {m.id: m for m in db.query(MenuItem).all()}
        chosen = menu.get(subject.menu_item_id) if subject.menu_item_id else None
        if chosen is None and subject.name:
            match = match_dish(subject.name, [m.name for m in menu.values()])
            by_name = {m.name: m for m in menu.values()}
            if match.is_resolved:
                chosen = by_name[match.name]
            else:
                subject.candidates = [Candidate(id=by_name[n].id, name=n) for n in match.candidates]
        if chosen:
            subject.menu_item_id, subject.name, subject.status, subject.question = chosen.id, chosen.name, "ok", None
            existing = costing_crud.get_costing_by_menu_item(db, chosen.id)
            subject.existing_costing_id = existing.id if existing else None
            return
        subject.menu_item_id, subject.status = None, "ask"
        subject.question = (
            f"Which dish is “{subject.name}”?" if subject.candidates
            else f"I couldn't find a dish called “{subject.name}” on the menu." if subject.name
            else "Which dish is this recipe for?"
        )
        return

    # made
    items = {i.id: i for i in db.query(InventoryItem).filter(InventoryItem.is_active).all()}
    chosen = items.get(subject.item_id) if subject.item_id else None
    if chosen is None and subject.name:
        # Exact name only: "Garlic mayo" must not become the ingredient "Garlic". Near matches are offered, never taken.
        exact = [i for i in items.values() if _norm(i.name) == _norm(subject.name)]
        if len(exact) == 1:
            chosen = exact[0]
        else:
            match = match_dish(subject.name, [i.name for i in items.values()])
            by_name = {i.name: i for i in items.values()}
            subject.candidates = [_candidate(by_name[n]) for n in (match.candidates or ([match.name] if match.name else []))]
    if chosen:
        subject.item_id, subject.name, subject.status, subject.question = chosen.id, chosen.name, "ok", None
        existing = costing_crud.get_costing_by_made_item(db, chosen.id)
        subject.existing_costing_id = existing.id if existing else None
        return
    subject.item_id, subject.status = None, "ask"
    subject.can_create = bool(subject.name)
    subject.question = (
        f"Which item is “{subject.name}”?" if subject.candidates
        else f"There's no item called “{subject.name}” yet." if subject.name
        else "What is this made item called?"
    )


def _settle_batch(draft: Draft) -> None:
    s = draft.subject
    draft.batch_question = None
    if draft.batch_makes is not None and draft.batch_makes <= 0:
        draft.batch_makes = None
    if draft.batch_makes is None and s.kind == "dish":
        draft.batch_question = "How many portions does one batch make?"


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------

def settle(db: Session, draft: Draft, kind_hint: str | None = None) -> Draft:
    """Re-derive every status and question from the ids, amounts and units in the draft."""
    draft.key = draft.key or uuid.uuid4().hex[:8]
    _, items = build_catalogue(db)
    by_name: dict[str, list[InventoryItem]] = {}
    for i in items.values():
        by_name.setdefault(_norm(i.name), []).append(i)

    for line in draft.lines:
        line.key = line.key or uuid.uuid4().hex[:8]
        item = _settle_item(line, items, by_name)
        if item is not None:
            _settle_amount(line, item)
    _settle_subject(db, draft.subject, kind_hint)
    _settle_batch(draft)

    questions = [draft.subject.question] if draft.subject.question else []
    questions += [draft.batch_question] if draft.batch_question else []
    questions += [l.question for l in draft.lines if l.question]
    draft.questions = questions
    # Not ready while anything is unanswered or an item match is still unconfirmed ("Check").
    unconfirmed = any(l.status == "check" for l in draft.lines)
    draft.ready = bool(draft.lines) and not questions and not unconfirmed and draft.subject.status == "ok"
    return draft


def _lines_from(recipe: ExtractedRecipe, locked: dict[str, Line], prior: dict[str, Line]) -> list[Line]:
    out: list[Line] = []
    seen: set[str] = set()
    for el in recipe.lines:
        if el.key in locked:
            out.append(locked[el.key])
            seen.add(el.key)
            continue
        out.append(Line(
            key=el.key if el.key in prior else uuid.uuid4().hex[:8],
            heard=el.heard, name_as_said=el.name_as_said, brand_as_said=el.brand_as_said, item_id=el.item_id,
            alternatives=el.alternatives, quantity=el.quantity, unit=el.unit_as_said,
        ))
    # The model can't drop a line the owner has touched.
    return out + [l for k, l in locked.items() if k not in seen]


def _merge(draft: Draft, recipe: ExtractedRecipe) -> None:
    prior = {l.key: l for l in draft.lines}
    draft.lines = _lines_from(recipe, {k: l for k, l in prior.items() if l.locked}, prior)
    draft.ignored = list(dict.fromkeys([*draft.ignored, *recipe.ignored]))
    s = draft.subject
    if not s.locked and s.status != "ok" and recipe.name:
        s.name = recipe.name
        if recipe.kind != "unknown":
            s.kind = recipe.kind
    if not draft.batch_locked and recipe.batch_makes is not None:
        draft.batch_makes = recipe.batch_makes


def _new_card(recipe: ExtractedRecipe) -> Draft:
    draft = Draft(
        subject=Subject(kind=recipe.kind, name=recipe.name), batch_makes=recipe.batch_makes, ignored=list(recipe.ignored),
    )
    draft.lines = _lines_from(recipe, {}, {})
    return draft


class TurnResult(BaseModel):
    # The cards this message touched: the open one if it was changed, plus any new ones, in order.
    drafts: list[Draft]
    # Which card to show next: the first new one, else the one that was changed.
    focus_key: str | None = None
    # One line in plain words about what just happened, written here from the cards' own state.
    message: str | None = None


def _status(d: Draft) -> str:
    to_answer = len(d.questions)
    to_confirm = sum(1 for l in d.lines if l.status == "check")
    if d.ready:
        return "ready"
    return ", ".join(p for p in [to_answer and f"{to_answer} to answer", to_confirm and f"{to_confirm} to confirm"] if p) or "needs a look"


def turn(db: Session, extractor: Extractor | None, text: str, kind_hint: str | None, active: Draft | None) -> TurnResult:
    """One message. With text, ask the model what it holds; with none, just re-check the open card."""
    text = text.strip()
    if not text:
        if active is None:
            return TurnResult(drafts=[])
        settle(db, active, kind_hint)
        return TurnResult(drafts=[active], focus_key=active.key)

    assert extractor is not None
    if active is not None:
        settle(db, active, kind_hint)
    catalogue, _ = build_catalogue(db)
    card = None
    if active is not None:
        card = OpenCard(key=active.key, name=active.subject.name, lines=[
            PriorLine(key=l.key, heard=l.heard, item_id=l.item_id, quantity=l.quantity, unit=l.unit) for l in active.lines])
    extraction = extractor.extract(text, kind_hint, catalogue, card)

    touched: list[Draft] = []
    new: list[Draft] = []
    for recipe in extraction.recipes:
        if active is not None and recipe.key == active.key and active not in touched:
            _merge(active, recipe)
            touched.append(active)
        else:
            new.append(_new_card(recipe))
    for d in [*touched, *new]:
        settle(db, d, kind_hint)

    drafts = [*touched, *new]
    if not drafts:
        return TurnResult(drafts=[], message="I couldn't find a recipe in that. Try writing the dish name and its ingredients.")
    name = lambda d: d.subject.name or "Untitled recipe"
    if touched and not new:
        message = f"Updated {name(active)} ({_status(active)})."
    elif len(new) == 1 and not touched:
        message = f"Started {name(new[0])} ({_status(new[0])})."
    else:
        message = f"Added {len(new)} recipes: " + "; ".join(f"{name(d)} ({_status(d)})" for d in new) + "."
    return TurnResult(drafts=drafts, focus_key=(new[0] if new else active).key, message=message)
