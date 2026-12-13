"""
CRUD (Create, Read, Update, Delete) operations for Lily Cafe POS System.
Database operations for menu items, orders, payments, and categories.
"""

from datetime import datetime, date
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from app.models import models
from app.schemas import schemas
from app.core import settings_store
from app.core import business_day
from app.utils.rounding import round_down_to_rupee


# ============================================================================
# Category Operations
# ============================================================================


def get_categories(db: Session) -> List[models.Category]:
    """Get all categories."""
    return db.query(models.Category).all()


def get_category(db: Session, category_id: int) -> Optional[models.Category]:
    """Get a single category by ID."""
    return db.query(models.Category).filter(models.Category.id == category_id).first()


def create_category(db: Session, category: schemas.CategoryCreate) -> models.Category:
    """Create a new category."""
    db_category = models.Category(name=category.name)
    db.add(db_category)
    db.commit()
    db.refresh(db_category)
    return db_category


# ============================================================================
# Menu Item Operations
# ============================================================================


def get_menu_items(
    db: Session,
    available_only: bool = False,
    category_id: Optional[int] = None,
    search: Optional[str] = None
) -> List[models.MenuItem]:
    """
    Get menu items with optional filtering.

    Args:
        db: Database session
        available_only: If True, only return available items
        category_id: If provided, filter by category
        search: If provided, search in item name and description

    Returns:
        List of menu items
    """
    query = db.query(models.MenuItem)

    if available_only:
        query = query.filter(models.MenuItem.is_available == True)

    if category_id:
        query = query.filter(models.MenuItem.category_id == category_id)

    if search:
        # Search in both name and description (case-insensitive)
        search_term = f"%{search}%"
        query = query.filter(
            (models.MenuItem.name.ilike(search_term)) |
            (models.MenuItem.description.ilike(search_term))
        )

    return query.all()


def get_menu_item(db: Session, item_id: int) -> Optional[models.MenuItem]:
    """Get a single menu item by ID."""
    return db.query(models.MenuItem).filter(models.MenuItem.id == item_id).first()


def create_menu_item(db: Session, item: schemas.MenuItemCreate) -> models.MenuItem:
    """Create a new menu item."""
    db_item = models.MenuItem(**item.model_dump())
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item


def update_menu_item(
    db: Session, item_id: int, item: schemas.MenuItemUpdate
) -> Optional[models.MenuItem]:
    """Update an existing menu item."""
    db_item = get_menu_item(db, item_id)
    if not db_item:
        return None

    update_data = item.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_item, field, value)

    db_item.updated_at = business_day.utcnow()
    db.commit()
    db.refresh(db_item)
    return db_item


def delete_menu_item(db: Session, item_id: int) -> bool:
    """
    Soft delete a menu item (set is_available = False).

    Returns:
        True if item was deleted, False if not found
    """
    db_item = get_menu_item(db, item_id)
    if not db_item:
        return False

    db_item.is_available = False
    db.commit()
    return True


# ============================================================================
# Order Operations
# ============================================================================


def generate_order_number(db: Session) -> str:
    """
    Generate sequential order number in format: ORD-YYYYMMDD-####
    Example: ORD-20250130-0001

    Order numbers reset daily. The sequence increments for each order
    created on the same local business day.
    """
    today_str = business_day.business_today().strftime("%Y%m%d")

    # Get the last order created today, keyed on the order_number prefix.
    last_order = (
        db.query(models.Order)
        .filter(models.Order.order_number.like(f"ORD-{today_str}-%"))
        .order_by(models.Order.order_number.desc())
        .first()
    )

    if last_order and last_order.order_number.startswith(f"ORD-{today_str}-"):
        # Extract the sequence number and increment
        try:
            last_seq = int(last_order.order_number.split("-")[-1])
            new_seq = last_seq + 1
        except (ValueError, IndexError):
            # If parsing fails, start from 1
            new_seq = 1
    else:
        # First order of the day
        new_seq = 1

    return f"ORD-{today_str}-{new_seq:04d}"


