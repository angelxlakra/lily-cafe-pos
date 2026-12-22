"""Seed Mary's Kitchen's inventory from its stock list (Notes, 2026-12-21).

Each item that Lily also stocks is linked to Lily's item (source_item_id) and takes its unit,
count mode, pack size and category, so a Lily -> Mary's transfer adds to it instead of creating a
second copy. Items Lily doesn't stock are created unlinked. Quantities are the list's counts,
converted to the item's unit; items the list gave no number for start at 0.

Safe to run twice: an item Mary's already has (same name, or already linked to that Lily item)
is skipped. Writes nothing with --dry-run.

    uv run python -m scripts.seed_marys_inventory --dry-run
    uv run python -m scripts.seed_marys_inventory
On Fly:  fly ssh console -a lily-cafe-pos -C "python -m scripts.seed_marys_inventory --dry-run"
"""
import sys
from decimal import Decimal

from app.db.session import SessionLocal
from app.models import models, costing_models, batch_models, branch_models  # noqa: F401 - resolve relationships
from app.utils.units import IncompatibleUnitError, to_item_unit
from app.models.inventory_models import InventoryCategory, InventoryItem, InventoryTransaction, TransactionType

# (Mary's name, Lily item to link or None, quantity, fallback (category, unit, count_mode) if unlinked)
DRY, HK, VEG, CHK, BEV, PACK = "DRY GROCERY", "HOUSE KEEPING", "VEGETABLES", "CHICKEN & SAUCES", "BEVERAGES", "PACKAGING"
PCS = "pcs"
YN = (CHK, "yes/no", "presence")

ITEMS = [
    # DRY GROCERY KITCHEN
    ("Black pepper powder", "BLACK PAPPER POWDER", 0, None),
    ("Tez patta", "TEZ PATTA", 0, None),
    ("Ramen noodles", "RAMEN NOODLES", "3 pcs", None),
    ("Milk", "MILK", "3 pcs", None),
    ("Oreo", "OREO", 0, None),
    ("Vanilla ice cream", "VANILLA ICE CREAM.", 0, None),
    ("Chocolate ice cream", "CHOCOLATE ICE CREAM", 0, None),
    ("Chocolate syrup", "CHOCOLATE SYRUPS", 0, None),
    ("Chowmin", None, 0, (DRY, PCS, "number")),
    ("Caramel syrup", "CAREMAL SYRUPS", 0, None),
    ("Handwash", "HANDWASH LIQUID", 0, None),
    ("Scotch bright", "DISHWASH SCRUB", 0, None),
    ("White phenol", "PHENYL", 0, None),
    ("Sweeper (pocha)", None, 0, (HK, PCS, "number")),
    ("Nariyal jhadu", None, 0, (HK, PCS, "number")),
    ("Surf", "SURF", 0, None),
    ("Til", "SAFED TIL", 0, None),
    ("Kashmiri laal mirch", None, 0, (DRY, PCS, "number")),
    ("Sponge wipe", None, 0, (HK, PCS, "number")),
    ("Iron wool", "IRON WOOL", 0, None),
    ("Arrarot", "ARRAROT", 0, None),
    ("MSG", "MSG", 0, None),
    ("Gota golki", "GOTA GOLKI", 0, None),
    ("Refined oil tin/pack", "REFINED OIL (TIN)", 0, None),
    ("Moongfali", None, 0, (DRY, PCS, "number")),
    ("Honey", "HONEY", 0, None),
    ("Dishwash liquid", "DISHWASH LIQUID", 0, None),
    ("Dishwash bar", "DISHWASH BAR", 0, None),
    ("Garbage bag", None, 0, (HK, PCS, "number")),  # Lily splits XL / L / M
    ("Salt", "SALT", 0, None),
    ("Eggs", "EGGS", 0, None),
    # RAW MATERIAL
    ("Wings", "WINGS", 0, None),
    ("Nuggets", "NUGGETS", 0, None),
    ("Nuggets meat", None, 0, (CHK, "kg", "number")),
    ("Chest boneless", "CHEST BONELESS", 0, None),
    # VEGETABLES
    ("Pyaj", "PYAJ", "1 kg", None),
    ("Tomato", "TOMATO", 0, None),
    ("Gajar", "GAJAR", "180 g", None),
    ("Shimla mirch", "SHIMLA", "270 g", None),
    ("Cabbage", "CABBAGE", 0, None),
    ("Adrak", "ADRAK", "200 g", None),
    ("Gota lehsun", "LAHSUN", "260 g", None),
    ("Mushroom", "MUSHROOM", 0, None),  # list says "1 box"; Lily counts mushroom in g
    ("Peeled garlic", "PEALED GARLIC", "570 g", None),
    ("Pyaj saag", "PYAJ SAAG", "290 g", None),
    ("Dhaniya patta", "DHANIYA", "160 g", None),
    ("Kheera", "KHEERA", "700 g", None),
    ("Green chilli", "GREEN CHILLI", "200 g", None),
    ("Sweet corn", None, 0, (VEG, "g", "number")),
    # PACKAGING
    ("Paper plate", "PAPER PLATES (MK)", 0, None),
    ("Tissue", "TISSUE PAPER", 0, None),
    ("25 ml", "25 ml", 0, None),
    ("100 ml", "100 ml", 0, None),
    ("250 ml", "250 ml", 0, None),
    ("500 ml", "500 ml", 0, None),
    ("750 ml", "750 ml", 0, None),
    ("Carry bag", None, 0, (PACK, PCS, "number")),
    ("Brown envelope", None, 0, (PACK, PCS, "number")),
    ("Wooden spoon", "WOODEN SPOON", 0, None),
    ("Wooden fork", "WOODEN FORK", 0, None),
    ("Paper straw", "STRAW", 0, None),
    # ESSENTIALS
    ("Water jar", None, 0, (HK, PCS, "number")),
    ("Gas cylinder", "GAS CYLINDER", "1 pcs", None),  # "2 empty out of 3"
    ("Cold drink", "COLD DRINKS", 0, None),
    # SAUCES / CHUTNEY / MIX
    ("Fry mix", "FRY MIX", 0, None),
    ("Keema garam masala", None, 0, YN),
    ("Kimchi", None, 0, YN),
    ("Keema chilli oil", "KEEMA CHILLI OIL", 0, None),
    ("Chicken chilli sauce", None, 0, YN),
    ("Maggie masala", None, 0, YN),
    ("Til chutney", "TIL CHUTNEY", 0, None),
    ("Dragon sauce", "DRAGON SAUCE", 0, None),
    ("Korean sauce", "KOREAN SAUCE", 0, None),
    ("Mustard marinate sauce", "MASTURD MARINATION", 0, None),
    ("Hot sauce", "HOT SAUCE", 0, None),
    ("Brownie", "BROWNIE", 0, None),
]


