"""Pure dish-costing math. No I/O, no DB."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from app.core import settings_store
from app.models.costing_models import OVERHEAD_KINDS
from app.utils.units import IncompatibleUnitError, normalize, to_item_unit

MONEY = Decimal("0.01")
PERCENT = Decimal("0.01")
# Menu prices end in 0 (₹230, ₹280), so a suggested price rounds up to the next ₹10.
PRICE_STEP = Decimal("10")

# Why a line has no cost, in the order the screen should name them.
REASON_RETIRED = "retired"
REASON_PACK_SIZE = "needs_pack_size"
REASON_UNIT = "unknown_unit"
REASON_NO_PRICE = "no_price"


def money(value) -> Decimal:
    return Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def pct(value) -> Decimal:
    return Decimal(value).quantize(PERCENT, rounding=ROUND_HALF_UP)


def menu_price(value) -> Decimal:
    """Round a price up to the next ₹10, the way the menu is priced."""
    return (Decimal(value) / PRICE_STEP).quantize(Decimal("1"), rounding=ROUND_CEILING) * PRICE_STEP


@dataclass
class IngredientInput:
    item_id: int
    name: str
    quantity: Decimal
    unit: str
    stock_unit: str
    cost_per_unit: Decimal | None
    is_active: bool = True
    # "1 bottle holds 700 ml": bridges a recipe unit to a stock unit in
    # another family. Yes/no items can't take one.
    pack_size: Decimal | None = None
    pack_unit: str | None = None
    is_presence: bool = False
    # Where the price came from ("purchase" or "typed") and, for a purchase, when.
    price_source: str | None = None
    price_as_of: datetime | None = None
    # A kitchen-made item with an unpriced ingredient: its price is only partial,
    # so the line reads as a gap rather than a cheap price.
    incomplete: bool = False
    # MRP per stock unit, for the discount only; never part of the cost.
    mrp_per_unit: Decimal | None = None


@dataclass
class OverheadInput:
    mode: str
    value: Decimal
    inherited: bool


@dataclass
class IngredientLine:
    item_id: int
    name: str
    quantity: Decimal
    unit: str
    stock_unit: str
    unit_price: Decimal
    line_cost: Decimal
    share_percent: Decimal | None
    price_missing: bool
    is_active: bool
    unit_error: bool = False
    # The recipe unit is fine but doesn't reach the stock unit: asking for the
    # item's pack size ("1 bottle = ? ml") would let this line be costed.
    needs_pack_size: bool = False
    price_source: str | None = None
    price_as_of: datetime | None = None
    # None when the line is costed; otherwise the one reason to show for it.
    reason: str | None = None
    # A yes/no item: shown on the recipe, covered by overheads, never a gap.
    is_presence: bool = False
    # The price per stock unit unrounded (unit_price is to the paisa), for "₹145 / kg".
    exact_unit_price: Decimal | None = None
    # What this line would cost at MRP; None when the item has no MRP or the line isn't costed.
    mrp_cost: Decimal | None = None


@dataclass
class OverheadLine:
    kind: str
    mode: str
    value: Decimal
    amount: Decimal
    percent: Decimal | None
    inherited: bool


@dataclass
class CostBreakdown:
    ingredients: list[IngredientLine]
    overheads: list[OverheadLine]
    raw_material_cost: Decimal
    overhead_cost: Decimal
    total_cost: Decimal
    yield_units: Decimal
    raw_cost_per_unit: Decimal
    cost_per_unit: Decimal
    selling_price: Decimal | None
    margin_amount: Decimal | None
    margin_percent: Decimal | None
    food_cost_percent: Decimal | None
    target_margin_percent: Decimal | None
    suggested_price: Decimal | None
    is_complete: bool = True
    warnings: list[str] = field(default_factory=list)
    # The discount against MRP, over the lines that have one: their cost at MRP and what they actually cost.
    mrp_cost: Decimal | None = None
    mrp_actual_cost: Decimal | None = None


def _known_unit(unit: str) -> bool:
    try:
        normalize(unit)
        return True
    except IncompatibleUnitError:
        return False


def compute(
    ingredients: list[IngredientInput],
    overheads: dict[str, OverheadInput],
    yield_units,
    selling_price=None,
    target_margin_percent=None,
) -> CostBreakdown:
    if Decimal(yield_units) <= 0:
        raise ValueError("Yield must be greater than zero")

    warnings: list[str] = []
    lines: list[IngredientLine] = []
    raw = Decimal("0")

    for ing in ingredients:
        if ing.is_presence:
            # Coriander, salt, garnish: answered yes/no, never priced. They are
            # covered by the overheads, so they are neither a cost nor a gap.
            lines.append(IngredientLine(
                item_id=ing.item_id, name=ing.name, quantity=Decimal(ing.quantity), unit=ing.unit,
                stock_unit=ing.stock_unit, unit_price=Decimal("0.00"), line_cost=Decimal("0.00"),
                share_percent=None, price_missing=False, is_active=ing.is_active,
                reason=None if ing.is_active else REASON_RETIRED, is_presence=True,
            ))
            if not ing.is_active:
                warnings.append(f"{ing.name} is no longer an active inventory item")
            continue

        # A price of 0 is not a real price: many items were created with 0.00
        # as a placeholder, so treat it the same as no price at all.
        price_missing = ing.incomplete or ing.cost_per_unit is None or Decimal(ing.cost_per_unit) <= 0
        price = Decimal("0") if price_missing else Decimal(ing.cost_per_unit)

        # One bad unit costs its own line at 0 instead of failing the whole dish.
        unit_error = needs_pack_size = False
        try:
            qty_in_stock_unit = to_item_unit(ing.quantity, ing.unit, ing.stock_unit, ing.pack_size, ing.pack_unit)
        except IncompatibleUnitError as e:
            unit_error = True
            qty_in_stock_unit = Decimal("0")
            # Yes/no items never get here, so a known recipe unit means a pack size would fix it.
            needs_pack_size = _known_unit(ing.unit)
            if needs_pack_size:
                warnings.append(
                    f"{ing.name}: set its pack size (1 {ing.stock_unit} = how many {ing.unit}?) - counted as 0"
                )
            else:
                warnings.append(f"{ing.name}: {e} - counted as 0")

        line_cost = money(qty_in_stock_unit * price)
        raw += line_cost

        if price_missing:
            if ing.incomplete:
                warnings.append(f"{ing.name} has ingredients with no price - counted as 0")
            else:
                warnings.append(f"No price on record for {ing.name} - counted as 0")
        if not ing.is_active:
            warnings.append(f"{ing.name} is no longer an active inventory item")

        if not ing.is_active:
            reason = REASON_RETIRED
        elif needs_pack_size:
            reason = REASON_PACK_SIZE
        elif unit_error:
            reason = REASON_UNIT
        elif price_missing:
            reason = REASON_NO_PRICE
        else:
            reason = None

        lines.append(
            IngredientLine(
                item_id=ing.item_id,
                name=ing.name,
                quantity=Decimal(ing.quantity),
                unit=ing.unit,
                stock_unit=ing.stock_unit,
                unit_price=money(price),
                line_cost=line_cost,
                share_percent=None,
                price_missing=price_missing,
                is_active=ing.is_active,
                unit_error=unit_error,
                needs_pack_size=needs_pack_size,
                price_source=ing.price_source if ing.incomplete or not price_missing else None,
                price_as_of=None if price_missing else ing.price_as_of,
                reason=reason,
                exact_unit_price=None if price_missing else price,
                mrp_cost=money(qty_in_stock_unit * Decimal(ing.mrp_per_unit)) if reason is None and ing.mrp_per_unit else None,
            )
        )

    for line in lines:
        line.share_percent = pct(line.line_cost / raw * 100) if raw > 0 else None

    overhead_lines: list[OverheadLine] = []
    overhead_cost = Decimal("0")
    for kind in OVERHEAD_KINDS:
        # cfg = overheads[kind]
        cfg = overheads.get(kind)
        if cfg is None: 
            raise ValueError(f"Missing overhead configuration for {kind}.")
            
        if cfg.mode == "percent":
            amount = money(raw * Decimal(cfg.value) / 100)
            percent = pct(cfg.value)
        elif cfg.mode in ("amount", "each"):
            amount = money(Decimal(cfg.value) * (Decimal(yield_units) if cfg.mode == "each" else 1))
            percent = pct(amount / raw * 100) if raw > 0 else None
        else:
            raise ValueError(f"Unknown overhead mode: {cfg.mode!r}")
        overhead_cost += amount
        overhead_lines.append(
            OverheadLine(
                kind=kind,
                mode=cfg.mode,
                value=Decimal(cfg.value),
                amount=amount,
                percent=percent,
                inherited=cfg.inherited,
            )
        )

    total_cost = raw + overhead_cost
    units = Decimal(yield_units)
    cost_per_unit = money(total_cost / units)
    raw_cost_per_unit = money(raw / units)

    margin_amount = margin_percent = food_cost_percent = None
    sp = None
    if selling_price is not None and Decimal(selling_price) > 0:
        sp = Decimal(selling_price)
        margin_amount = money(sp - cost_per_unit)
        margin_percent = pct((sp - cost_per_unit) / sp * 100)
        food_cost_percent = pct(raw_cost_per_unit / sp * 100)
        if margin_amount < 0:
            warnings.append("Selling price is below cost")

    is_complete = not any(line.reason for line in lines)
    with_mrp = [line for line in lines if line.mrp_cost is not None]

    suggested_price = None
    target = None
    if target_margin_percent is not None:
        target = Decimal(target_margin_percent)
        if target >= 100:
            raise ValueError("Target margin must be below 100%")
        # A price from a cost with gaps would be too low, so offer none until
        # every line is costed; a dish that costs nothing has no price to suggest.
        if is_complete and cost_per_unit > 0:
            suggested_price = menu_price(cost_per_unit / (1 - target / 100))

    return CostBreakdown(
        ingredients=lines,
        overheads=overhead_lines,
        raw_material_cost=money(raw),
        overhead_cost=money(overhead_cost),
        total_cost=money(total_cost),
        yield_units=units,
        raw_cost_per_unit=raw_cost_per_unit,
        cost_per_unit=cost_per_unit,
        selling_price=sp,
        margin_amount=margin_amount,
        margin_percent=margin_percent,
        food_cost_percent=food_cost_percent,
        target_margin_percent=target,
        suggested_price=suggested_price,
        is_complete=is_complete,
        warnings=warnings,
        mrp_cost=sum((l.mrp_cost for l in with_mrp), Decimal("0")) if with_mrp else None,
        mrp_actual_cost=sum((l.line_cost for l in with_mrp), Decimal("0")) if with_mrp else None,
    )


def resolve_overheads(costing=None) -> dict[str, OverheadInput]:
    resolved: dict[str, OverheadInput] = {}
    for kind in OVERHEAD_KINDS:
        mode = getattr(costing, f"{kind}_mode", None) if costing else None
        value = getattr(costing, f"{kind}_value", None) if costing else None

        if mode is None or value is None:
            mode = settings_store.get(f"costing.{kind}.mode", "percent")
            value = Decimal(settings_store.get(f"costing.{kind}.value", "0"))
            inherited = True
        else:
            value = Decimal(value)
            inherited = False

        resolved[kind] = OverheadInput(mode=mode, value=value, inherited=inherited)
    return resolved


def resolve_target_margin(costing=None) -> Decimal:
    if costing is not None and costing.target_margin_percent is not None:
        return Decimal(costing.target_margin_percent)
    return Decimal(settings_store.get("costing.target_margin_percent", "65"))