def _get_orders_query(
    db: Session,
    status: Optional[models.OrderStatus] = None,
    table_number: Optional[int] = None,
    today_only: bool = False,
    date_str: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    exclude_active: bool = False,
):
    """
    Helper to build order query with filters.

    Args:
        exclude_active: If True and status is None, excludes ACTIVE orders (shows PAID + CANCELED)
    """
    query = db.query(models.Order)

    if status:
        query = query.filter(models.Order.status == status)
    elif exclude_active:
        # When no specific status requested but exclude_active is True,
        # show both PAID and CANCELED orders (exclude ACTIVE)
        query = query.filter(models.Order.status != models.OrderStatus.ACTIVE)

    if table_number:
        query = query.filter(models.Order.table_number == table_number)

    if today_only:
        query = query.filter(business_day.on_business_day(models.Order.created_at, business_day.business_today()))

    if date_str:
        try:
            from datetime import datetime
            filter_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            query = query.filter(business_day.on_business_day(models.Order.created_at, filter_date))
        except ValueError:
            raise ValueError(f"Invalid date format: {date_str}. Expected YYYY-MM-DD")

    if start_date:
        try:
            from datetime import datetime
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(business_day.on_or_after_business_day(models.Order.created_at, start))
        except ValueError:
            raise ValueError(f"Invalid start_date format: {start_date}. Expected YYYY-MM-DD")

    if end_date:
        try:
            from datetime import datetime
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(business_day.on_or_before_business_day(models.Order.created_at, end))
        except ValueError:
            raise ValueError(f"Invalid end_date format: {end_date}. Expected YYYY-MM-DD")

    return query


def get_orders(
    db: Session,
    status: Optional[models.OrderStatus] = None,
    table_number: Optional[int] = None,
    today_only: bool = False,
    date_str: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    exclude_active: bool = False,
) -> List[models.Order]:
    """
    Get all orders matching filters.
    """
    query = _get_orders_query(
        db, status, table_number, today_only, date_str, start_date, end_date, exclude_active
    )
    return query.order_by(models.Order.created_at.desc()).all()


def get_orders_paginated(
    db: Session,
    status: Optional[models.OrderStatus] = None,
    table_number: Optional[int] = None,
    today_only: bool = False,
    date_str: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
    exclude_active: bool = False,
) -> tuple[List[models.Order], int, int, dict]:
    """
    Get paginated orders matching filters.

    Returns:
        Tuple of (list of orders, total count, total revenue, payment breakdown)
    """
    query = _get_orders_query(
        db, status, table_number, today_only, date_str, start_date, end_date, exclude_active
    )
    total = query.count()
    
    # Calculate total revenue for the filtered period
    total_revenue = query.with_entities(func.sum(models.Order.total_amount)).scalar() or 0
    
    # Calculate payment breakdown for the filtered period
    # We need to join with Payment table and filter by the same criteria as orders
    breakdown_query = (
        db.query(
            models.Payment.payment_method,
            func.sum(models.Payment.amount).label("total")
        )
        .join(models.Order, models.Payment.order_id == models.Order.id)
    )
    
    # Apply the same filters as _get_orders_query manually since we need to filter on the joined Order table
    if status:
        breakdown_query = breakdown_query.filter(models.Order.status == status)
    if table_number:
        breakdown_query = breakdown_query.filter(models.Order.table_number == table_number)
    if today_only:
        breakdown_query = breakdown_query.filter(business_day.on_business_day(models.Order.created_at, business_day.business_today()))
    if date_str:
        try:
            from datetime import datetime
            filter_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            breakdown_query = breakdown_query.filter(business_day.on_business_day(models.Order.created_at, filter_date))
        except ValueError:
            pass
    if start_date:
        try:
            from datetime import datetime
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            breakdown_query = breakdown_query.filter(business_day.on_or_after_business_day(models.Order.created_at, start))
        except ValueError:
            pass
    if end_date:
        try:
            from datetime import datetime
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            breakdown_query = breakdown_query.filter(business_day.on_or_before_business_day(models.Order.created_at, end))
        except ValueError:
            pass
            
    breakdown_results = breakdown_query.group_by(models.Payment.payment_method).all()
    
    # Initialize breakdown with 0s
    payment_breakdown = {
        "cash": 0,
        "upi": 0,
        "card": 0
    }
    
    # Populate with actual values
    for method, amount in breakdown_results:
        if method in payment_breakdown:
            payment_breakdown[method] = amount or 0
            
    items = query.order_by(models.Order.created_at.desc()).offset(skip).limit(limit).all()
    return items, total, total_revenue, payment_breakdown


