import json
from datetime import date, timedelta
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import case, func, desc, or_
from decimal import ROUND_HALF_UP, Decimal

from app.db.session import branch_of, get_db
from app.models.inventory_models import (
    CountLineStatus,
    InventoryCategory,
    InventoryCount,
    InventoryCountLine,
    InventoryItem,
    InventoryTransaction,
    TransactionType,
    Vendor,
    presence_quantity,
)
from app.models.purchase_edit_models import PurchaseEditLog
from app.core.business_day import (
    count_night, night_utc_bounds, utcnow,
)
from app.schemas import inventory_schemas
from app.core import settings_store
from app.api.deps import get_current_user, get_current_owner
from app.schemas import TokenData, UserRole
from app.utils.email_sender import send_inventory_report
from app.utils.units import IncompatibleUnitError, compatible, convert, family, is_measure, normalize
from app.api.v1.endpoints import costing as costing_endpoints
from app.api.v1.endpoints.batches import batch_out
from app.utils import price_history, pricing, usage

router = APIRouter()

def _typed_price_moved(db: Session, user: TokenData, *items: InventoryItem, why: str = "price edited"):
    price_history.record(db, "typed_price", user.username, ", ".join(i.name for i in items)[:200] + f": {why}")

# Access model for inventory:
#   - Reads and day-to-day stock movements (purchases, usage, counts) are
#     part of running the day, so any signed-in staff member can do them.
#   - Categories and items are master data — they carry cost prices and
#     reorder levels and shape every future report — so, like the menu,
#     only the owner login may create, change or remove them.
# _READ and _STAFF are the same check today (any signed-in user); they're named apart
# so a read-only role, if one is ever added, only needs _STAFF tightened.
_READ = Depends(get_current_user)
_STAFF = Depends(get_current_user)
_OWNER = Depends(get_current_owner)

# ============================================================================
# Categories
# ============================================================================

@router.get("/categories", response_model=List[inventory_schemas.InventoryCategory])
def get_categories(db: Session = Depends(get_db), current_user: TokenData = _READ):
    """Get all inventory categories, in count order."""
    return db.query(InventoryCategory).order_by(InventoryCategory.sort_order, InventoryCategory.id).all()


def _next_sort_order(db: Session, model) -> int:
    """Place new rows after everything the owner has already arranged."""
    return (db.query(func.max(model.sort_order)).scalar() or 0) + 1


def _apply_sort_order(db: Session, model, ids: List[int]) -> None:
    rows = {row.id: row for row in db.query(model).filter(model.id.in_(ids)).all()}
    missing = set(ids) - rows.keys()
    if missing:
        raise HTTPException(status_code=404, detail=f"Unknown ids: {sorted(missing)}")
    for position, row_id in enumerate(ids, start=1):
        rows[row_id].sort_order = position
    db.commit()


