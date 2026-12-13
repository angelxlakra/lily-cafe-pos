"""Strict unit conversion for recipe quantities."""

from decimal import Decimal


class IncompatibleUnitError(ValueError):
    """Raised when a unit is unknown or from a different family."""


_UNITS: dict[str, tuple[str, Decimal]] = {
    "g": ("mass", Decimal("1")),
    "kg": ("mass", Decimal("1000")),
    "ml": ("volume", Decimal("1")),
    "l": ("volume", Decimal("1000")),
    "pcs": ("count", Decimal("1")),
}

_ALIASES = {
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "kgs": "kg",
    "kilo": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "mls": "ml",
    "millilitre": "ml",
    "milliliter": "ml",
    "lt": "l",
    "ltr": "l",
    "litre": "l",
    "liter": "l",
    "litres": "l",
    "pc": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "no": "pcs",
    "nos": "pcs",
}

SUPPORTED_UNITS = tuple(_UNITS)


def normalize(unit: str) -> str:
    key = (unit or "").strip().lower()
    key = _ALIASES.get(key, key)
    if key not in _UNITS:
        raise IncompatibleUnitError(f"Unknown unit: {unit!r}")
    return key


def family(unit: str) -> str:
    return _UNITS[normalize(unit)][0]


def is_measure(unit: str) -> bool:
    """g, kg, ml, l: a quantity of stuff, as opposed to a count of things."""
    try:
        return family(unit) in ("mass", "volume")
    except IncompatibleUnitError:
        return False


def compatible(from_unit: str, to_unit: str) -> bool:
    try:
        return family(from_unit) == family(to_unit)
    except IncompatibleUnitError:
        return False


def convert(quantity, from_unit: str, to_unit: str) -> Decimal:
    src, dst = normalize(from_unit), normalize(to_unit)
    src_family, src_factor = _UNITS[src]
    dst_family, dst_factor = _UNITS[dst]
    if src_family != dst_family:
        raise IncompatibleUnitError(
            f"Cannot convert {from_unit} to {to_unit} ({src_family} vs {dst_family})"
        )
    return Decimal(quantity) * src_factor / dst_factor


def to_item_unit(quantity, unit: str, item_unit: str, pack_size=None, pack_unit: str | None = None) -> Decimal:
    """A recipe quantity in the item's own unit.

    Same-family units convert directly (g -> kg). Otherwise the item's pack
    size bridges: 30 ml of a sauce counted in bottles, with 1 bottle = 700 ml,
    is 30/700 of a bottle. Raises IncompatibleUnitError when neither works.
    """
    # The item's own unit always works, even one the converter doesn't know:
    # 1 packet of noodles counted in packets is 1 packet.
    if (unit or "").strip().lower() == (item_unit or "").strip().lower():
        return Decimal(quantity)
    try:
        return convert(quantity, unit, item_unit)
    except IncompatibleUnitError:
        if not (pack_size and pack_unit and compatible(unit, pack_unit)):
            raise
    return convert(quantity, unit, pack_unit) / Decimal(pack_size)


def pack_rate(amount, pack_quantity, pack_unit, item_unit: str, pack_size=None, bridge_unit: str | None = None) -> Decimal | None:
    """A typed price ("₹58 / 400 g") per the item's own unit, at full precision.

    None when the pack can't be read in the item's unit (a g price on a pcs
    item with no pack size). Never rounded: ₹99 / 7 g × 700 g is ₹9,900.00.
    """
    if amount is None or not pack_quantity or not pack_unit:
        return None
    try:
        quantity = to_item_unit(pack_quantity, pack_unit, item_unit, pack_size, bridge_unit)
    except IncompatibleUnitError:
        return None
    return Decimal(amount) / quantity if quantity > 0 else None