def get_order(db: Session, order_id: int) -> Optional[models.Order]:
    """Get a single order by ID with all related data."""
    return db.query(models.Order).filter(models.Order.id == order_id).first()


def get_active_order_for_table(db: Session, table_number: int) -> Optional[models.Order]:
    """
    Check if a table has an active order.

    Args:
        db: Database session
        table_number: Table number to check

    Returns:
        Active order if exists, None otherwise
    """
    return (
        db.query(models.Order)
        .filter(
            and_(
                models.Order.table_number == table_number,
                models.Order.status == models.OrderStatus.ACTIVE,
            )
        )
        .first()
    )


def create_order(db: Session, order: schemas.OrderCreate) -> tuple[models.Order, list[models.OrderItem]]:
    """
    Create a new order OR update existing active order (smart logic).

    This implements "upsert" behavior:
    - If table has an active order: Update it with new items
    - If table is empty: Create a new order

    This allows waiters to keep adding items to a table without worrying
    about whether to create or update.

    Args:
        db: Database session
        order: Order creation data

    Returns:
        Tuple of (order, new_items_only) where:
        - order: The created or updated order with all items
        - new_items_only: List of only the newly added OrderItems (for chit printing)

    Raises:
        ValueError: If any menu item is not found or not available
    """
    # Check if table already has an active order
    existing_order = get_active_order_for_table(db, order.table_number)

    if existing_order:
        # Update existing order: append new items or merge quantities for same items
        # Create a map of existing items by menu_item_id
        existing_items_map = {
            item.menu_item_id: item for item in existing_order.order_items
        }

        # Track new items for chit printing
        new_items_only = []

        # Process new items
        for item in order.items:
            # Get menu item
            menu_item = get_menu_item(db, item.menu_item_id)
            if not menu_item:
                raise ValueError(f"Menu item {item.menu_item_id} not found")
            if not menu_item.is_available:
                raise ValueError(f"Menu item '{menu_item.name}' is not available")

            # Check if this item already exists in the order
            if menu_item.id in existing_items_map:
                # Update quantity of existing item
                existing_item = existing_items_map[menu_item.id]
                old_quantity = existing_item.quantity
                existing_item.quantity += item.quantity
                existing_item.subtotal = existing_item.quantity * existing_item.unit_price
                # Reset served flag when adding more items (keep quantity_served count)
                existing_item.is_served = False

                # Create a virtual OrderItem for the NEW quantity only (for chit printing)
                new_item_chit = models.OrderItem(
                    order_id=existing_order.id,
                    menu_item_id=menu_item.id,
                    menu_item_name=menu_item.name,
                    quantity=item.quantity,  # Only the additional quantity
                    unit_price=menu_item.price,
                    subtotal=menu_item.price * item.quantity,
                    is_beverage=menu_item.is_beverage,
                    is_parcel=getattr(item, 'is_parcel', False),
                )
                new_items_only.append(new_item_chit)
            else:
                # Add new item to order
                item_subtotal = menu_item.price * item.quantity
                new_order_item = models.OrderItem(
                    order_id=existing_order.id,
                    menu_item_id=menu_item.id,
                    menu_item_name=menu_item.name,
                    quantity=item.quantity,
                    unit_price=menu_item.price,
                    subtotal=item_subtotal,
                    is_beverage=menu_item.is_beverage,
                    is_parcel=getattr(item, 'is_parcel', False),
                )
                db.add(new_order_item)
                new_items_only.append(new_order_item)

        # Recalculate totals from ALL items (old + new)
        db.flush()  # Flush to get updated items
        db.refresh(existing_order)  # Refresh to get all order_items

        subtotal = sum(item.subtotal for item in existing_order.order_items)
        gst_amount = int(subtotal * settings_store.get_float("app.gst_rate", 5.0) / 100)
        # Round down total to nearest rupee (customer-friendly, no paise)
        total_amount = round_down_to_rupee(subtotal + gst_amount)

        existing_order.subtotal = subtotal
        existing_order.gst_amount = gst_amount
        existing_order.total_amount = total_amount
        existing_order.updated_at = business_day.utcnow()

        # Update customer name if provided
        if order.customer_name:
            existing_order.customer_name = order.customer_name

        # Notes are per-round, not cumulative: a chit is printed for each round
        # of items, and it must carry the note the waiter typed for *this*
        # round. Assigning unconditionally means leaving the box empty clears
        # the previous note instead of reprinting it on the new chit.
        existing_order.notes = order.notes

        db.commit()
        db.refresh(existing_order)
        return existing_order, new_items_only

    else:
        # Create new order (all items are new)
        subtotal = 0
        order_items = []

        for item in order.items:
            # Get menu item
            menu_item = get_menu_item(db, item.menu_item_id)
            if not menu_item:
                raise ValueError(f"Menu item {item.menu_item_id} not found")
            if not menu_item.is_available:
                raise ValueError(f"Menu item '{menu_item.name}' is not available")

            # Calculate item subtotal
            item_subtotal = menu_item.price * item.quantity
            subtotal += item_subtotal

            # Create order item with snapshot data
            order_items.append(
                models.OrderItem(
                    menu_item_id=menu_item.id,
                    menu_item_name=menu_item.name,
                    quantity=item.quantity,
                    unit_price=menu_item.price,
                    subtotal=item_subtotal,
                    is_beverage=menu_item.is_beverage,
                    is_parcel=getattr(item, 'is_parcel', False),
                )
            )

        # Calculate GST
        gst_amount = int(subtotal * settings_store.get_float("app.gst_rate", 5.0) / 100)
        # Round down total to nearest rupee (customer-friendly, no paise)
        total_amount = round_down_to_rupee(subtotal + gst_amount)

        # Create order
        db_order = models.Order(
            order_number=generate_order_number(db),
            table_number=order.table_number,
            customer_name=order.customer_name,
            notes=order.notes,
            subtotal=subtotal,
            gst_amount=gst_amount,
            total_amount=total_amount,
            status=models.OrderStatus.ACTIVE,
            order_items=order_items,
        )

        db.add(db_order)
        db.commit()
        db.refresh(db_order)
        # For new orders, all items are new
        return db_order, db_order.order_items


