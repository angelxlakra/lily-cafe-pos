"""Morning Market Run endpoints: night-before split plan, mobile quantity checklist
(Market -> Mary's Kitchen -> Lily Cafe), and Daily Sheet itemized invoice pricing
that atomically posts Lily's full purchase and backfills Mary's linked transfer.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import current_branch, get_current_user, get_db
from app.core import access, business_day
from app.models.branch_models import StockTransfer
from app.models.inventory_models import InventoryItem, InventoryTransaction, TransactionType, Vendor
from app.models.market_run_models import MarketRun, MarketRunLine
from app.schemas import TokenData
from app.utils import price_history, pricing

router = APIRouter()

_CENT = Decimal("0.01")
_RATE = Decimal("0.0001")


def _require_lily(branch: str, action: str) -> None:
    if branch != "lily":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Only Lily Cafe can {action}.")


def _require_owner(user: TokenData, action: str) -> None:
    if not access.is_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Owner login required to {action}.")


class PlanLineIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    item_id: int
    planned_marys_qty: Decimal = Field(Decimal(0), ge=0, max_digits=10, decimal_places=2)
    planned_lily_qty: Decimal = Field(Decimal(0), ge=0, max_digits=10, decimal_places=2)
    is_fixed_price: bool = False
    note: Optional[str] = Field(None, max_length=300)


class PlanUpsertIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    note: Optional[str] = Field(None, max_length=300)
    lines: list[PlanLineIn] = Field(default_factory=list)


class PlanMergeIn(BaseModel):
    lines: list[PlanLineIn] = Field(..., min_length=1)


class DropMarysIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    actual_bought_qty: Optional[Decimal] = Field(None, gt=0, max_digits=10, decimal_places=2)
    actual_marys_qty: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=300)


class DeliverLilyIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    actual_bought_qty: Optional[Decimal] = Field(None, gt=0, max_digits=10, decimal_places=2)
    actual_lily_qty: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=300)


class PriceLineIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    total_amount: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    vendor_name: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = Field(None, max_length=300)


def _known_rate(db: Session, item: InventoryItem) -> Optional[Decimal]:
    prev = db.info.get("branch", "lily")
    db.info["branch"] = "lily"
    try:
        resolved = pricing.resolve_one(db, item).price
        return None if resolved is None else Decimal(resolved).quantize(_RATE)
    finally:
        db.info["branch"] = prev


def _line_out(
    line: MarketRunLine,
    transfers: dict[int, StockTransfer],
    suggested_rates: dict[int, Optional[Decimal]],
) -> dict:
    t = transfers.get(line.transfer_id) if line.transfer_id else None
    planned_total = Decimal(line.planned_marys_qty or 0) + Decimal(line.planned_lily_qty or 0)
    return {
        "id": line.id,
        "run_id": line.run_id,
        "item_id": line.item_id,
        "name": line.name,
        "unit": line.unit,
        "brand": line.brand,
        "vendor_name": line.vendor_name,
        "planned_marys_qty": line.planned_marys_qty,
        "planned_lily_qty": line.planned_lily_qty,
        "planned_total_qty": planned_total,
        "actual_bought_qty": line.actual_bought_qty,
        "actual_marys_qty": line.actual_marys_qty,
        "actual_lily_qty": line.actual_lily_qty,
        "status": line.status,
        "is_fixed_price": line.is_fixed_price,
        "unit_price": line.unit_price,
        "suggested_unit_price": suggested_rates.get(line.item_id),
        "total_amount": line.total_amount,
        "transfer_id": line.transfer_id,
        "transfer_status": t.status if t else None,
        "transfer_received_qty": t.quantity_received if t else None,
        "purchase_tx_id": line.purchase_tx_id,
        "note": line.note,
        "dropped_by": line.dropped_by,
        "dropped_at": line.dropped_at,
        "delivered_by": line.delivered_by,
        "delivered_at": line.delivered_at,
        "priced_by": line.priced_by,
        "priced_at": line.priced_at,
    }


def _run_out(db: Session, run: Optional[MarketRun], marys_only: bool) -> Optional[dict]:
    if run is None:
        return None
    lines = list(run.lines)
    if marys_only:
        lines = [
            ln for ln in lines
            if Decimal(ln.planned_marys_qty or 0) > 0 or Decimal(ln.actual_marys_qty or 0) > 0
        ]
    transfer_ids = [ln.transfer_id for ln in lines if ln.transfer_id]
    transfers = (
        {t.id: t for t in db.query(StockTransfer).filter(StockTransfer.id.in_(transfer_ids)).all()}
        if transfer_ids else {}
    )
    suggested_rates: dict[int, Optional[Decimal]] = {}
    if not marys_only and lines:
        item_ids = list({ln.item_id for ln in lines})
        prev = db.info.get("branch", "lily")
        db.info["branch"] = "lily"
        try:
            items = db.query(InventoryItem).filter(InventoryItem.id.in_(item_ids)).all()
            for it in items:
                resolved = pricing.resolve_one(db, it).price
                suggested_rates[it.id] = None if resolved is None else Decimal(resolved).quantize(_RATE)
        finally:
            db.info["branch"] = prev

    return {
        "id": run.id,
        "run_date": run.run_date,
        "status": run.status,
        "note": run.note,
        "created_by": run.created_by,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
        "lines": [_line_out(ln, transfers, suggested_rates) for ln in lines],
    }


def _make_line(db: Session, run_id: int, spec: PlanLineIn) -> MarketRunLine:
    if spec.planned_marys_qty + spec.planned_lily_qty <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Each planned item needs a quantity for Mary's Kitchen or Lily Cafe.",
        )
    item = db.get(InventoryItem, spec.item_id)
    if item is None or not item.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Item #{spec.item_id} not found.")
    vendor_name = None
    if item.default_vendor_id:
        v = db.get(Vendor, item.default_vendor_id)
        if v:
            vendor_name = v.name
    rate = _known_rate(db, item) if spec.is_fixed_price else None
    return MarketRunLine(
        run_id=run_id,
        item_id=item.id,
        name=item.name,
        unit=item.unit,
        brand=item.brand,
        vendor_name=vendor_name,
        planned_marys_qty=spec.planned_marys_qty,
        planned_lily_qty=spec.planned_lily_qty,
        is_fixed_price=spec.is_fixed_price,
        unit_price=rate,
        note=spec.note,
        status="planned",
    )


def _refresh_run_status(run: MarketRun) -> None:
    active = [ln for ln in run.lines if ln.status != "skipped"]
    if not active:
        run.status = "planned"
        run.completed_at = None
        return
    if all(ln.status == "priced" for ln in active):
        run.status = "completed"
        if run.completed_at is None:
            run.completed_at = business_day.utcnow()
    elif any(ln.status != "planned" for ln in active):
        run.status = "in_progress"
        run.completed_at = None
    else:
        run.status = "planned"
        run.completed_at = None


@router.get("/current")
def get_current_run(
    run_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Fetch a market run for `run_date` (defaults to today's IST business date)."""
    today = business_day.count_night()
    tomorrow = today + timedelta(days=1)
    target = run_date or today
    if not access.is_owner(current_user) and target not in (today, tomorrow):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Owner login required to view other days' runs.")
    run = db.query(MarketRun).filter(MarketRun.run_date == target).first()
    marys_only = branch == "mk"
    return {
        "run_date": target,
        "today": today,
        "tomorrow": tomorrow,
        "run": _run_out(db, run, marys_only=marys_only),
    }