@router.put("/categories/order", status_code=status.HTTP_204_NO_CONTENT)
def reorder_categories(
    order: inventory_schemas.SortOrderUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Set the order categories appear in during the nightly count. Owner only."""
    _apply_sort_order(db, InventoryCategory, order.ids)

@router.post("/categories", response_model=inventory_schemas.InventoryCategory, status_code=status.HTTP_201_CREATED)
def create_category(
    category: inventory_schemas.InventoryCategoryCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Create a new inventory category. Owner login only."""
    from datetime import datetime

    db_category = db.query(InventoryCategory).filter(InventoryCategory.name == category.name).first()
    if db_category:
        raise HTTPException(status_code=400, detail="Category name already exists")

    now = datetime.now()
    new_category = InventoryCategory(
        name=category.name,
        sort_order=_next_sort_order(db, InventoryCategory),
        created_at=now,
        updated_at=now
    )
    db.add(new_category)
    db.commit()
    db.refresh(new_category)
    return new_category

@router.patch("/categories/{category_id}", response_model=inventory_schemas.InventoryCategory)
def update_category(
    category_id: int,
    category_update: inventory_schemas.InventoryCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Update an inventory category."""
    db_category = db.query(InventoryCategory).filter(InventoryCategory.id == category_id).first()
    if not db_category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    if category_update.name:
        existing = db.query(InventoryCategory).filter(InventoryCategory.name == category_update.name).first()
        if existing and existing.id != category_id:
            raise HTTPException(status_code=400, detail="Category name already exists")
        db_category.name = category_update.name
    
    db.commit()
    db.refresh(db_category)
    return db_category

@router.delete("/categories/{category_id}")
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Delete an inventory category."""
    db_category = db.query(InventoryCategory).filter(InventoryCategory.id == category_id).first()
    if not db_category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    # Check if category has items
    if db_category.items:
        raise HTTPException(status_code=400, detail="Cannot delete category containing items")
    
    db.delete(db_category)
    db.commit()
    return {"message": "Category deleted successfully"}

# ============================================================================
# Items
# ============================================================================

@router.get("/items", response_model=dict)
def get_items(
    category_id: Optional[int] = None,
    is_active: bool = True,
    low_stock: bool = False,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: TokenData = _READ
):
    """Get all inventory items with filtering."""
    query = db.query(InventoryItem).options(selectinload(InventoryItem.recipe))
    
    if is_active:
        query = query.filter(InventoryItem.is_active == True)
    
    if category_id:
        query = query.filter(InventoryItem.category_id == category_id)
    
    if search:
        query = query.filter(InventoryItem.name.ilike(f"%{search}%"))
        
    items = query.order_by(InventoryItem.sort_order, InventoryItem.id).all()
    
    # Filter low stock in python since it's a property
    if low_stock:
        items = [item for item in items if item.is_low_stock]
        
    prices = pricing.resolve_many(db, items)
    # One grouped query for the whole list: the latest night each item was actually counted.
    last_counted = dict(
        db.query(InventoryCountLine.item_id, func.max(InventoryCount.business_date))
        .join(InventoryCount, InventoryCount.id == InventoryCountLine.count_id)
        .filter(InventoryCountLine.status != CountLineStatus.SKIPPED.value)
        .group_by(InventoryCountLine.item_id).all()
    )
    result_items = []
    low_stock_count = 0
    for item in items:
        result_items.append(_item_dict(item, prices[item.id], last_counted=last_counted.get(item.id)))
        if item.is_low_stock:
            low_stock_count += 1

    return {
        "items": result_items,
        "total": len(result_items),
        "low_stock_count": low_stock_count
    }

@router.get("/items/low-stock", response_model=dict)
def get_low_stock_items(db: Session = Depends(get_db), current_user: TokenData = _READ):
    """Get all low stock items sorted by urgency."""
    items = db.query(InventoryItem).filter(InventoryItem.is_active == True).all()
    low_stock_items = []
    
    for item in items:
        if item.is_low_stock:
            percentage = 0
            if item.min_threshold > 0:
                percentage = (item.current_quantity / item.min_threshold) * 100
            
            item_model = inventory_schemas.LowStockItem.model_validate(item, from_attributes=True)
            item_dict = item_model.model_dump()
            if item.category:
                item_dict['category_name'] = item.category.name
            item_dict['percentage_remaining'] = percentage
            low_stock_items.append(item_dict)
            
    # Sort by percentage remaining (ascending)
    low_stock_items.sort(key=lambda x: x['percentage_remaining'])
    
    return {
        "low_stock_items": low_stock_items,
        "count": len(low_stock_items)
    }

@router.put("/items/order", status_code=status.HTTP_204_NO_CONTENT)
def reorder_items(
    order: inventory_schemas.SortOrderUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Set the order items appear in within their category. Owner only."""
    _apply_sort_order(db, InventoryItem, order.ids)

def _item_dict(item: InventoryItem, price: pricing.ResolvedPrice, schema=inventory_schemas.InventoryItem, last_counted=None) -> dict:
    """An item as the API returns it, with its category and resolved price."""
    item_dict = schema.model_validate(item, from_attributes=True).model_dump()
    if item.category:
        item_dict['category_name'] = item.category.name
    item_dict['is_low_stock'] = item.is_low_stock
    item_dict['has_recipe'] = item.recipe is not None
    item_dict['last_counted'] = last_counted
    item_dict.update(price.as_dict())
    item_dict['typed_price'] = _pack_out(item.price_amount, item.price_qty, item.price_unit)
    item_dict['mrp'] = _pack_out(item.mrp_amount, item.mrp_qty, item.mrp_unit)
    item_dict['mrp_rate'] = item.mrp_per_unit()
    return item_dict

def _pack_out(amount, quantity, unit) -> Optional[dict]:
    return None if not amount else {"price": amount, "pack_quantity": quantity, "pack_unit": unit}

def _set_pack(item: InventoryItem, pack: Optional[inventory_schemas.PackPriceIn], kind: str) -> bool:
    """Store a typed price or MRP ("₹58 / 400 g") as typed, or clear it (pack None).

    A packet priced by weight gets that weight as its pack size, if it has
    none, so its price per packet can be worked out. Returns True when it did.
    """
    if pack is None:
        if kind == "price":
            item.price_amount = item.price_qty = item.price_unit = item.cost_per_unit = None
        else:
            item.mrp_amount = item.mrp_qty = item.mrp_unit = None
        return False
    label = "price" if kind == "price" else "MRP"
    if item.is_presence:
        raise HTTPException(status_code=400, detail=f"A yes/no item has no {label}")
    unit = pack.pack_unit.strip()
    filled = False
    # The item's own unit always works, even one the converter doesn't know ("₹40 / pkt").
    if unit.lower() != (item.unit or "").strip().lower():
        try:
            normalize(unit)
        except IncompatibleUnitError:
            raise HTTPException(status_code=400, detail=f"Unknown unit: {pack.pack_unit}")
        if not compatible(item.unit, unit):
            if is_measure(item.unit) and is_measure(unit):
                raise HTTPException(status_code=400, detail=f"{item.name} is counted in {item.unit}; give the {label} in {'ml or L' if family(item.unit) == 'volume' else 'g or kg'}")
            if not item.pack_size:
                item.pack_size, item.pack_unit, filled = pack.pack_quantity, unit, True
            elif not compatible(unit, item.pack_unit or ""):
                raise HTTPException(status_code=400, detail=f"{item.name}: one {item.unit} is {item.pack_size:f} {item.pack_unit}; give the {label} in {item.pack_unit}")
    if kind == "price":
        item.price_amount, item.price_qty, item.price_unit = pack.price, pack.pack_quantity, unit
    else:
        item.mrp_amount, item.mrp_qty, item.mrp_unit = pack.price, pack.pack_quantity, unit
    return filled

_PACK_FIELDS = ("typed_price", "mrp")

def _apply_packs(item: InventoryItem, changes: dict, sent) -> bool:
    """Apply the typed price and MRP from a PATCH/grid row; True if costing may have moved."""
    moved = False
    for key in _PACK_FIELDS:
        if key in changes:
            changes.pop(key)
            filled = _set_pack(item, getattr(sent, key), "price" if key == "typed_price" else "mrp")
            moved = moved or filled or key == "typed_price"
    return moved

def _check_vendors(db: Session, vendor_ids: set) -> None:
    """A default vendor must exist: SQLite doesn't enforce the foreign key."""
    vendor_ids = vendor_ids - {None}
    known = {v.id for v in db.query(Vendor.id).filter(Vendor.id.in_(vendor_ids), Vendor.archived_at.is_(None))} if vendor_ids else set()
    if vendor_ids - known:
        raise HTTPException(status_code=400, detail=f"Vendors not found: {sorted(vendor_ids - known)}")

def _name_key(text: str | None) -> str:
    return (text or "").strip().lower()

def _same_name(db: Session, name: str, brand: str | None = None, *, except_id: int | None = None, active: bool = True) -> InventoryItem | None:
    """Another item already called this, in any capitals or category.

    Two brands stocked at once are two items, so a repeat is fine when both have a brand and they differ.
    ponytail: brand edits aren't checked, only new names; clearing a brand can still leave two alike.
    """
    # Compared here, not in SQL: SQLite's lower() leaves the Ñ in JALAPEÑO alone.
    others = db.query(InventoryItem).filter(InventoryItem.is_active.is_(active), InventoryItem.id != except_id)
    return next((
        i for i in others
        if _name_key(i.name) == _name_key(name) and not (brand and i.brand and _name_key(brand) != _name_key(i.brand))
    ), None)

def _refuse_taken_name(db: Session, items: list[InventoryItem]) -> None:
    """Items just renamed or restored, not committed yet: undo it all if a name is taken."""
    db.flush()
    for item in items:
        if item.is_active and _same_name(db, item.name, item.brand, except_id=item.id):
            detail = f"An active item is already called {item.name}. Rename or retire that one first."
            db.rollback()
            raise HTTPException(status_code=409, detail=detail)

# Columns that can't hold NULL; sending null for one is a client error, not a 500.
_REQUIRED_ITEM_FIELDS = ("name", "unit", "min_threshold", "count_mode", "is_active")
_CENT = Decimal("0.01")
_DAILY_FIELDS = ("daily_qty", "daily_marys_qty")
# Item fields that can move what a dish costs.
_PRICE_KEYS = {"cost_per_unit", "unit", "pack_size", "pack_unit", "is_active", "is_presence"}

def _to_cents(value: Decimal) -> Decimal:
    """Round to what the column holds, but never a positive amount down to 0:
    a 1 g alert that became 0 kg would stop alerting when the item runs out."""
    rounded = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    return max(rounded, _CENT) if value > 0 else rounded

def _apply_presence_rules(item: InventoryItem) -> None:
    """A yes/no item has no unit, price or pack, and alerts when out (0 < 1)."""
    if item.is_presence:
        item.unit, item.min_threshold, item.cost_per_unit = "yes/no", Decimal(1), None
        item.daily_qty = item.daily_qty and Decimal(1)
        item.daily_marys_qty = item.daily_marys_qty and Decimal(1)
        item.pack_size = item.pack_unit = None

def _log_setup_adjustment(db: Session, item: InventoryItem, before: Decimal, notes: str, username: str) -> bool:
    """Record a stock change made by editing an item (e.g. a flip to yes/no clamping 3 to 1)."""
    if item.current_quantity == before:
        return False
    db.add(InventoryTransaction(
        item_id=item.id,
        transaction_type=TransactionType.ADJUSTMENT,
        quantity=item.current_quantity - before,
        notes=notes,
        recorded_by=username,
        previous_quantity=before,
        new_quantity=item.current_quantity,
    ))
    return True

def _convert_to_unit(item: InventoryItem, new_unit: str, sent: dict, stock_sent: bool) -> None:
    """g -> kg keeps the same stock: 2000 g becomes 2 kg, not 2000 kg.

    Only values not sent in the same row are converted; sent ones are already
    in the new unit. Units of different kinds (g -> pcs) convert nothing.
    """
    old_unit = item.unit
    if not compatible(old_unit, new_unit) or convert(1, old_unit, new_unit) == 1:
        return
    if not stock_sent:
        item.current_quantity = _to_cents(convert(item.current_quantity, old_unit, new_unit))
    if "min_threshold" not in sent:
        item.min_threshold = _to_cents(convert(item.min_threshold, old_unit, new_unit))
    for key in _DAILY_FIELDS:
        if key not in sent and getattr(item, key) is not None:
            setattr(item, key, _to_cents(convert(getattr(item, key), old_unit, new_unit)))
    # The price needs nothing here: it is kept as typed, and the model works out
    # the per-unit cache again for the new unit (no rounding to paise).

@router.patch("/items", response_model=dict)
def bulk_update_items(
    payload: inventory_schemas.BulkItemsUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """The setup grid's one Save: every changed row, applied in one commit.

    Retiring is is_active=false, the same soft delete as DELETE /items/{id}.
    A stock change is written as an adjustment so the stock log stays complete.
    Owner only.
    """
    ids = [row.id for row in payload.items]
    items = {item.id: item for item in db.query(InventoryItem).filter(InventoryItem.id.in_(ids))}
    missing = sorted(set(ids) - items.keys())
    if missing:
        raise HTTPException(status_code=404, detail=f"Items not found: {missing}")

    category_ids = {row.category_id for row in payload.items if row.category_id is not None}
    known = {c.id for c in db.query(InventoryCategory.id).filter(InventoryCategory.id.in_(category_ids))}
    if category_ids - known:
        raise HTTPException(status_code=400, detail=f"Categories not found: {sorted(category_ids - known)}")
    _check_vendors(db, {row.default_vendor_id for row in payload.items})

    adjusted = 0
    moved_ids = set()
    named = []  # new or restored names, checked once every row is in
    for row in payload.items:
        item = items[row.id]
        changes = row.model_dump(exclude_unset=True, exclude={"id", "current_quantity"})
        blank = [key for key in _REQUIRED_ITEM_FIELDS if key in changes and changes[key] is None]
        if blank:
            raise HTTPException(status_code=422, detail=f"{item.name}: {', '.join(blank)} can't be empty")
        if _name_key(changes.get("name", item.name)) != _name_key(item.name) or (changes.get("is_active") and not item.is_active):
            named.append(item)
        if "unit" in changes:
            _convert_to_unit(item, changes["unit"], changes, row.current_quantity is not None)
        # Taken before count_mode is set: flipping to yes/no clamps the stock
        # (3 bottles -> 1), and that change belongs in the stock log.
        before = item.current_quantity
        packs = {key: changes.pop(key) for key in _PACK_FIELDS if key in changes}
        for key, value in changes.items():
            setattr(item, key, value)
        if _apply_packs(item, packs, row):
            moved_ids.add(item.id)
        _apply_presence_rules(item)
        if row.model_fields_set - {"id", *_DAILY_FIELDS}:
            item.needs_setup = False  # the owner has now looked at it (an everyday amount alone isn't that)
        if row.current_quantity is not None:
            item.current_quantity = row.current_quantity  # clamped by the model for yes/no
        if _log_setup_adjustment(db, item, before, "Setup grid", current_user.username):
            adjusted += 1

    _refuse_taken_name(db, named)
    db.commit()
    moved = [items[row.id] for row in payload.items if row.id in moved_ids or _PRICE_KEYS & row.model_dump(exclude_unset=True).keys()]
    if moved:
        _typed_price_moved(db, current_user, *moved, why="setup grid")
    return {"updated": len(items), "adjusted": adjusted}

@router.get("/items/{item_id}", response_model=inventory_schemas.InventoryItem)
def get_item(item_id: int, db: Session = Depends(get_db), current_user: TokenData = _READ):
    """Get a single inventory item."""
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return _item_dict(item, pricing.resolve_one(db, item))

@router.post("/items", response_model=inventory_schemas.InventoryItem, status_code=status.HTTP_201_CREATED)
def create_item(
    item: inventory_schemas.InventoryItemCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Create a new inventory item. Owner login only."""
    _check_vendors(db, {item.default_vendor_id})
    if taken := _same_name(db, item.name, item.brand):
        where = f"under {taken.category.name}" if taken.category else "with no category"
        raise HTTPException(status_code=409, detail=f"{taken.name} is already in the list, {where}. If this is another brand, give each one its brand.")
    if retired := _same_name(db, item.name, item.brand, active=False):
        raise HTTPException(status_code=409, detail=f"{retired.name} is retired. Restore it in Items and categories, under Retired items, instead of adding it again.")

    new_item = InventoryItem(
        name=item.name.strip(),
        brand=item.brand,
        unit=item.unit,
        current_quantity=item.current_quantity,
        min_threshold=item.min_threshold,
        cost_per_unit=item.cost_per_unit,
        category_id=item.category_id,
        count_mode=item.count_mode,
        pack_size=item.pack_size,
        pack_unit=item.pack_unit,
        default_vendor_id=item.default_vendor_id,
        sort_order=_next_sort_order(db, InventoryItem),
    )
    _apply_presence_rules(new_item)
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    
    return _item_dict(new_item, pricing.resolve_one(db, new_item))

@router.patch("/items/{item_id}", response_model=inventory_schemas.InventoryItem)
def update_item(
    item_id: int,
    item_update: inventory_schemas.InventoryItemUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Update an inventory item."""
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    update_data = item_update.model_dump(exclude_unset=True)
    blank = [key for key in _REQUIRED_ITEM_FIELDS if key in update_data and update_data[key] is None]
    if blank:
        raise HTTPException(status_code=422, detail=f"{', '.join(blank)} can't be empty")
    _check_vendors(db, {update_data.get("default_vendor_id")})
    restoring = bool(update_data.get("is_active")) and not item.is_active
    renamed = _name_key(update_data.get("name", item.name)) != _name_key(item.name)
    before = item.current_quantity
    packs = {key: update_data.pop(key) for key in _PACK_FIELDS if key in update_data}
    for key, value in update_data.items():
        setattr(item, key, value)
    packs_moved = _apply_packs(item, packs, item_update)
    _apply_presence_rules(item)
    if renamed or restoring:
        _refuse_taken_name(db, [item])
    _log_setup_adjustment(db, item, before, "Item edited", current_user.username)

    db.commit()
    db.refresh(item)
    if packs_moved or _PRICE_KEYS & update_data.keys():
        _typed_price_moved(db, current_user, item, why="item restored" if restoring else "price edited")
    return _item_dict(item, pricing.resolve_one(db, item))

@router.post("/items/{item_id}/pack-price", response_model=inventory_schemas.InventoryItem)
def set_pack_price(
    item_id: int,
    data: inventory_schemas.PackPriceIn,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Price an item by the pack it is bought in ("₹58 for a 100 g pack"). Owner login only."""
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    _set_pack(item, data, "price")
    db.commit()
    db.refresh(item)
    _typed_price_moved(db, current_user, item, why="pack price")
    return _item_dict(item, pricing.resolve_one(db, item))

@router.delete("/items/{item_id}")
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Soft delete an inventory item."""
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    item.is_active = False
    db.commit()
    _typed_price_moved(db, current_user, item, why="item removed")
    return {"message": "Item deactivated successfully"}

# ============================================================================
# Transactions
# ============================================================================

def _purchase_items(db: Session, item_ids) -> dict:
    """The purchasable items named on a sheet, or a 400 naming the first bad one."""
    items = {i.id: i for i in db.query(InventoryItem).filter(InventoryItem.id.in_(set(item_ids)))}
    for item_id in item_ids:
        item = items.get(item_id)
        if not item:
            raise HTTPException(status_code=400, detail=f"Item ID {item_id} not found")
        if not item.is_active:
            raise HTTPException(status_code=400, detail=f"Item {item.name} is inactive")
    return items

def _price_check(item: InventoryItem, quantity, total_amount, current: pricing.ResolvedPrice) -> dict:
    """This line's unit price against the item's current price.

    A ₹0 gift is never a jump: it was entered on purpose, with a note, and
    never becomes the price.
    """
    new_price = pricing.unit_price(total_amount, quantity)
    is_gift = total_amount is not None and total_amount == 0
    return {
        "item_id": item.id,
        "item_name": item.name,
        "unit": item.unit,
        "unit_price": new_price,
        "previous_price": current.price,
        "previous_source": current.source,
        "previous_as_of": current.as_of,
        "change": None if is_gift else pricing.price_change(current.price, new_price),
        "is_jump": not is_gift and pricing.is_price_jump(current.price, new_price),
    }

def _needs_price_review(user: TokenData, item: InventoryItem, total_amount, new_price, current: pricing.ResolvedPrice) -> bool:
    """Whether a purchase line's price must wait for the owner.

    Not for the owner, a yes/no item (it has no price), a line with no positive total (a gift or no amount
    says nothing about the price), or one at the price already in force.
    """
    if user.role == UserRole.OWNER or item.is_presence or total_amount is None or total_amount <= 0:
        return False
    return new_price != current.price

def _purchase_dict(t: InventoryTransaction) -> dict:
    # Shown in the item's unit as it is now, so a line bought before a g -> kg
    # change reads 4 kg at ₹120, not 4000 kg at ₹0.12. A line in a unit the
    # item can't convert from any more keeps its own.
    quantity = pricing.quantity_in(t, t.item.unit)
    unit = t.item.unit if quantity is not None else t.unit
    quantity = t.quantity if quantity is None else quantity
    return {
        "id": t.id,
        "item_id": t.item_id,
        "item_name": t.item.name,
        "unit": unit,
        "transaction_type": t.transaction_type,
        "quantity": quantity,
        "total_amount": t.total_amount,
        "unit_price": pricing.unit_price(t.total_amount, quantity),
        "vendor_id": t.vendor_id,
        "vendor_name": t.vendor.name if t.vendor else None,
        "notes": t.notes,
        "pack_count": t.pack_count,
        "previous_quantity": t.previous_quantity,
        "new_quantity": t.new_quantity,
        "recorded_by": t.recorded_by,
        "created_at": t.created_at,
        "price_status": t.price_status,
    }

@router.post("/transactions/purchase/check", response_model=List[inventory_schemas.PriceCheckResult])
def check_purchase_prices(
    check: inventory_schemas.PurchaseCheck,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Dry run for the purchase sheet: each line's unit price against the item's
    current price, flagged when it is more than ~30% away. Writes nothing.

    Lets the sheet ask "chicken was ₹320/kg, this is ₹520/kg — right?" before
    saving. Usually a typo or a different pack size.
    """
    items = _purchase_items(db, [line.item_id for line in check.items])
    prices = pricing.resolve_many(db, items.values())
    return [
        _price_check(items[line.item_id], line.quantity, line.total_amount, prices[line.item_id])
        for line in check.items
    ]

def _purchase_moved(db: Session, user: TokenData, items: list[InventoryItem], why: str):
    names = ", ".join(sorted({i.name for i in items}))[:200]
    price_history.record(db, "purchase", user.username, f"{names}: {why}")

@router.post("/transactions/purchase", status_code=status.HTTP_201_CREATED)
def record_purchase(
    purchase: inventory_schemas.PurchaseCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Record purchases: raise stock and log what was paid.

    Each line carries the TOTAL paid for it; the unit price is derived, never
    stored. Buying and paying are one event — there is no credit, so the total
    is complete. The vendor is optional and never blocks a purchase.
    """
    if branch_of(db) != "lily":
        raise HTTPException(status_code=400, detail="All purchases happen at Lily Cafe; Mary's Kitchen gets stock by transfer.")
    for line in purchase.items:
        if line.quantity <= 0:
            raise HTTPException(status_code=400, detail="Quantity must be positive")
    items = _purchase_items(db, [line.item_id for line in purchase.items])

    vendor_ids = {line.vendor_id or purchase.vendor_id for line in purchase.items} - {None}
    known = {v.id for v in db.query(Vendor.id).filter(Vendor.id.in_(vendor_ids))}
    if vendor_ids - known:
        raise HTTPException(status_code=400, detail=f"Vendors not found: {sorted(vendor_ids - known)}")

    # Prices as they stood before this sheet, for the jump flags in the response.
    prices = pricing.resolve_many(db, items.values())
    checks = []
    transactions = []
    for line in purchase.items:
        item = items[line.item_id]
        check = _price_check(item, line.quantity, line.total_amount, prices[item.id])
        checks.append(check)
        # Staff can't move a price on their own: a line at a new price waits
        # for the owner. Stock is not held back, only the price.
        approved = not _needs_price_review(current_user, item, line.total_amount, check["unit_price"], prices[item.id])

        previous_qty = item.current_quantity
        item.current_quantity += line.quantity
        new_qty = item.current_quantity  # read back: a yes/no item stays at 1

        transaction = InventoryTransaction(
            item_id=item.id,
            transaction_type=TransactionType.PURCHASE,
            quantity=new_qty - previous_qty,
            total_amount=line.total_amount,
            vendor_id=line.vendor_id or purchase.vendor_id,
            notes=line.notes,
            pack_count=line.pack_count,
            recorded_by=current_user.username,
            previous_quantity=previous_qty,
            new_quantity=new_qty,
            price_status=pricing.PRICE_APPROVED if approved else pricing.PRICE_PENDING,
            price_reviewed_at=utcnow() if approved else None,
        )
        db.add(transaction)
        transactions.append(transaction)

    db.commit()

    # Refresh to get IDs
    for t in transactions:
        db.refresh(t)
    # Staff prices wait for approval, so only an owner's own entry can move a cost here.
    if current_user.role == UserRole.OWNER:
        _purchase_moved(db, current_user, [t.item for t in transactions], "purchase logged")

    return {
        "message": "Purchase recorded successfully",
        "total_amount": sum((t.total_amount for t in transactions if t.total_amount is not None), Decimal(0)),
        "transactions": [
            {**_purchase_dict(t), "price_check": check} for t, check in zip(transactions, checks)
        ],
    }

@router.get("/purchases", response_model=dict)
def get_purchases(
    business_date: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: TokenData = _READ,
):
    """One business day's purchase sheet (default today), with the day's total.

    The total is the number to check against the cash spent; lines logged
    without an amount are counted in `unpriced` so a gap is visible. Each day's
    sheet is kept; staff see today's, the owner can open any day's. `items`
    holds the owner's columns per item bought: used (from sales × recipes),
    expected remaining, the day-end count and the wastage between them.
    """
    # The sheet's day is the count night (runs to 04:00), since it holds the
    # night's count: a count at 00:30 must land on the sheet staff can see.
    today = count_night()
    day = business_date or today
    if day != today and current_user.role != UserRole.OWNER:
        raise HTTPException(status_code=403, detail="Only the owner can open other days' sheets")
    rows = (
        db.query(InventoryTransaction)
        .filter(
            # Mary's buys nothing: what it received from Lily is its In.
            or_(
                InventoryTransaction.transaction_type == TransactionType.PURCHASE,
                (InventoryTransaction.transaction_type == TransactionType.TRANSFER) & (InventoryTransaction.quantity > 0),
            ),
            InventoryTransaction.created_at >= night_utc_bounds(day)[0],
            InventoryTransaction.created_at < night_utc_bounds(day)[1],
        )
        .order_by(InventoryTransaction.id)
        .all()
    )
    bought = [t for t in rows if t.transaction_type == TransactionType.PURCHASE]
    return {
        "business_date": day,
        "purchases": [_purchase_dict(t) for t in rows],
        # Money spent: purchases only. Stock received from Lily cost Mary's nothing in cash.
        "total_amount": sum((t.total_amount for t in bought if t.total_amount is not None), Decimal(0)),
        "unpriced": sum(1 for t in bought if t.total_amount is None),
        "items": _day_columns(db, day, rows),
        "editable": day == today,
        "edit_history": _edit_history(db, day),
    }

# What the sheet's edit history shows of a line: the fields a person can change.
_EDIT_FIELDS = ("quantity", "total_amount", "pack_count", "vendor_name", "notes")

def _line_snapshot(t: InventoryTransaction) -> dict:
    """The editable fields, quantity in the item's unit now (as the sheet shows it)."""
    line = _purchase_dict(t)
    return {k: line[k] for k in (*_EDIT_FIELDS, "unit")}

def _log_purchase_edit(db: Session, user: TokenData, t: InventoryTransaction, before: dict,
                       after: Optional[dict], reason: str) -> None:
    """Add a history row for an edit (only the fields that changed) or a delete (after=None)."""
    if after is None:
        changes = {k: [before[k], None] for k in _EDIT_FIELDS if before[k] is not None}
    else:
        changes = {k: [before[k], after[k]] for k in _EDIT_FIELDS if before[k] != after[k]}
    if not changes:
        return
    db.add(PurchaseEditLog(
        purchase_id=t.id, item_id=t.item_id, item_name=t.item.name, business_date=count_night(),
        unit=(after or before)["unit"],
        action="delete" if after is None else "edit", changes=json.dumps(changes, default=str),
        reason=reason, actor=user.username,
    ))

def _edit_history(db: Session, day: date) -> list:
    rows = (
        db.query(PurchaseEditLog).filter(PurchaseEditLog.business_date == day)
        .order_by(PurchaseEditLog.id).all()
    )
    return [{
        "id": r.id, "purchase_id": r.purchase_id, "item_name": r.item_name, "action": r.action, "unit": r.unit,
        "changes": json.loads(r.changes), "reason": r.reason, "actor": r.actor, "created_at": r.created_at,
    } for r in rows]

def _day_columns(db: Session, day: date, rows: List[InventoryTransaction]) -> dict:
    """Per item bought that day: opening, bought, used, remaining, day-end, wastage.

    remaining = opening + bought - used, where opening is the stock as the day
    began. Used, remaining and wastage stay None until a recipe uses the item:
    "not worked out" must not read as "none used". Wastage is remaining minus
    the day-end count, so a negative figure means more was on the shelf than
    the recipes account for.
    """
    items = {t.item_id: t.item for t in rows}
    used = usage.used_on(db, day, items.values())
    # Batches made that night take their ingredients out too, and so does stock sent to Mary's.
    for kind in (TransactionType.BATCH, TransactionType.TRANSFER):
        for item_id, out in batch_out(db, day, items, kind).items():
            used[item_id] = (used[item_id] or Decimal(0)) + out
    start, _ = night_utc_bounds(day)
    count = (
        db.query(InventoryCount).filter(InventoryCount.business_date == day)
        .order_by(InventoryCount.created_at.desc(), InventoryCount.id.desc()).first()
    )
    counted = {
        line.item_id: line.counted_quantity
        for line in (count.lines if count else [])
        if line.status != CountLineStatus.SKIPPED.value
    }
    columns = {}
    for item_id in items:
        lines = [t for t in rows if t.item_id == item_id]
        before = (
            db.query(InventoryTransaction.new_quantity)
            .filter(InventoryTransaction.item_id == item_id, InventoryTransaction.created_at < start)
            .order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc())
            .first()
        )
        if before is None:
            # No history before tonight: the night's first move of any kind (a batch
            # can come before the first purchase) holds the stock it started from.
            before = (
                db.query(InventoryTransaction.previous_quantity)
                .filter(InventoryTransaction.item_id == item_id, InventoryTransaction.created_at >= start)
                .order_by(InventoryTransaction.created_at, InventoryTransaction.id)
                .first()
            )
        opening = before[0]
        bought = sum((t.quantity for t in lines), Decimal(0))
        remaining = None if used[item_id] is None else opening + bought - used[item_id]
        day_end = counted.get(item_id)
        columns[item_id] = {
            "opening": opening,
            "bought": bought,
            "used": used[item_id],
            "remaining": remaining,
            "day_end": day_end,
            "wastage": None if remaining is None or day_end is None else remaining - day_end,
        }
    return columns

@router.put("/counts/tonight/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def count_one_item(
    item_id: int,
    body: inventory_schemas.DayEndCount,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Day-end stock for one item, typed on the purchase sheet.

    It is tonight's count, not a second number: the line goes into tonight's
    count (started if there is none yet) with the same adjustment the count
    screen makes, and the count screen's own save reads the same way. No
    report email — that belongs to a full count.
    """
    item = db.get(InventoryItem, item_id)
    if not item or not item.is_active:
        raise HTTPException(status_code=404, detail="Item not found")
    night = count_night()
    count = (
        db.query(InventoryCount).filter(InventoryCount.business_date == night)
        .order_by(InventoryCount.created_at.desc(), InventoryCount.id.desc()).first()
    )
    if count is None:
        count = InventoryCount(business_date=night, counted_by=current_user.username, items_total=0,
                               items_checked=0, items_changed=0, items_skipped=0)
        db.add(count)
    line = next((l for l in count.lines if l.item_id == item_id), None)
    if line is None:
        line = InventoryCountLine(item_id=item_id, previous_quantity=item.current_quantity, status="")
        count.lines.append(line)

    before = item.current_quantity
    new = _counted_value(item, body.counted_quantity)
    if new != before:
        item.current_quantity = new
        db.add(InventoryTransaction(
            item_id=item.id, transaction_type=TransactionType.ADJUSTMENT, quantity=new - before,
            notes=_count_note(item, before, new), recorded_by=current_user.username,
            previous_quantity=before, new_quantity=new,
        ))
    line.counted_quantity = new
    line.status = (CountLineStatus.CHECKED if new == line.previous_quantity else CountLineStatus.CHANGED).value
    statuses = [l.status for l in count.lines]
    count.items_total = len(statuses)
    count.items_checked = statuses.count(CountLineStatus.CHECKED.value)
    count.items_changed = statuses.count(CountLineStatus.CHANGED.value)
    count.items_skipped = statuses.count(CountLineStatus.SKIPPED.value)
    db.commit()

@router.get("/purchases/frequent", response_model=List[int])
def get_frequent_purchases(db: Session = Depends(get_db), current_user: TokenData = _READ):
    """Active item ids the cafe restocks most over the last 60 days, most often first.

    Counts each time stock went up. A logged purchase weighs 3; an upward count
    correction weighs 1 — before purchases were logged it is the only trace of
    buying, so the picker has something to offer on day one.
    """
    since = utcnow() - timedelta(days=60)
    T = InventoryTransaction
    score = func.sum(case((T.transaction_type == TransactionType.PURCHASE, 3), else_=1))
    rows = (
        db.query(T.item_id)
        .join(InventoryItem, InventoryItem.id == T.item_id)
        .filter(InventoryItem.is_active, T.new_quantity > T.previous_quantity, T.created_at >= since)
        .group_by(T.item_id)
        .order_by(score.desc(), func.max(T.created_at).desc())
        .limit(30)
    )
    return [item_id for (item_id,) in rows]

def _editable_purchase(db: Session, purchase_id: int) -> InventoryTransaction:
    """A purchase line that may still be corrected in place, or a 404/409.

    Same sheet day (the count night) only, and only until a count is saved after it: once the
    count has taken it in, a correction is an adjustment so history stays honest.
    """
    t = db.get(InventoryTransaction, purchase_id)
    if not t or t.transaction_type != TransactionType.PURCHASE:
        raise HTTPException(status_code=404, detail="Purchase not found")
    if not night_utc_bounds(count_night())[0] <= t.created_at < night_utc_bounds(count_night())[1]:
        raise HTTPException(status_code=409, detail="Only today's purchases can be corrected; use a stock adjustment")
    # Column to column: SQLite keeps CURRENT_TIMESTAMP as text without
    # microseconds, so a Python datetime would miss a count in the same second.
    purchased_at = db.query(InventoryTransaction.created_at).filter(InventoryTransaction.id == t.id).scalar_subquery()
    if db.query(InventoryCount.id).filter(InventoryCount.created_at >= purchased_at).first():
        raise HTTPException(status_code=409, detail="Tonight's count already includes this purchase; use a stock adjustment")
    return t

def _restate_in_item_unit(t: InventoryTransaction) -> None:
    """Rewrite a line recorded before its item's unit changed in the unit it has now."""
    unit = t.item.unit
    if (t.unit or unit).strip().lower() == unit.strip().lower():
        return
    quantity = pricing.quantity_in(t, unit)
    if quantity is None:
        raise HTTPException(
            status_code=409,
            detail=f"{t.item.name} was bought in {t.unit} and is now counted in {unit}, so this line can't be changed. Correct the stock in tonight's count.",
        )
    t.previous_quantity = convert(t.previous_quantity, t.unit, unit)
    t.quantity, t.new_quantity, t.unit = quantity, convert(t.new_quantity, t.unit, unit), unit

def _move_purchase_stock(t: InventoryTransaction, quantity: Decimal) -> None:
    """Re-apply a purchase line as `quantity` (0 undoes it), keeping stock and the row in step.

    `quantity` is in the item's unit now; a line recorded before a unit change
    is first brought into it, so stock moves by like amounts.
    """
    item = t.item
    _restate_in_item_unit(t)
    before = item.current_quantity
    item.current_quantity = before - t.quantity + quantity  # clamped by the model for yes/no
    t.quantity += item.current_quantity - before
    t.new_quantity = t.previous_quantity + t.quantity

def _ripple(db: Session, item_id: int, new_price: Optional[Decimal]) -> Optional[dict]:
    """What the dishes (and kitchen-made items) would cost if this price were approved."""
    if new_price is None:
        return None
    dishes, unaffected, made = costing_endpoints._get_reprice_impacts(db, {item_id: new_price})
    return {
        "affected_dishes": [d.model_dump() for d in dishes],
        "unaffected_count": unaffected,
        "made_items": [m.model_dump() for m in made],
    }

@router.get("/purchases/pending-prices", response_model=List[inventory_schemas.PendingPrice])
def get_pending_prices(db: Session = Depends(get_db), current_user: TokenData = _OWNER):
    """Purchases whose price waits for the owner, oldest first, against the price now."""
    rows = (
        db.query(InventoryTransaction)
        .options(selectinload(InventoryTransaction.item))
        .filter(
            InventoryTransaction.transaction_type == TransactionType.PURCHASE,
            InventoryTransaction.price_status == pricing.PRICE_PENDING,
        )
        .order_by(InventoryTransaction.id)
        .all()
    )
    items = {t.item_id: t.item for t in rows}
    latest = pricing.latest_priced_purchases(db, items)
    current = {i: pricing.resolve(item, latest.get(i)) for i, item in items.items()}
    result = []
    for t in rows:
        line = _purchase_dict(t)
        old, new = current[t.item_id].price, line["unit_price"]
        result.append({
            "purchase_id": t.id,
            "item_id": t.item_id,
            "item_name": line["item_name"],
            "brand": t.item.brand,
            "unit": line["unit"],
            "recorded_by": t.recorded_by,
            "created_at": t.created_at,
            "quantity": line["quantity"],
            "total_amount": t.total_amount,
            "pack_count": t.pack_count,
            "old_price": old,
            "new_price": new,
            "change": pricing.price_change(old, new),
            "is_new_item": old is None,
            # A newer approved purchase is the price, so approving this one changes nothing.
            "superseded": t.item_id in latest and latest[t.item_id].id > t.id,
            "ripple": _ripple(db, t.item_id, new),
        })
    return result

@router.post("/purchases/price-review/approve-all", response_model=dict)
def approve_all_prices(
    body: inventory_schemas.ApproveAllPrices,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Approve the listed purchase prices that are still waiting for review. Owner only."""
    query = db.query(InventoryTransaction).filter(
        InventoryTransaction.transaction_type == TransactionType.PURCHASE,
        InventoryTransaction.price_status == pricing.PRICE_PENDING,
        InventoryTransaction.id.in_(body.purchase_ids),
    )
    items = [t.item for t in query.all()]
    approved = (
        query
        .update({"price_status": pricing.PRICE_APPROVED, "price_reviewed_at": utcnow()}, synchronize_session=False)
    )
    db.commit()
    if approved:
        _purchase_moved(db, current_user, items, "price approved")
    return {"approved": approved}

@router.post("/purchases/{purchase_id}/price-review", response_model=dict)
def review_purchase_price(
    purchase_id: int,
    review: inventory_schemas.PriceReview,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Approve a purchase's price (it becomes the item's price) or reject it (stock stays, price doesn't).

    The price is the highest-id approved purchase, so approving out of order
    can't leave an older price in charge. Owner only.
    """
    t = db.get(InventoryTransaction, purchase_id)
    if not t or t.transaction_type != TransactionType.PURCHASE:
        raise HTTPException(status_code=404, detail="Purchase not found")
    if t.price_status != pricing.PRICE_PENDING:
        raise HTTPException(status_code=400, detail="This purchase's price isn't waiting for review")
    t.price_status = pricing.PRICE_APPROVED if review.action == "approve" else pricing.PRICE_REJECTED
    t.price_reviewed_at = utcnow()
    db.commit()
    db.refresh(t)
    _purchase_moved(db, current_user, [t.item], "price approved" if review.action == "approve" else "price rejected")
    return _purchase_dict(t)

@router.patch("/purchases/{purchase_id}", response_model=dict)
def edit_purchase(
    purchase_id: int,
    edit: inventory_schemas.PurchaseEdit,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Correct a line on today's sheet: quantity moves stock by the difference. Needs a reason."""
    t = _editable_purchase(db, purchase_id)
    before = _line_snapshot(t)
    changes = edit.model_dump(exclude_unset=True)
    reason = changes.pop("reason")
    if changes.get("vendor_id") is not None and not db.get(Vendor, changes["vendor_id"]):
        raise HTTPException(status_code=400, detail="Vendor not found")
    # Taken before anything moves: the line may itself be the price in force.
    current = pricing.resolve_one(db, t.item)
    was_priced_at = pricing.unit_price(t.total_amount, pricing.quantity_in(t, t.item.unit))
    if changes.get("quantity") is not None:
        _move_purchase_stock(t, changes.pop("quantity"))
    for key, value in changes.items():
        setattr(t, key, value)
    now_priced_at = pricing.unit_price(t.total_amount, pricing.quantity_in(t, t.item.unit))
    if now_priced_at != was_priced_at and current_user.role != UserRole.OWNER:
        # A changed total or quantity is a new rate; same rules as a new line.
        if _needs_price_review(current_user, t.item, t.total_amount, now_priced_at, current):
            t.price_status, t.price_reviewed_at = pricing.PRICE_PENDING, None
        else:
            t.price_status, t.price_reviewed_at = pricing.PRICE_APPROVED, utcnow()
    if t.total_amount is not None and t.total_amount == 0 and not (t.notes or "").strip():
        raise HTTPException(status_code=422, detail="A purchase of ₹0 needs a note saying why (e.g. free from the vendor)")
    db.flush()
    db.refresh(t, ["vendor"])
    _log_purchase_edit(db, current_user, t, before, _line_snapshot(t), reason)
    db.commit()
    db.refresh(t)
    _purchase_moved(db, current_user, [t.item], "purchase edited")
    return _purchase_dict(t)

@router.delete("/purchases/{purchase_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_purchase(
    purchase_id: int,
    reason: str = Query(..., max_length=300, description="Why the line is removed; kept in the sheet's edit history"),
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Remove a line logged by mistake today, taking its stock back out. Needs a reason."""
    reason = reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="Say why this line is removed")
    t = _editable_purchase(db, purchase_id)
    _log_purchase_edit(db, current_user, t, _line_snapshot(t), None, reason)
    _move_purchase_stock(t, Decimal(0))
    item = t.item
    db.delete(t)
    db.commit()
    _purchase_moved(db, current_user, [item], "purchase deleted")

@router.post("/items/quick", response_model=inventory_schemas.InventoryItem, status_code=status.HTTP_201_CREATED)
def quick_create_item(
    payload: inventory_schemas.QuickItemCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Add an item from the purchase sheet with just a name and unit. Staff can.

    Flagged needs_setup for the owner to configure in the setup grid, so nobody
    has to abandon the sheet. An active item with the same name is returned
    instead of duplicated.
    """
    name = payload.name.strip()
    existing = _same_name(db, name)
    if existing:
        return _item_dict(existing, pricing.resolve_one(db, existing))
    item = InventoryItem(
        name=name, unit=payload.unit.strip(), current_quantity=0, min_threshold=0,
        needs_setup=True, sort_order=_next_sort_order(db, InventoryItem),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _item_dict(item, pricing.resolve_one(db, item))

@router.get("/vendors", response_model=List[inventory_schemas.Vendor])
def get_vendors(db: Session = Depends(get_db), current_user: TokenData = _READ):
    """Vendors still in use, by name. Archived ones drop out of every picker."""
    return db.query(Vendor).filter(Vendor.archived_at.is_(None)).order_by(Vendor.name).all()

@router.post("/vendors", response_model=inventory_schemas.Vendor, status_code=status.HTTP_201_CREATED)
def create_vendor(
    vendor: inventory_schemas.VendorCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Add a vendor. Staff can, so a new shop never holds up the purchase sheet;
    only the owner's phone, notes and message are kept (the Vendors page).

    A vendor with the same name is returned instead of duplicated, so two
    devices typing the same new shop don't split its purchase history. An
    archived one of that name comes back: same shop, same history.
    """
    name = vendor.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Vendor name is blank")
    existing = db.query(Vendor).filter(func.lower(Vendor.name) == name.lower()).first()
    if existing:
        if existing.archived_at is not None:
            existing.archived_at = None
            db.commit()
            db.refresh(existing)
        return existing
    fields = vendor.model_dump() if current_user.role == UserRole.OWNER else {}
    new_vendor = Vendor(**{**fields, "name": name})
    db.add(new_vendor)
    db.commit()
    db.refresh(new_vendor)
    return new_vendor

@router.patch("/vendors/{vendor_id}", response_model=inventory_schemas.Vendor)
def update_vendor(
    vendor_id: int,
    changes: inventory_schemas.VendorUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = _OWNER,
):
    """Change a vendor's name, phone, notes or message. Owner only; two vendors can't share a name."""
    vendor = db.get(Vendor, vendor_id)
    if not vendor or vendor.archived_at is not None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    data = changes.model_dump(exclude_unset=True)
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="Vendor name is blank")
        clash = db.query(Vendor).filter(func.lower(Vendor.name) == name.lower(), Vendor.id != vendor_id).first()
        if clash:
            deleted = " (deleted; add it again to bring it back)" if clash.archived_at else ""
            raise HTTPException(status_code=409, detail=f"There is already a vendor called {clash.name}{deleted}")
        data["name"] = name
    for key in ("phone", "notes"):
        if key in data:
            data[key] = (data[key] or "").strip() or None
    for key, value in data.items():
        setattr(vendor, key, value)
    db.commit()
    db.refresh(vendor)
    return vendor

@router.delete("/vendors/{vendor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vendor(vendor_id: int, db: Session = Depends(get_db), current_user: TokenData = _OWNER):
    """Archive, never delete: past purchases keep the vendor's name. Items that
    used them as their usual vendor go back to Unassigned on the Order page."""
    vendor = db.get(Vendor, vendor_id)
    if not vendor or vendor.archived_at is not None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    vendor.archived_at = func.now()
    db.query(InventoryItem).filter(InventoryItem.default_vendor_id == vendor_id).update({"default_vendor_id": None})
    db.commit()

@router.post("/transactions/usage", status_code=status.HTTP_201_CREATED)
def record_usage(
    usage: inventory_schemas.UsageCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Record usage transaction (stock reduction)."""
    transactions = []
    warnings = []
    
    for item_data in usage.items:
        item = db.query(InventoryItem).filter(InventoryItem.id == item_data.item_id).first()
        if not item:
            raise HTTPException(status_code=400, detail=f"Item ID {item_data.item_id} not found")
        if item_data.quantity <= 0:
            continue # Skip zero or negative usage
            
        previous_qty = item.current_quantity
        item.current_quantity -= item_data.quantity
        new_qty = item.current_quantity  # read back: a yes/no item stops at 0, not -3

        transaction = InventoryTransaction(
            item_id=item.id,
            transaction_type=TransactionType.USAGE,
            quantity=new_qty - previous_qty,  # negative for usage
            notes=item_data.notes,
            recorded_by=current_user.username,
            previous_quantity=previous_qty,
            new_quantity=new_qty
        )
        db.add(transaction)
        transactions.append(transaction)
        
        if item.is_low_stock:
            warnings.append({
                "item_id": item.id,
                "item_name": item.name,
                "message": "Now out" if item.is_presence
                else f"Now below threshold ({new_qty}/{item.min_threshold})"
            })
            
    db.commit()
    
    for t in transactions:
        db.refresh(t)
        
    return {
        "message": "Usage recorded successfully",
        "transactions": [
            {
                "id": t.id,
                "item_id": t.item_id,
                "item_name": t.item.name,
                "transaction_type": t.transaction_type,
                "quantity": t.quantity,
                "previous_quantity": t.previous_quantity,
                "new_quantity": t.new_quantity,
                "recorded_by": t.recorded_by,
                "created_at": t.created_at
            } for t in transactions
        ],
        "warnings": warnings
    }

@router.post("/transactions/adjustment", status_code=status.HTTP_201_CREATED)
def record_adjustment(
    adjustment: inventory_schemas.AdjustmentCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """Record inventory adjustment (correction)."""
    item = db.query(InventoryItem).filter(InventoryItem.id == adjustment.item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
        
    previous_qty = item.current_quantity
    item.current_quantity = adjustment.new_quantity
    new_qty = item.current_quantity  # read back: clamped to 1 or 0 for a yes/no item
    diff = new_qty - previous_qty

    transaction = InventoryTransaction(
        item_id=item.id,
        transaction_type=TransactionType.ADJUSTMENT,
        quantity=diff,
        notes=adjustment.notes,
        recorded_by=current_user.username,
        previous_quantity=previous_qty,
        new_quantity=new_qty
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    
    return {
        "id": transaction.id,
        "item_id": transaction.item_id,
        "item_name": item.name,
        "transaction_type": transaction.transaction_type,
        "quantity": transaction.quantity,
        "previous_quantity": transaction.previous_quantity,
        "new_quantity": transaction.new_quantity,
        "recorded_by": transaction.recorded_by,
        "notes": transaction.notes,
        "created_at": transaction.created_at
    }

@router.post("/transactions/batch-adjustment", status_code=status.HTTP_201_CREATED)
def record_batch_adjustment(
    batch: inventory_schemas.BatchAdjustmentCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """
    Record multiple inventory adjustments at once (daily count).

    This endpoint is optimized for end-of-day inventory counts where
    staff updates quantities for many items at once. All adjustments
    are processed atomically - either all succeed or all fail.
    """
    # Validate all items exist first
    item_ids = [adj.item_id for adj in batch.adjustments]
    items = db.query(InventoryItem).filter(InventoryItem.id.in_(item_ids)).all()

    if len(items) != len(set(item_ids)):
        raise HTTPException(
            status_code=404,
            detail="One or more items not found"
        )

    # Create a map for quick lookup
    items_map = {item.id: item for item in items}

    # Process all adjustments
    created_transactions = []
    updated_items = []

    for adjustment in batch.adjustments:
        item = items_map.get(adjustment.item_id)
        if not item:
            raise HTTPException(status_code=404, detail=f"Item {adjustment.item_id} not found")

        previous_qty = item.current_quantity
        new_qty = _counted_value(item, adjustment.new_quantity)
        diff = new_qty - previous_qty

        # Skip if quantity hasn't changed
        if diff == 0:
            continue

        # Update item quantity
        item.current_quantity = new_qty
        updated_items.append(item)

        # Create transaction record
        notes = adjustment.notes or _count_note(item, previous_qty, new_qty)
        transaction = InventoryTransaction(
            item_id=item.id,
            transaction_type=TransactionType.ADJUSTMENT,
            quantity=diff,
            notes=notes,
            recorded_by=current_user.username,
            previous_quantity=previous_qty,
            new_quantity=new_qty
        )
        db.add(transaction)
        created_transactions.append({
            "item_id": item.id,
            "item_name": item.name,
            "previous_quantity": float(previous_qty),
            "new_quantity": float(new_qty),
            "difference": float(diff)
        })

    # Commit all changes atomically
    db.commit()

    # Schedule inventory report email as background task
    if settings_store.get_bool("smtp.enabled", False) and created_transactions:
        all_active_items = db.query(InventoryItem).filter(
            InventoryItem.is_active == True
        ).all()

        low_stock_data = []
        for item in all_active_items:
            if item.is_low_stock:
                pct = 0.0
                if float(item.min_threshold) > 0:
                    pct = (float(item.current_quantity) / float(item.min_threshold)) * 100
                low_stock_data.append({
                    "name": item.name,
                    "category_name": item.category.name if item.category else "Uncategorized",
                    "current_quantity": float(item.current_quantity),
                    "min_threshold": float(item.min_threshold),
                    "unit": item.unit,
                    "percentage_remaining": pct,
                })

        low_stock_data.sort(key=lambda x: x["percentage_remaining"])

        background_tasks.add_task(
            send_inventory_report,
            low_stock_items=low_stock_data,
            changes=created_transactions,
            recorded_by=current_user.username,
        )

    return {
        "success": True,
        "message": f"Updated {len(created_transactions)} items",
        "total_items_processed": len(batch.adjustments),
        "items_changed": len(created_transactions),
        "items_unchanged": len(batch.adjustments) - len(created_transactions),
        "recorded_by": current_user.username,
        "changes": created_transactions
    }

@router.get("/transactions", response_model=dict)
def get_transactions(
    item_id: Optional[int] = None,
    transaction_type: Optional[TransactionType] = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: TokenData = _READ,
):
    """Get transaction history."""
    query = db.query(InventoryTransaction)
    
    if item_id:
        query = query.filter(InventoryTransaction.item_id == item_id)
    
    if transaction_type:
        query = query.filter(InventoryTransaction.transaction_type == transaction_type)
        
    total = query.count()
    transactions = query.order_by(desc(InventoryTransaction.created_at)).offset(offset).limit(limit).all()
    
    result_transactions = []
    for t in transactions:
        # Convert ORM model to Pydantic model using v2 syntax
        t_model = inventory_schemas.InventoryTransaction.model_validate(t, from_attributes=True)
        # Convert to dict to add item_name field
        t_dict = t_model.model_dump()
        if t.item:
            t_dict['item_name'] = t.item.name
            t_dict['count_mode'] = t.item.count_mode
        result_transactions.append(t_dict)
        
    return {
        "transactions": result_transactions,
        "total": total,
        "limit": limit,
        "offset": offset
    }


# ============================================================================
# Nightly count
# ============================================================================

def _counted_value(item: InventoryItem, value: Decimal) -> Decimal:
    """What a count line means for this item: a yes/no answer is 1 or 0."""
    return presence_quantity(value) if item.is_presence else value


def _count_note(item: InventoryItem, previous: Decimal, new: Decimal) -> str:
    if item.is_presence:
        return "Daily count: ran out" if new == 0 else "Daily count: have it again"
    return f"Daily count: {previous} → {new}"


def _count_summary(count: InventoryCount) -> dict:
    return inventory_schemas.CountSummary.model_validate(count, from_attributes=True).model_dump()


@router.post("/counts", response_model=inventory_schemas.CountResult, status_code=status.HTTP_201_CREATED)
def save_count(
    payload: inventory_schemas.CountCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: TokenData = _STAFF,
):
    """
    Save a nightly stock count in one step.

    Every active item gets a line: counted and equal to the system quantity is
    "checked", counted and different is "changed" (stock is adjusted and an
    ADJUSTMENT transaction recorded), and anything not counted is "skipped".
    Lines for items that no longer exist or were deactivated are ignored, so a
    count started before a master-data edit can still be saved.
    """
    counted = {line.item_id: line.counted_quantity for line in payload.lines}
    items = (
        db.query(InventoryItem)
        .filter(InventoryItem.is_active == True)
        .order_by(InventoryItem.sort_order, InventoryItem.id)
        .all()
    )

    count = InventoryCount(
        business_date=count_night(),
        counted_by=current_user.username,
        items_total=len(items),
        items_checked=0,
        items_changed=0,
        items_skipped=0,
    )
    changes, skipped_names = [], []

    for item in items:
        previous = item.current_quantity
        new = counted.get(item.id)
        if new is not None:
            new = _counted_value(item, new)
        if new is None:
            status_ = CountLineStatus.SKIPPED
            count.items_skipped += 1
            skipped_names.append(item.name)
        elif new == previous:
            status_ = CountLineStatus.CHECKED
            count.items_checked += 1
        else:
            status_ = CountLineStatus.CHANGED
            count.items_changed += 1
            item.current_quantity = new
            db.add(InventoryTransaction(
                item_id=item.id,
                transaction_type=TransactionType.ADJUSTMENT,
                quantity=new - previous,
                notes=_count_note(item, previous, new),
                recorded_by=current_user.username,
                previous_quantity=previous,
                new_quantity=new,
            ))
            changes.append({
                "item_id": item.id,
                "item_name": item.name,
                "previous_quantity": float(previous),
                "new_quantity": float(new),
                "difference": float(new - previous),
            })
        count.lines.append(InventoryCountLine(
            item_id=item.id,
            status=status_.value,
            previous_quantity=previous,
            counted_quantity=new,
        ))

    db.add(count)
    db.commit()
    db.refresh(count)

    # Only claim an email when one will actually be attempted.
    emailed = settings_store.get_bool("smtp.enabled", False) and bool(
        settings_store.get("smtp.report_emails", "").strip()
    )
    if emailed:
        low_stock_data = [
            {
                "name": item.name,
                "category_name": item.category.name if item.category else "Uncategorized",
                "current_quantity": float(item.current_quantity),
                "min_threshold": float(item.min_threshold),
                "unit": item.unit,
                "percentage_remaining": (
                    float(item.current_quantity) / float(item.min_threshold) * 100
                    if float(item.min_threshold) > 0 else 0.0
                ),
            }
            for item in items if item.is_low_stock
        ]
        low_stock_data.sort(key=lambda x: x["percentage_remaining"])
        background_tasks.add_task(
            send_inventory_report,
            low_stock_items=low_stock_data,
            changes=changes,
            recorded_by=current_user.username,
            summary={
                "checked": count.items_checked,
                "changed": count.items_changed,
                "skipped": count.items_skipped,
                "skipped_names": skipped_names,
            },
        )

    return {
        **_count_summary(count),
        "changes": changes,
        "skipped_item_names": skipped_names,
        "emailed": emailed,
    }


@router.get("/counts/today", response_model=Optional[inventory_schemas.CountSummary])
def get_todays_count(db: Session = Depends(get_db), current_user: TokenData = _READ):
    """The latest count for tonight (before 04:00 counts as last night), or null."""
    count = (
        db.query(InventoryCount)
        .filter(InventoryCount.business_date == count_night())
        .order_by(desc(InventoryCount.id))
        .first()
    )
    return _count_summary(count) if count else None


@router.get("/counts", response_model=List[inventory_schemas.CountSummary])
def list_counts(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: TokenData = _READ,
):
    """Recent counts, newest first."""
    counts = db.query(InventoryCount).order_by(desc(InventoryCount.id)).limit(limit).all()
    return [_count_summary(count) for count in counts]