def update_order(
    db: Session,
    order_id: int,
    order: schemas.OrderUpdate,
    edited_by: Optional[str] = None,
) -> Optional[models.Order]:
    """Update an existing order (status/metadata only)."""
    db_order = get_order(db, order_id)
    if not db_order:
        return None

    update_data = order.model_dump(exclude_unset=True)
    new_status = update_data.get("status")
    if new_status is not None and new_status != db_order.status:
        log_order_event(
            db, order_id, "status_changed",
            f"{db_order.status.value} \u2192 {getattr(new_status, 'value', new_status)}",
            edited_by,
        )
    for field, value in update_data.items():
        setattr(db_order, field, value)

    db_order.updated_at = business_day.utcnow()
    db.commit()
    db.refresh(db_order)
    return db_order


def admin_edit_order(
    db: Session,
    order_id: int,
    order_update: schemas.OrderItemsUpdate,
    edited_by: Optional[str] = None,
) -> Optional[models.Order]:
    """
    Admin function to edit order items and recalculate totals.

    This replaces all items in the order with the new items provided.
    Used by admin to fix order mistakes or make changes requested by customers.

    Args:
        db: Database session
        order_id: Order ID to edit
        order_update: New order items, optional customer name, and optional table number
        edited_by: Username of the staff member making the correction (audit trail)

    Returns:
        Updated order with new items, or None if order not found

    Raises:
        ValueError: If any menu item is not found or not available
        ValueError: If trying to move order to a table that already has an active order
    """
    db_order = get_order(db, order_id)
    if not db_order:
        return None

    # Validate table number change if provided
    if order_update.table_number is not None and order_update.table_number != db_order.table_number:
        # Check if the new table already has an active order
        existing_order = get_active_order_for_table(db, order_update.table_number)
        if existing_order:
            raise ValueError(
                f"Cannot move order to table {order_update.table_number}: "
                f"Table already has an active order (#{existing_order.order_number})"
            )
        # Update table number
        db_order.table_number = order_update.table_number

    # Create a map of existing items to preserve their served status
    # Key: menu_item_id, Value: quantity_served
    existing_items_status = {
        item.menu_item_id: item.quantity_served
        for item in db_order.order_items
    }

    # Log what this correction takes out before the old lines are deleted.
    # Quantities are summed per menu item because dine-in and parcel lines of
    # the same dish are separate rows.
    old_qty, old_served, old_line = {}, {}, {}
    for item in db_order.order_items:
        old_qty[item.menu_item_id] = old_qty.get(item.menu_item_id, 0) + item.quantity
        old_served[item.menu_item_id] = old_served.get(item.menu_item_id, 0) + item.quantity_served
        old_line[item.menu_item_id] = item
    new_qty = {}
    for item in order_update.items:
        new_qty[item.menu_item_id] = new_qty.get(item.menu_item_id, 0) + item.quantity
    for menu_item_id, before in old_qty.items():
        after = new_qty.get(menu_item_id, 0)
        if after < before:
            line = old_line[menu_item_id]
            db.add(models.OrderItemChange(
                order_id=db_order.id,
                menu_item_id=menu_item_id,
                menu_item_name=line.menu_item_name,
                unit_price=line.unit_price,
                old_quantity=before,
                new_quantity=after,
                quantity_served_at_change=old_served[menu_item_id],
                order_status_at_change=db_order.status.value,
                changed_by=edited_by,
            ))

    # Delete existing order items
    for old_item in db_order.order_items:
        db.delete(old_item)
    db.flush()  # Flush deletes before adding new items

    # Add new items
    subtotal = 0
    for item in order_update.items:
        # Get menu item
        menu_item = get_menu_item(db, item.menu_item_id)
        if not menu_item:
            raise ValueError(f"Menu item {item.menu_item_id} not found")
        if not menu_item.is_available:
            raise ValueError(f"Menu item '{menu_item.name}' is not available")

        # Calculate item subtotal
        item_subtotal = menu_item.price * item.quantity
        subtotal += item_subtotal

        # Determine served status from existing items
        quantity_served = 0
        is_served = False
        
        if menu_item.id in existing_items_status:
            old_qty_served = existing_items_status[menu_item.id]
            # Preserve served quantity, capped at new quantity
            quantity_served = min(old_qty_served, item.quantity)
            # Recalculate is_served
            is_served = quantity_served >= item.quantity

        # Create new order item
        new_order_item = models.OrderItem(
            order_id=db_order.id,
            menu_item_id=menu_item.id,
            menu_item_name=menu_item.name,
            quantity=item.quantity,
            quantity_served=quantity_served,
            unit_price=menu_item.price,
            subtotal=item_subtotal,
            is_beverage=menu_item.is_beverage,
            is_served=is_served,
            is_parcel=getattr(item, 'is_parcel', False),
        )
        db.add(new_order_item)

    # Recalculate totals
    gst_amount = int(subtotal * settings_store.get_float("app.gst_rate", 5.0) / 100)
    # Round down total to nearest rupee (customer-friendly, no paise)
    total_amount = round_down_to_rupee(subtotal + gst_amount)

    db_order.subtotal = subtotal
    db_order.gst_amount = gst_amount
    db_order.total_amount = total_amount
    db_order.updated_at = business_day.utcnow()

    # Update customer name if provided
    if order_update.customer_name:
        db_order.customer_name = order_update.customer_name

    log_order_event(db, db_order.id, "items_edited", "Order items edited", edited_by)

    # Audit trail - record who corrected the order and how often it has changed
    db_order.last_edited_at = business_day.utcnow()
    db_order.last_edited_by = edited_by
    db_order.edit_count = (db_order.edit_count or 0) + 1

    db.commit()
    db.refresh(db_order)
    return db_order


