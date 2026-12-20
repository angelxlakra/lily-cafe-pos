"""The one place the model is called for recipes.

Strict structured output, like app.ask.llm: a malformed answer is a rejected
request, never a wrong recipe. The model sees the active inventory catalogue so it
can map pyaaz to Onion; it never produces money, conversions or new ids.
"""

from typing import Literal, Protocol

from openai import OpenAI
from pydantic import BaseModel

from app.core.config import settings


class ExtractedLine(BaseModel):
    key: str | None          # the draft line's key when the owner is changing it, else null
    heard: str               # her words for this ingredient, as written
    name_as_said: str        # the ingredient's name as written, WITHOUT any brand
    brand_as_said: str | None  # the brand she named (Amul, Ganesh), else null
    item_id: int | None      # a catalogue id, or null if unsure / nothing fits
    alternatives: list[int]  # other catalogue ids that could also be meant
    quantity: float | None
    unit_as_said: str | None


class ExtractedRecipe(BaseModel):
    key: str | None          # the open card's key when this is about that card, else null (a new recipe)
    name: str | None         # her name for the dish or made item
    kind: Literal["dish", "made", "unknown"]
    batch_makes: float | None
    batch_unit_as_said: str | None
    lines: list[ExtractedLine]
    # Things she said that this feature doesn't set (labour, menu price): echoed back, never dropped silently.
    ignored: list[str]


class Extraction(BaseModel):
    # One entry per separate recipe in the message. Never fold two dishes into one.
    recipes: list[ExtractedRecipe]


class PriorLine(BaseModel):
    key: str
    heard: str
    item_id: int | None
    quantity: float | None
    unit: str | None


class OpenCard(BaseModel):
    """The recipe card she has open, so a follow-up can change it."""
    key: str
    name: str | None
    lines: list[PriorLine]


class Extractor(Protocol):
    def extract(self, text: str, kind_hint: str | None, catalogue: str, card: "OpenCard | None") -> Extraction: ...


_RULES = """You turn a cafe owner's recipe, typed or dictated in Hindi, Hinglish or English, into ingredient lines. You never answer questions or invent anything.

Match each ingredient to an item id from the catalogue below (id | name | brand | unit | kind). Use catalogue ids only.
- If two or more catalogue items fit equally (same name, different brand), set item_id=null and put the ids in alternatives.
- If you pick one item but another could also be meant, set item_id and list the others in alternatives.
- If nothing fits, item_id=null and alternatives=[]. Never force a match.
- A MORE specific name is not the plain item: "brown sugar", "powdered sugar", "kashmiri chilli powder" are different from "sugar" or "chilli powder". Only match such a variety to a catalogue item that is that variety. If the catalogue has just the plain item, set item_id=null and put the plain item's id in alternatives.
- The opposite is fine: a LESS specific word with exactly one catalogue item under it ("chicken" and only "Chicken boneless" exists, "haldi" and "Turmeric powder") is matched normally. If several items could be meant ("chilli" with red powder, green chilli and chilli oil), item_id=null with all of them in alternatives.
- Brand: put a brand she names ("Amul butter", "Ganesh maida") in brand_as_said and keep it out of name_as_said ("butter", "maida"). Matching is by the name; a catalogue item with a brand column is the same item whatever brand she says, so still return it, and the brand is checked afterwards.
quantity is a number: dedh=1.5, sawa=1.25, dhai=2.5, aadha=0.5, paav=250 g. If she corrects herself ("200 nahi 250") the last number wins.
If there is no single amount (a range like 2-3, "swaad anusaar", "thoda") quantity=null.
unit_as_said: the unit exactly as she said it, in a short normal form (g, kg, ml, l, pcs, chammach, tsp, tbsp, cup, katori, pinch...). Never convert units.
kind per recipe: "dish" for something sold on the menu, "made" for something the kitchen makes to use in other recipes (a sauce, a masala), "unknown" if not said. name is her name for it.
batch_makes is how much one batch makes if said (portions, pieces, or an amount like 120 g with batch_unit_as_said).
recipes: one entry for EACH separate recipe in the message, in order. A message about Chicken Bao, then Masala chai, then Aloo paratha has three entries, each with only its own ingredients. Never merge two dishes into one.
One line per ingredient. Water and anything not in the catalogue still get a line (item_id=null). Anything she says about labour, packaging, price or margin goes in ignored, as a short phrase.
When a card is open, a message that changes it (fix an amount, add or remove an ingredient) is one recipe with that card's key and the whole updated list of lines: keep each line's key, use key=null for new lines, omit a line only if she asked to remove it. A message that describes another dish is a new recipe with key=null, and must not touch the open card."""


def build_system_prompt(catalogue: str) -> str:
    # Stable between inventory changes, so the provider's prompt cache serves it.
    return f"{_RULES}\n\nCatalogue:\n{catalogue}"


def build_user_message(text: str, kind_hint: str | None, card: OpenCard | None) -> str:
    parts = []
    if kind_hint:
        parts.append(f"A new recipe is for: {'a dish we sell' if kind_hint == 'dish' else 'something the kitchen makes for other recipes'}")
    if card:
        parts.append(f"Open card key={card.key} name={card.name or '(not named)'}; its lines (key | heard | item_id | quantity unit):")
        parts += [f"{p.key} | {p.heard} | {p.item_id} | {p.quantity} {p.unit or ''}".rstrip() for p in card.lines]
    parts.append(f"Message: {text}")
    return "\n".join(parts)


class OpenAIExtractor:
    def __init__(self, client: OpenAI | None = None, model: str | None = None):
        self._client = client or OpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = model or settings.RECIPE_MODEL

    def extract(self, text, kind_hint, catalogue, card):
        completion = self._client.chat.completions.parse(
            model=self._model,
            messages=[
                {"role": "system", "content": build_system_prompt(catalogue)},
                {"role": "user", "content": build_user_message(text, kind_hint, card)},
            ],
            response_format=Extraction,
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("The model returned no recipe")
        return parsed