@router.put("/{run_date}")
def upsert_run_plan(
    run_date: date,
    body: PlanUpsertIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Owner plans (or edits) the night-before split for `run_date`.

    Lines that have already been dropped, delivered, or priced are preserved so
    editing the plan never wipes out completed morning work.
    """
    _require_owner(current_user, "plan a morning market run")
    _require_lily(branch, "plan a morning market run")

    run = db.query(MarketRun).filter(MarketRun.run_date == run_date).first()
    if run is None:
        run = MarketRun(run_date=run_date, note=body.note, created_by=current_user.username)
        db.add(run)
        db.flush()
    else:
        run.note = body.note

    # Remove only untouched planned lines; keep in-progress / completed ones intact.
    in_progress_item_ids: set[int] = set()
    for existing in list(run.lines):
        if existing.status == "planned":
            db.delete(existing)
        else:
            in_progress_item_ids.add(existing.item_id)
    db.flush()

    seen: set[int] = set(in_progress_item_ids)
    for spec in body.lines:
        if spec.item_id in seen:
            continue
        seen.add(spec.item_id)
        db.add(_make_line(db, run.id, spec))

    db.flush()
    db.refresh(run)
    _refresh_run_status(run)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, marys_only=False)


@router.patch("/{run_date}")
def merge_run_plan(
    run_date: date,
    body: PlanMergeIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Add one vendor's items to the plan from Vendor orders, without rebuilding it.

    Only the items sent change: a quantity sets it, 0 takes the item off. The rest
    of the run, its note and anything already bought are left alone, so the chicken
    shop can be added after the vegetable market. Returns null if there is no run
    and nothing to add.
    """
    _require_owner(current_user, "plan a morning market run")
    _require_lily(branch, "plan a morning market run")

    specs = {spec.item_id: spec for spec in body.lines}
    wanted = {i for i, spec in specs.items() if spec.planned_marys_qty + spec.planned_lily_qty > 0}
    run = db.query(MarketRun).filter(MarketRun.run_date == run_date).first()
    if run is None:
        if not wanted:
            return None
        run = MarketRun(run_date=run_date, created_by=current_user.username)
        db.add(run)
        db.flush()

    done: set[int] = {ln.item_id for ln in run.lines if ln.status != "planned"}
    for line in list(run.lines):
        spec = specs.get(line.item_id)
        if spec is None or line.status != "planned":
            continue
        if line.item_id in wanted and line.item_id not in done:
            line.planned_marys_qty = spec.planned_marys_qty
            line.planned_lily_qty = spec.planned_lily_qty
            done.add(line.item_id)
        else:
            db.delete(line)
    for item_id in specs:
        if item_id in wanted and item_id not in done:
            db.add(_make_line(db, run.id, specs[item_id]))

    db.flush()
    db.refresh(run)
    _refresh_run_status(run)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, marys_only=False)