def log_order_event(
    db: Session, order_id: int, kind: str, detail: str, changed_by: Optional[str]
) -> None:
    """Add an audit event; committed with the caller's transaction."""
    db.add(models.OrderAuditEvent(
        order_id=order_id, kind=kind, detail=detail, changed_by=changed_by
    ))


def get_order_audit_events(db: Session, order_id: int) -> List[models.OrderAuditEvent]:
    """Corrections made to an order, oldest first."""
    return (
        db.query(models.OrderAuditEvent)
        .filter(models.OrderAuditEvent.order_id == order_id)
        .order_by(models.OrderAuditEvent.changed_at, models.OrderAuditEvent.id)
        .all()
    )


def _payment_summary(payments) -> str:
    return ", ".join(
        f"{p.payment_method.value} \u20b9{p.amount / 100:g}" for p in payments
    ) or "none"


def get_order_item_changes(db: Session, order_id: int) -> List[models.OrderItemChange]:
    """Items removed or reduced by corrections to an order, oldest first."""
    return (
        db.query(models.OrderItemChange)
        .filter(models.OrderItemChange.order_id == order_id)
        .order_by(models.OrderItemChange.changed_at, models.OrderItemChange.id)
        .all()
    )


def cancel_order(
    db: Session,
    order_id: int,
    canceled_by: Optional[str] = None,
    reason: Optional[str] = None,
) -> Optional[models.Order]:
    """
    Cancel an order (soft delete - sets status to CANCELED).

    Canceled orders remain in the database for record keeping.
    They are marked with CANCELED status and stay visible in order history,
    stamped with who canceled them and when, so a deletion is never silent.

    Args:
        db: Database session
        order_id: Order ID to cancel
        canceled_by: Username of the staff member canceling the order
        reason: Optional free-text reason shown in order history

    Returns:
        Canceled order, or None if order not found
    """
    db_order = get_order(db, order_id)
    if not db_order:
        return None

    # Allow canceling any order (including paid orders) for duplicate removal
    db_order.status = models.OrderStatus.CANCELED
    db_order.canceled_at = business_day.utcnow()
    db_order.canceled_by = canceled_by
    db_order.cancel_reason = reason
    db_order.updated_at = business_day.utcnow()
    db.commit()
    db.refresh(db_order)
    return db_order