def norm(name: str) -> str:
    return " ".join(name.upper().split())


def seed(dry_run: bool) -> None:
    lily_db, mk_db = SessionLocal(), SessionLocal()
    mk_db.info["branch"] = "mk"  # filters Mary's reads and stamps Mary's inserts
    try:
        lily = {norm(i.name): i for i in lily_db.query(InventoryItem).filter(InventoryItem.is_active.is_(True))}
        cats = {c.name: c.id for c in lily_db.query(InventoryCategory)}
        have = mk_db.query(InventoryItem).all()
        have_names = {norm(i.name) for i in have}
        have_links = {i.source_item_id for i in have if i.source_item_id}

        added = skipped = 0
        for order, (name, lily_name, qty, fallback) in enumerate(ITEMS):
            src = lily.get(norm(lily_name)) if lily_name else None
            if lily_name and src is None:
                print(f"  ! Lily has no '{lily_name}'; '{name}' made unlinked as pcs")
                fallback = fallback or (DRY, PCS, "number")
            if norm(name) in have_names or (src and src.id in have_links):
                skipped += 1
                continue
            if src:
                fields = dict(unit=src.unit, count_mode=src.count_mode, pack_size=src.pack_size,
                              pack_unit=src.pack_unit, category_id=src.category_id, brand=src.brand,
                              source_item_id=src.id)
            else:
                cat, unit, mode = fallback
                fields = dict(unit=unit, count_mode=mode, category_id=cats.get(cat))
            # count_mode first so the presence clamp sees it when the quantity lands
            item = InventoryItem(name=name, branch="mk", sort_order=order, min_threshold=0, **fields)
            # The list's amount ("290 g") in the item's own unit, which may be kg or g.
            amount = Decimal(0)
            if qty:
                n, u = qty.split()
                try:
                    amount = to_item_unit(Decimal(n), u, fields["unit"], fields.get("pack_size"), fields.get("pack_unit"))
                except IncompatibleUnitError:
                    print(f"  ! '{name}': list says {qty} but the item counts in {fields['unit']}; starts at 0")
            item.current_quantity = amount
            qty = f"{amount.normalize():f}"
            if item.current_quantity:
                item.transactions.append(InventoryTransaction(
                    transaction_type=TransactionType.ADJUSTMENT.value, quantity=item.current_quantity,
                    previous_quantity=0, new_quantity=item.current_quantity,
                    notes="Opening stock from Mary's stock list", recorded_by="seed"))
            mk_db.add(item)
            added += 1
            print(f"  + {name}: {qty} {fields['unit']}" + (f"  (linked to Lily #{src.id} {src.name})" if src else ""))

        if dry_run:
            mk_db.rollback()
            print(f"Dry run: would add {added}, skip {skipped} already at Mary's.")
        else:
            mk_db.commit()
            print(f"Added {added} Mary's items, skipped {skipped} already there.")
    finally:
        lily_db.close()
        mk_db.close()


if __name__ == "__main__":
    seed("--dry-run" in sys.argv)
