"""
Order and payment endpoints for Lily Cafe POS System.
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from io import BytesIO

from app import schemas, crud
from app.models.models import OrderStatus
from app.api.deps import get_db, get_current_user, get_current_owner, get_optional_user
from app.core import access
from app.utils.pdf_generator import generate_receipt
from app.utils.printer import print_receipt
from app.utils.print_queue import enqueue_chit_jobs
from app.core.config import settings
from app.core import settings_store

router = APIRouter()
logger = logging.getLogger(__name__)


# ============================================================================
# Order Routes
# ============================================================================


@router.get("/active", response_model=List[schemas.Order])
def list_active_orders(db: Session = Depends(get_db)):
    """
    Get all active (unpaid) orders.

    This endpoint is used by waiters to see all ongoing orders across all tables.
    """
    return crud.get_orders(db, status=OrderStatus.ACTIVE)


@router.get("", response_model=List[schemas.Order])
def list_orders(
    status: Optional[OrderStatus] = None,
    table_number: Optional[int] = None,
    today_only: bool = False,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """
    Get all orders with optional filtering.

    Query parameters:
    - status: Filter by order status (active, completed, cancelled)
    - table_number: Filter by table number
    - today_only: Only show today's orders (default: false)

    Requires authentication. The admin login is always scoped to today —
    only the owner can list orders from previous days.
    """
    if not access.is_owner(current_user):
        today_only = True

    return crud.get_orders(
        db, status=status, table_number=table_number, today_only=today_only
    )


@router.get("/history", response_model=schemas.PaginatedOrders)
def get_order_history(
    date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[OrderStatus] = None,
    page: int = 1,
    size: int = 50,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """
    Get order history with optional date filtering and pagination.

    Query parameters:
    - date: Filter by specific date (legacy support)
    - start_date: Start date (YYYY-MM-DD)
    - end_date: End date (YYYY-MM-DD)
    - status: Filter by order status (if not specified, shows PAID and CANCELED orders)
    - page: Page number (default: 1)
    - size: Items per page (default: 50)

    Requires authentication. The admin login may only read the current day;
    requesting any other date returns 403. The owner login has no date limit.
    """
    try:
        # Legacy support: if `date` is provided, treat it as start=end
        if date and not start_date and not end_date:
            start_date = date
            end_date = date

        # Role-based date window: admin is limited to today, owner is not.
        start_date, end_date = access.restrict_history_range(
            current_user, start_date, end_date
        )

        skip = (page - 1) * size

        items, total, total_revenue, payment_breakdown = crud.get_orders_paginated(
            db,
            status=status,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=size,
            exclude_active=True,  # Show PAID and CANCELED orders, exclude ACTIVE
        )
        
        pages = (total + size - 1) // size if size > 0 else 0
        
        return {
            "items": items,
            "total": total,
            "page": page,
            "size": size,
            "pages": pages,
            "total_revenue": total_revenue,
            "payment_breakdown": payment_breakdown
        }
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get("/{order_id}", response_model=schemas.Order)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[schemas.TokenData] = Depends(get_optional_user),
):
    """
    Get a single order by ID.

    Active orders stay readable without a login so the waiter screens keep
    working. Anything already billed or canceled needs a login, and the admin
    login can only reach orders from the current day.
    """
    order = crud.get_order(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.ACTIVE:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        access.require_order_visible(current_user, order)

    return order


@router.post(
    "",
    response_model=schemas.Order,
    status_code=status.HTTP_201_CREATED,
)
def create_order(order: schemas.OrderCreate, db: Session = Depends(get_db)):
    """
    Create a new order.

    If PRINTER_ENABLED=true, automatically prints an order chit (kitchen ticket)
    with table number, items, and space for handwritten notes.

    NOTE: When updating an existing order (adding items to a table with active order),
    only the NEW items are printed on the chit, not the previous items.
    """
    try:
        # create_order returns (order, new_items_only)
        new_order, new_items = crud.create_order(db, order)

        # Enqueue chit print jobs for the relay agent
        try:
            job_count = enqueue_chit_jobs(db, new_order, new_items)
            if job_count:
                logger.info(f"Queued {job_count} print job(s) for table {int(new_order.table_number)}")
        except Exception as e:
            # Never fail the order because of a print queue error
            logger.error(f"Error queuing print jobs: {e}")

        return new_order
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{order_id}", response_model=schemas.Order)
def update_order(
    order_id: int,
    order: schemas.OrderUpdate,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """
    Update an order's status or customer name.

    Requires authentication. An order that has been billed or canceled can
    only be changed by the owner — otherwise the reception admin could flip a
    canceled order back to paid and erase the cancellation from the records.
    """
    existing_order = crud.get_order(db, order_id)
    if not existing_order:
        raise HTTPException(status_code=404, detail="Order not found")

    access.require_order_visible(current_user, existing_order)

    if existing_order.status != OrderStatus.ACTIVE:
        access.require_owner(
            current_user, "change an order after the bill has been generated"
        )

    updated_order = crud.update_order(db, order_id, order, edited_by=current_user.username)
    if not updated_order:
        raise HTTPException(status_code=404, detail="Order not found")
    return updated_order


@router.get("/{order_id}/item-changes", response_model=List[schemas.OrderItemChange])
def get_order_item_changes(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """Items removed or reduced after the order was taken. Owner only."""
    access.require_owner(current_user, "see the items removed from an order")
    if not crud.get_order(db, order_id):
        raise HTTPException(status_code=404, detail="Order not found")
    return crud.get_order_item_changes(db, order_id)


@router.get("/{order_id}/audit", response_model=List[schemas.OrderAuditEvent])
def get_order_audit(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """Every correction made to the order, by whom. Owner only."""
    access.require_owner(current_user, "see the change history of an order")
    if not crud.get_order(db, order_id):
        raise HTTPException(status_code=404, detail="Order not found")
    return crud.get_order_audit_events(db, order_id)


@router.put("/{order_id}", response_model=schemas.Order)
def admin_edit_order(
    order_id: int,
    order_update: schemas.OrderItemsUpdate,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """
    Endpoint to edit order items and recalculate totals.

    Requires authentication. Replaces all items in the order.
    Used to fix order mistakes or handle customer change requests.

    The admin login may correct an order while it is still open (ACTIVE).
    Once the bill has been generated the order is locked: only the owner
    login can change a billed order.
    """
    existing_order = crud.get_order(db, order_id)
    if not existing_order:
        raise HTTPException(status_code=404, detail="Order not found")

    access.require_order_visible(current_user, existing_order)

    if existing_order.status != OrderStatus.ACTIVE:
        access.require_owner(
            current_user, "change an order after the bill has been generated"
        )

    try:
        updated_order = crud.admin_edit_order(
            db, order_id, order_update, edited_by=current_user.username
        )
        if not updated_order:
            raise HTTPException(status_code=404, detail="Order not found")

        return updated_order
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{order_id}")
def cancel_order(
    order_id: int,
    body: Optional[schemas.OrderCancelRequest] = None,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user),
):
    """
    Cancel an order (soft delete).

    Requires authentication. Sets order status to CANCELED and stamps the
    order with who canceled it and when, so the cancellation stays visible
    in order history instead of the order simply disappearing.

    The admin login may cancel an order that is still open. Voiding an order
    whose bill has already been generated requires the owner login.
    """
    existing_order = crud.get_order(db, order_id)
    if not existing_order:
        raise HTTPException(status_code=404, detail="Order not found")

    access.require_order_visible(current_user, existing_order)

    if existing_order.status == OrderStatus.PAID:
        access.require_owner(
            current_user, "void an order after the bill has been generated"
        )

    try:
        canceled_order = crud.cancel_order(
            db,
            order_id,
            canceled_by=current_user.username,
            reason=body.reason if body else None,
        )
        if not canceled_order:
            raise HTTPException(status_code=404, detail="Order not found")
        return {"message": "Order canceled successfully", "order_id": order_id}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{order_id}/reopen", response_model=schemas.Order)
def reopen_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_owner),
):
    """Restore a canceled order back to active (or paid). Owner only."""
    try:
        restored = crud.reopen_order(db, order_id, reopened_by=current_user.username)
        if not restored:
            raise HTTPException(status_code=404, detail="Order not found")
        return restored
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/table/{table_number}/active", response_model=Optional[schemas.Order])
def get_active_table_order(table_number: int, db: Session = Depends(get_db)):
    """Check if a table has an active order."""
    order = crud.get_active_order_for_table(db, table_number)
    return order


# ============================================================================
# Order Item Routes (for marking items as served)
# ============================================================================


@router.patch("/{order_id}/items/{item_id}/served")
def update_item_served_status(
    order_id: int,
    item_id: int,
    quantity_to_serve: int,
    db: Session = Depends(get_db),
):
    """
    Update the served quantity of an order item.

    Used by admin to track how many items have been served to customers.
    Supports partial serving (e.g., serving 2 out of 5 items).

    Args:
        order_id: The order ID
        item_id: The order item ID
        quantity_to_serve: Number of items to mark as served (adds to current quantity_served)

    Returns:
        Success message with updated item info
    """
    try:
        updated_item = crud.update_order_item_served_quantity(db, order_id, item_id, quantity_to_serve)
        if not updated_item:
            raise HTTPException(status_code=404, detail="Order item not found")
        return {
            "message": "Item served quantity updated successfully",
            "item_id": item_id,
            "quantity_served": updated_item.quantity_served,
            "is_served": updated_item.is_served
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/{order_id}/items/{item_id}/served-quantity")
def set_item_served_quantity(
    order_id: int,
    item_id: int,
    quantity_served: int,
    db: Session = Depends(get_db),
):
    """
    Set the absolute served quantity of an order item.

    Used by admin to edit/correct the number of items served.
    Unlike PATCH /served which adds to the current value, this sets the absolute value.

    Args:
        order_id: The order ID
        item_id: The order item ID
        quantity_served: The absolute number of items served (0 to total quantity)

    Returns:
        Success message with updated item info
    """
    try:
        updated_item = crud.set_order_item_served_quantity(db, order_id, item_id, quantity_served)
        if not updated_item:
            raise HTTPException(status_code=404, detail="Order item not found")
        return {
            "message": "Item served quantity set successfully",
            "item_id": item_id,
            "quantity_served": updated_item.quantity_served,
            "is_served": updated_item.is_served
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============================================================================
# Payment Routes (nested under orders)
# ============================================================================


@router.post(
    "/{order_id}/payments",
    response_model=schemas.Payment,
    status_code=status.HTTP_201_CREATED,
)
def create_payment(
    order_id: int,
    payment: schemas.PaymentCreate,
    db: Session = Depends(get_db),
):
    """Add a payment to an order."""
    try:
        return crud.create_payment(db, order_id, payment)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/{order_id}/payments", response_model=List[schemas.Payment])
def get_order_payments(order_id: int, db: Session = Depends(get_db)):
    """Get all payments for an order."""
    return crud.get_payments_for_order(db, order_id)


@router.post(
    "/{order_id}/payments/batch", 
    response_model=List[schemas.Payment],
    status_code=status.HTTP_201_CREATED
)
def create_payments_batch(
    order_id: int,
    payment_batch: schemas.PaymentBatchCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Add multiple payments to an order at once (split payment support).

      This endpoint is preferred for completing orders with split payments as it:
      - Validates total payments equal order total before creating any payments
      - Creates all payments atomically (all-or-nothing)
      - Automatically marks order as paid when complete

      Requires authentication (admin/cashier only).

      Example request:
      {
          "payments": [
              {"payment_method": "upi", "amount": 20000},
              {"payment_method": "cash", "amount": 3600}
          ]
      }
    """

    try:
        return crud.create_payments_batch(db, order_id, payment_batch.payments)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put(
    "/{order_id}/payments",
    response_model=List[schemas.Payment],
)
def update_order_payments(
    order_id: int,
    payment_batch: schemas.PaymentBatchCreate,
    db: Session = Depends(get_db),
    current_user: schemas.TokenData = Depends(get_current_user)
):
    """
    Replace all payments for an order (edit payment methods).

    Corrects how a bill was tendered — the customer says UPI, the bill is
    generated, then they hand over half in cash. The reception admin handles
    this at the counter, so it does not require the owner.

    What stops this from being a way to move money: the new payments must sum
    to the order total, so only the *split across methods* can change, never
    the amount collected. Changing the amount means changing the order itself,
    which stays owner-only once a bill exists.

    - Deletes all existing payments
    - Creates new payments with provided methods
    - Validates total matches order total (rejects anything else)
    - Records who made the change on the order's audit trail
    - Admin is still limited to the current day; correcting a previous day's
      bill needs the owner login

    Example request:
    {
        "payments": [
            {"payment_method": "cash", "amount": 11800},
            {"payment_method": "upi", "amount": 11800}
        ]
    }
    """
    existing_order = crud.get_order(db, order_id)
    if not existing_order:
        raise HTTPException(status_code=404, detail="Order not found")

    access.require_order_visible(current_user, existing_order)

    try:
        return crud.replace_order_payments(
            db, order_id, payment_batch.payments, edited_by=current_user.username
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/{order_id}/receipt")
def generate_receipt_endpoint(
    order_id: int,
    auto_print: bool = False,
    db: Session = Depends(get_db)
):
    """
    Generate and return a PDF receipt for a paid order.

      Query Parameters:
          auto_print: If true, automatically print to configured thermal printer (default: false)

      Returns:
          PDF file formatted for 80mm thermal printer

      The receipt includes:
      - Restaurant details and GSTIN
      - Order number, table, date/time
      - All items with quantities and prices
      - Subtotal, GST breakdown, total
      - Payment methods used

    Note: This endpoint does NOT require authentication so waiters
    can print receipts without admin login.

    When auto_print=true:
    - Requires PRINTER_ENABLED=true in .env
    - Requires valid printer configuration (PRINTER_TYPE, etc.)
    - Will attempt to print to thermal printer automatically
    - PDF is still returned regardless of print success/failure
    """

    order = crud.get_order(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.PAID:
        raise HTTPException(
            status_code=400,
            detail="Cannot generate receipt for unpaid order"
        )

    if not order.payments:
        raise HTTPException(
            status_code=400,
            detail="Cannot generate receipt - no payment found!"
        )

    # Auto-print if requested and printer is enabled
    if auto_print and settings.PRINTER_ENABLED:
        try:
            print_success = print_receipt(order)
            if print_success:
                print("✓ Receipt printed successfully")
            else:
                print("⚠ Print attempt failed - check printer configuration")
        except Exception as e:
            # Log error but don't fail the request - still return PDF
            print(f"⚠ Print error: {e}")

    # Generate PDF (always return PDF regardless of print status)
    pdf_buffer = BytesIO()
    # Use configured paper size (either "58mm" or "80mm")
    paper_size = settings_store.get("receipt.paper_size", "80mm")
    if paper_size not in ["58mm", "80mm"]:
        paper_size = "80mm"  # Default to 80mm if invalid
    generate_receipt(order, pdf_buffer, paper_size=paper_size)
    pdf_buffer.seek(0)

    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=receipt-{order.order_number}.pdf"
        }
    )