def reopen_order(
    db: Session,
    order_id: int,
    reopened_by: Optional[str] = None,
) -> Optional[models.Order]:
    """Restore a canceled order back to active (or paid if it already has full payments)."""
    db_order = get_order(db, order_id)
    if not db_order:
        return None
    if db_order.status != models.OrderStatus.CANCELED:
        raise ValueError("Only canceled orders can be reopened")

    paid_total = sum(p.amount for p in db_order.payments) if db_order.payments else 0
    if db_order.payments and paid_total >= db_order.total_amount:
        new_status = models.OrderStatus.PAID
    else:
        existing_active = get_active_order_for_table(db, db_order.table_number)
        if existing_active:
            raise ValueError(
                f"Cannot reopen order: Table {db_order.table_number} already has an active order (#{existing_active.order_number})"
            )
        new_status = models.OrderStatus.ACTIVE

    db_order.status = new_status
    db_order.canceled_at = None
    db_order.canceled_by = None
    db_order.cancel_reason = None
    db_order.updated_at = business_day.utcnow()
    log_order_event(
        db,
        order_id,
        "reopened",
        f"Restored from canceled to {new_status.value}",
        reopened_by,
    )
    db.commit()
    db.refresh(db_order)
    return db_order


def update_order_item_served_status(
    db: Session, order_id: int, item_id: int, is_served: bool
) -> Optional[models.OrderItem]:
    """
    Update the served status of an order item.

    Args:
        db: Database session
        order_id: Order ID
        item_id: Order item ID
        is_served: True to mark as served, False to unmark

    Returns:
        Updated order item, or None if not found

    Raises:
        ValueError: If item doesn't belong to the specified order
    """
    # Get the order item
    order_item = db.query(models.OrderItem).filter(models.OrderItem.id == item_id).first()
    if not order_item:
        return None

    # Verify the item belongs to the specified order
    if order_item.order_id != order_id:
        raise ValueError(f"Order item {item_id} does not belong to order {order_id}")

    # Update the served status
    order_item.is_served = is_served
    db.commit()
    db.refresh(order_item)
    return order_item