@router.post("/{run_id}/lines", status_code=status.HTTP_201_CREATED)
def add_run_line(
    run_id: int,
    body: PlanLineIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Add an unplanned/ad-hoc item during the morning run."""
    _require_lily(branch, "add an item to the morning run")
    run = db.get(MarketRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Market run not found.")
    line = _make_line(db, run.id, body)
    db.add(line)
    db.flush()
    db.refresh(run)
    _refresh_run_status(run)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, marys_only=False)


@router.patch("/lines/{line_id}/drop-marys")
def drop_at_marys(
    line_id: int,
    body: DropMarysIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Manager marks Stop 2 (Mary's Kitchen) dropped.

    Creates a linked StockTransfer (`status='sent'`) without deducting from Lily
    yet — Lily's full purchase + transfer out post together when the invoice is
    entered on Lily's Daily Sheet.
    """
    _require_lily(branch, "record a Mary's Kitchen drop")
    line = db.get(MarketRunLine, line_id)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Market run line not found.")
    if line.status == "priced":
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is already priced on the Daily Sheet.")

    planned_total = Decimal(line.planned_marys_qty or 0) + Decimal(line.planned_lily_qty or 0)
    bought = body.actual_bought_qty if body.actual_bought_qty is not None else (line.actual_bought_qty or planned_total)
    if body.actual_marys_qty > bought:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Mary's quantity ({body.actual_marys_qty} {line.unit}) cannot exceed bought quantity ({bought} {line.unit}).",
        )

    line.actual_bought_qty = bought
    line.actual_marys_qty = body.actual_marys_qty
    remainder = (bought - body.actual_marys_qty).quantize(_CENT)
    line.actual_lily_qty = remainder
    if body.note is not None:
        line.note = body.note or None
    line.dropped_by = current_user.username
    line.dropped_at = business_day.utcnow()

    item = db.get(InventoryItem, line.item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inventory item not found.")

    if body.actual_marys_qty > 0:
        if line.transfer_id is None:
            fixed_rate = line.unit_price if line.is_fixed_price else None
            t = StockTransfer(
                from_item_id=item.id,
                name=item.name,
                unit=item.unit,
                count_mode=item.count_mode,
                pack_size=item.pack_size,
                pack_unit=item.pack_unit,
                category_id=item.category_id,
                brand=item.brand,
                unit_price=fixed_rate,
                quantity_sent=body.actual_marys_qty,
                status="sent",
                note=line.note or f"Morning run ({line.run.run_date})",
                sent_by=current_user.username,
            )
            db.add(t)
            db.flush()
            line.transfer_id = t.id
        else:
            t = db.get(StockTransfer, line.transfer_id)
            if t is not None and t.status == "sent":
                t.quantity_sent = body.actual_marys_qty
    elif line.transfer_id is not None:
        t = db.get(StockTransfer, line.transfer_id)
        if t is not None and t.status == "sent":
            db.delete(t)
            line.transfer_id = None

    # If nothing remains for Lily (Mary's-only item), it's ready for invoicing immediately.
    if remainder == 0:
        line.status = "delivered_lily"
        line.delivered_by = current_user.username
        line.delivered_at = line.dropped_at
    elif line.status == "planned":
        line.status = "dropped_mk"

    _refresh_run_status(line.run)
    db.commit()
    db.refresh(line.run)
    return _run_out(db, line.run, marys_only=False)


@router.patch("/lines/{line_id}/deliver-lily")
def deliver_to_lily(
    line_id: int,
    body: DeliverLilyIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Manager marks Stop 3 (Lily Cafe) delivered so the line surfaces on Today's Daily Sheet."""
    _require_lily(branch, "mark delivery to Lily Cafe")
    line = db.get(MarketRunLine, line_id)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Market run line not found.")
    if line.status == "priced":
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is already priced on the Daily Sheet.")

    planned_total = Decimal(line.planned_marys_qty or 0) + Decimal(line.planned_lily_qty or 0)
    marys_qty = Decimal(line.actual_marys_qty if line.actual_marys_qty is not None else 0)
    bought = body.actual_bought_qty if body.actual_bought_qty is not None else (line.actual_bought_qty or planned_total)
    if body.actual_lily_qty is not None:
        lily_qty = body.actual_lily_qty
        bought = (marys_qty + lily_qty).quantize(_CENT)
    else:
        if bought < marys_qty:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Bought quantity ({bought} {line.unit}) cannot be less than Mary's drop ({marys_qty} {line.unit}).",
            )
        lily_qty = (bought - marys_qty).quantize(_CENT)

    if bought <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Total bought quantity must be greater than zero.")

    line.actual_bought_qty = bought
    line.actual_marys_qty = marys_qty
    line.actual_lily_qty = lily_qty
    if body.note is not None:
        line.note = body.note or None
    line.status = "delivered_lily"
    line.delivered_by = current_user.username
    line.delivered_at = business_day.utcnow()

    _refresh_run_status(line.run)
    db.commit()
    db.refresh(line.run)
    return _run_out(db, line.run, marys_only=False)


@router.post("/lines/{line_id}/price")
def price_run_line(
    line_id: int,
    body: PriceLineIn,
    db: Session = Depends(get_db),
    branch: str = Depends(current_branch),
    current_user: TokenData = Depends(get_current_user),
):
    """Enter the itemized invoice total on Lily's Daily Sheet.

    Atomically:
      1. Posts the full bought purchase (`+bought`) on Lily's Daily Sheet.
      2. Posts the linked `-marys_qty` transfer out of Lily (net Lily = `+lily_qty`).
      3. Backfills today's exact `unit_price` onto the linked StockTransfer and,
         if Mary's already received it, onto Mary's item price & transfer tx value.
    """
    _require_lily(branch, "price morning run invoices")
    line = db.get(MarketRunLine, line_id)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Market run line not found.")
    if line.status == "priced":
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is already priced.")

    planned_total = Decimal(line.planned_marys_qty or 0) + Decimal(line.planned_lily_qty or 0)
    bought = Decimal(line.actual_bought_qty if line.actual_bought_qty is not None else planned_total)
    marys_qty = Decimal(line.actual_marys_qty if line.actual_marys_qty is not None else line.planned_marys_qty or 0)
    if bought <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Bought quantity must be greater than zero.")
    if marys_qty > bought:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Mary's quantity exceeds bought quantity.")
    lily_qty = (bought - marys_qty).quantize(_CENT)

    item = db.get(InventoryItem, line.item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inventory item not found.")

    unit_price = (body.total_amount / bought).quantize(_RATE)
    now = business_day.utcnow()

    # Resolve vendor_id if a matching vendor exists.
    vendor_id = item.default_vendor_id
    if body.vendor_name:
        v = db.query(Vendor).filter(Vendor.name == body.vendor_name).first()
        if v:
            vendor_id = v.id
        line.vendor_name = body.vendor_name

    # 1. Full market purchase on Lily (exact cash outflow & daily sheet spend).
    prev_qty = Decimal(item.current_quantity or 0)
    item.current_quantity = prev_qty + bought
    after_purchase = Decimal(item.current_quantity)
    purchase_note = body.note or line.note or f"Morning market run ({line.run.run_date})"
    purchase_tx = InventoryTransaction(
        item_id=item.id,
        transaction_type=TransactionType.PURCHASE,
        quantity=after_purchase - prev_qty,
        total_amount=body.total_amount.quantize(_CENT),
        vendor_id=vendor_id,
        notes=purchase_note,
        recorded_by=current_user.username,
        previous_quantity=prev_qty,
        new_quantity=after_purchase,
        price_status=pricing.PRICE_APPROVED,
        price_reviewed_at=now,
    )
    db.add(purchase_tx)
    db.flush()

    # 2. Linked transfer out of Lily for Mary's share + exact invoice rate backfill.
    if marys_qty > 0:
        t: Optional[StockTransfer] = db.get(StockTransfer, line.transfer_id) if line.transfer_id else None
        if t is None:
            t = StockTransfer(
                from_item_id=item.id,
                name=item.name,
                unit=item.unit,
                count_mode=item.count_mode,
                pack_size=item.pack_size,
                pack_unit=item.pack_unit,
                category_id=item.category_id,
                brand=item.brand,
                unit_price=unit_price,
                quantity_sent=marys_qty,
                status="sent",
                note=line.note or f"Morning run ({line.run.run_date})",
                sent_by=line.dropped_by or current_user.username,
            )
            db.add(t)
            db.flush()
            line.transfer_id = t.id
        else:
            t.unit_price = unit_price

        # Deduct Mary's share from Lily now that the full purchase is in.
        before_out = Decimal(item.current_quantity)
        item.current_quantity = before_out - marys_qty
        after_out = Decimal(item.current_quantity)
        db.add(InventoryTransaction(
            item_id=item.id,
            transaction_type=TransactionType.TRANSFER,
            quantity=after_out - before_out,
            notes=f"To Mary's Kitchen (morning run, transfer #{t.id})",
            recorded_by=current_user.username,
            previous_quantity=before_out,
            new_quantity=after_out,
        ))

        # 3. If Mary's already confirmed receipt earlier, backfill its item price & transfer value.
        if t.status in ("received", "adjusted") and t.to_item_id is not None:
            received = Decimal(t.quantity_received or marys_qty)
            mk_value = (received * unit_price).quantize(_CENT)
            prev_branch = db.info.get("branch", "lily")
            db.info["branch"] = "mk"
            try:
                mk_item = db.get(InventoryItem, t.to_item_id)
                if mk_item is not None:
                    mk_item.price_amount = unit_price
                    mk_item.price_qty = Decimal(1)
                    mk_item.price_unit = t.unit
                mk_tx = (
                    db.query(InventoryTransaction)
                    .filter(
                        InventoryTransaction.item_id == t.to_item_id,
                        InventoryTransaction.transaction_type == TransactionType.TRANSFER,
                        InventoryTransaction.notes.like(f"%transfer #{t.id})%"),
                    )
                    .order_by(InventoryTransaction.id.desc())
                    .first()
                )
                if mk_tx is not None:
                    mk_tx.total_amount = mk_value
                    mk_tx.pack_count = received
            finally:
                db.info["branch"] = prev_branch

    line.actual_bought_qty = bought
    line.actual_marys_qty = marys_qty
    line.actual_lily_qty = lily_qty
    line.unit_price = unit_price
    line.total_amount = body.total_amount.quantize(_CENT)
    line.purchase_tx_id = purchase_tx.id
    line.status = "priced"
    line.priced_by = current_user.username
    line.priced_at = now
    if line.delivered_at is None:
        line.delivered_by = current_user.username
        line.delivered_at = now

    _refresh_run_status(line.run)
    db.commit()
    price_history.record(db, "purchase", current_user.username, detail=f"Morning run line #{line.id}")
    db.refresh(line.run)
    return _run_out(db, line.run, marys_only=False)