def update_order_item_served_quantity(
    db: Session, order_id: int, item_id: int, quantity_to_serve: int
) -> Optional[models.OrderItem]:
    """
    Update the served quantity of an order item (supports partial serving).

    Args:
        db: Database session
        order_id: Order ID
        item_id: Order item ID
        quantity_to_serve: Number of items to add to quantity_served

    Returns:
        Updated order item, or None if not found

    Raises:
        ValueError: If item doesn't belong to order or quantity invalid
    """
    # Get the order item
    order_item = db.query(models.OrderItem).filter(models.OrderItem.id == item_id).first()
    if not order_item:
        return None

    # Verify the item belongs to the specified order
    if order_item.order_id != order_id:
        raise ValueError(f"Order item {item_id} does not belong to order {order_id}")

    # Validate quantity_to_serve
    if quantity_to_serve < 0:
        raise ValueError("Quantity to serve cannot be negative")

    # Update quantity_served (capped at total quantity)
    new_quantity_served = order_item.quantity_served + quantity_to_serve
    order_item.quantity_served = min(new_quantity_served, order_item.quantity)

    # Update is_served flag based on whether all items are served
    order_item.is_served = order_item.quantity_served >= order_item.quantity

    db.commit()
    db.refresh(order_item)
    return order_item


def set_order_item_served_quantity(
    db: Session, order_id: int, item_id: int, quantity_served: int
) -> Optional[models.OrderItem]:
    """
    Set the absolute served quantity of an order item.

    Args:
        db: Database session
        order_id: Order ID
        item_id: Order item ID
        quantity_served: Absolute number of items served (0 to total quantity)

    Returns:
        Updated order item, or None if not found

    Raises:
        ValueError: If item doesn't belong to order or quantity invalid
    """
    # Get the order item
    order_item = db.query(models.OrderItem).filter(models.OrderItem.id == item_id).first()
    if not order_item:
        return None

    # Verify the item belongs to the specified order
    if order_item.order_id != order_id:
        raise ValueError(f"Order item {item_id} does not belong to order {order_id}")

    # Validate quantity_served
    if quantity_served < 0:
        raise ValueError("Quantity served cannot be negative")

    if quantity_served > order_item.quantity:
        raise ValueError(f"Quantity served ({quantity_served}) cannot exceed total quantity ({order_item.quantity})")

    # Set the absolute quantity_served
    order_item.quantity_served = quantity_served

    # Update is_served flag based on whether all items are served
    order_item.is_served = order_item.quantity_served >= order_item.quantity

    db.commit()
    db.refresh(order_item)
    return order_item


# ============================================================================
# Payment Operations
# ============================================================================


def create_payment(
    db: Session, order_id: int, payment: schemas.PaymentCreate
) -> models.Payment:
    """
    Add a payment to an order.

    Args:
        db: Database session
        order_id: Order ID
        payment: Payment data

    Returns:
        Created payment

    Raises:
        ValueError: If order not found or payment amount invalid
    """
    order = get_order(db, order_id)
    if not order:
        raise ValueError(f"Order {order_id} not found")

    # Check if payment amount doesn't exceed remaining balance
    total_paid = sum(p.amount for p in order.payments)
    remaining = order.total_amount - total_paid

    if payment.amount > remaining:
        raise ValueError(
            f"Payment amount {payment.amount} exceeds remaining balance {remaining}"
        )

    db_payment = models.Payment(
        order_id=order_id,
        payment_method=payment.payment_method,
        amount=payment.amount,
    )

    db.add(db_payment)
    db.commit()
    db.refresh(db_payment)

    # If order is fully paid, mark as paid
    total_paid += payment.amount
    if total_paid >= order.total_amount:
        order.status = models.OrderStatus.PAID
        order.updated_at = business_day.utcnow()
        db.commit()

    return db_payment


def get_payments_for_order(db: Session, order_id: int) -> List[models.Payment]:
    """Get all payments for an order."""
    return db.query(models.Payment).filter(models.Payment.order_id == order_id).all()

def create_payments_batch(
    db: Session, order_id: int, payments: List[schemas.PaymentCreate]
) -> List[models.Payment]:
    """
    Add multiple payments to an order atomically (for split payments).

      This is the preferred way to handle split payments as it:
      1. Validates the total equals order amount BEFORE creating any payments
      2. Creates all payments in a single transaction (atomic)
      3. Marks order as paid only if total matches exactly

      Args:
          db: Database session
          order_id: Order ID
          payments: List of payments to create

      Returns:
          List of created payments

      Raises:
          ValueError: If order not found, total doesn't match, or validation fails
    """

    order = get_order(db, order_id)

    if not order:
        raise ValueError(f"Order {order_id} not found")
    

    if order.status == models.OrderStatus.PAID:
        raise ValueError("Order is already paid")

    existing_total = sum(p.amount for p in order.payments)

    new_payments_total = sum(p.amount for p in payments)

    total_after = existing_total + new_payments_total

    if total_after != order.total_amount:
        raise ValueError(
            f"Payment total {total_after} does not match order total {order.total_amount}. "
            f"Expected {order.total_amount - existing_total} more to complete payment"
        )

    created_payments = []
    for payment in payments:
        db_payment = models.Payment(
            order_id=order_id,
            payment_method=payment.payment_method,
            amount=payment.amount
        )
        db.add(db_payment)
        created_payments.append(db_payment)
    

    order.status = models.OrderStatus.PAID
    order.updated_at = business_day.utcnow()

    db.commit()

    for payment in created_payments:
        db.refresh(payment)
    db.refresh(order)

    return created_payments


def replace_order_payments(
    db: Session,
    order_id: int,
    payments: List[schemas.PaymentCreate],
    edited_by: Optional[str] = None,
) -> List[models.Payment]:
    """
    Replace all payments for an order (used to edit payment methods).

    Deletes existing payments and creates new ones. Validates that:
    1. Order exists and is paid
    2. New payment total matches order total

    Args:
        db: Database session
        order_id: Order ID
        payments: List of new payments to replace existing ones
        edited_by: Username of the staff member making the correction (audit trail)

    Returns:
        List of created payments

    Raises:
        ValueError: If order not found, not paid, or total doesn't match
    """
    order = get_order(db, order_id)

    if not order:
        raise ValueError(f"Order {order_id} not found")

    if order.status != models.OrderStatus.PAID:
        raise ValueError("Can only edit payments for paid orders")

    # Validate new payment total matches order total
    new_payments_total = sum(p.amount for p in payments)

    if new_payments_total != order.total_amount:
        raise ValueError(
            f"Payment total {new_payments_total} does not match order total {order.total_amount}"
        )

    log_order_event(
        db, order_id, "payments_changed",
        f"{_payment_summary(order.payments)} \u2192 {_payment_summary(payments)}",
        edited_by,
    )

    # Delete existing payments
    db.query(models.Payment).filter(models.Payment.order_id == order_id).delete()

    # Create new payments
    created_payments = []
    for payment in payments:
        db_payment = models.Payment(
            order_id=order_id,
            payment_method=payment.payment_method,
            amount=payment.amount
        )
        db.add(db_payment)
        created_payments.append(db_payment)

    # Update order timestamp and audit trail
    order.updated_at = business_day.utcnow()
    order.last_edited_at = business_day.utcnow()
    order.last_edited_by = edited_by
    order.edit_count = (order.edit_count or 0) + 1

    db.commit()

    # Refresh all objects
    for payment in created_payments:
        db.refresh(payment)
    db.refresh(order)

    return created_payments


# ============================================================================
# Inventory Category CRUD Operations
# ============================================================================

