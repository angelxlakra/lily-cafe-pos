"""Staff, attendance marking, advances and monthly payslips.

The owner manages staff, settings, advances and pay, and marks or changes any day, future
days included. The admin at the counter marks today only, P or A, and can't change a saved
mark; they see only names, never salaries.
"""

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_owner, get_current_user, get_db
from app.core import access
from app.models.attendance_models import (
    ADMIN_STATUSES, PAY_TYPES, STATUSES, Attendance, AttendanceSettings, Payslip, Staff, StaffAdvance,
)
from app.schemas import TokenData
from app.utils import payroll

router = APIRouter()

MonthParam = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")


# ---------- Schemas ----------

class StaffIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    monthly_salary: Decimal = Field(..., ge=0, max_digits=10, decimal_places=2)
    pay_type: str = Field("monthly")
    hours_per_day: Decimal = Field(Decimal(8), gt=0, le=24, max_digits=4, decimal_places=2)
    overtime_rate: Decimal = Field(0, ge=0, max_digits=10, decimal_places=2)
    joined_on: date
    left_on: Optional[date] = None  # last working day

    @field_validator("pay_type")
    @classmethod
    def _pay_type(cls, v):
        if v not in PAY_TYPES:
            raise ValueError(f"pay_type must be one of {', '.join(PAY_TYPES)}")
        return v


class StaffPatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    monthly_salary: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)
    pay_type: Optional[str] = None
    hours_per_day: Optional[Decimal] = Field(None, gt=0, le=24, max_digits=4, decimal_places=2)
    overtime_rate: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)
    joined_on: Optional[date] = None
    left_on: Optional[date] = None

    @field_validator("pay_type")
    @classmethod
    def _pay_type(cls, v):
        if v is not None and v not in PAY_TYPES:
            raise ValueError(f"pay_type must be one of {', '.join(PAY_TYPES)}")
        return v


class SettingsIn(BaseModel):
    weekly_offs: list[int] = Field(default_factory=list, description="Monday = 0 … Sunday = 6")
    weekly_off_paid: bool = True
    paid_leaves_per_month: Decimal = Field(0, ge=0, le=31, max_digits=4, decimal_places=1)
    carry_over: bool = False

    @field_validator("weekly_offs")
    @classmethod
    def _days(cls, v):
        if any(d not in range(7) for d in v):
            raise ValueError("weekdays are 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))


class MarkIn(BaseModel):
    staff_id: int
    status: Optional[str] = None  # None clears the day
    overtime_hours: Decimal = Field(0, ge=0, le=24, max_digits=5, decimal_places=2)


class MarkDayIn(BaseModel):
    day: date
    rows: list[MarkIn]


class AdvanceIn(BaseModel):
    day: date
    amount: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=200)


class AdvancePatch(BaseModel):
    amount: Optional[Decimal] = Field(None, gt=0, max_digits=10, decimal_places=2)
    note: Optional[str] = Field(None, max_length=200)


class PayslipIn(BaseModel):
    repayment: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)
    overtime_pay: Optional[Decimal] = Field(None, ge=0, max_digits=10, decimal_places=2)


class PaidIn(BaseModel):
    paid_on: date


# ---------- Helpers ----------

def _settings(db: Session) -> AttendanceSettings:
    # One row per branch: the session filters the query and stamps the insert with its branch.
    row = db.query(AttendanceSettings).first()
    if row is None:
        row = AttendanceSettings(weekly_offs="", weekly_off_paid=True,
                                 paid_leaves_per_month=0, carry_over=False)
        db.add(row)
        db.commit()
    return row


def _offs(s: AttendanceSettings) -> set[int]:
    return {int(d) for d in s.weekly_offs.split(",") if d}


def _settings_out(s: AttendanceSettings) -> dict:
    return {"weekly_offs": sorted(_offs(s)), "weekly_off_paid": s.weekly_off_paid,
            "paid_leaves_per_month": str(s.paid_leaves_per_month), "carry_over": s.carry_over}


def _staff_out(s: Staff) -> dict:
    return {"id": s.id, "name": s.name, "phone": s.phone, "monthly_salary": str(s.monthly_salary),
            "pay_type": s.pay_type or "monthly", "hours_per_day": payroll._s(Decimal(s.hours_per_day or 8)),
            "overtime_rate": str(s.overtime_rate), "joined_on": s.joined_on.isoformat(),
            "left_on": s.left_on.isoformat() if s.left_on else None}


def _works_on(s: Staff, day: date) -> bool:
    return s.joined_on <= day and (s.left_on is None or day <= s.left_on)


def _check_dates(s: Staff) -> None:
    if s.left_on and s.left_on < s.joined_on:
        raise HTTPException(400, "The last working day can't be before the joining date.")


def _get_staff(db: Session, staff_id: int) -> Staff:
    staff = db.get(Staff, staff_id)
    if staff is None:
        raise HTTPException(404, "No such staff member.")
    return staff


def _ym(month: str) -> tuple[int, int]:
    y, m = month.split("-")
    return int(y), int(m)


def _slip(db: Session, staff_id: int, y: int, m: int) -> Optional[Payslip]:
    return db.query(Payslip).filter_by(staff_id=staff_id, year=y, month=m).first()


def _outstanding_before(db: Session, staff: Staff, y: int, m: int) -> Decimal:
    """Advances given up to the month's end, less repayments on earlier months' payslips."""
    end = payroll.month_days(y, m)[-1]
    given = db.query(func.coalesce(func.sum(StaffAdvance.amount), 0)).filter(
        StaffAdvance.staff_id == staff.id, StaffAdvance.day <= end).scalar()
    repaid = sum((p.repayment for p in db.query(Payslip).filter_by(staff_id=staff.id).all()
                  if (p.year, p.month) < (y, m)), Decimal(0))
    return Decimal(str(given)) - repaid


def _payslip(db: Session, staff: Staff, y: int, m: int) -> dict:
    row = _slip(db, staff.id, y, m)
    base = {"staff_id": staff.id, "name": staff.name, "month": f"{y:04d}-{m:02d}",
            "paid_on": row.paid_on.isoformat() if row and row.paid_on else None,
            "paid_by": row.paid_by if row else None}
    if row and row.paid_on and row.figures:
        return {**row.figures, **base}

    s = _settings(db)
    days = payroll.month_days(y, m)
    marks = {
        a.day: (a.status, a.overtime_hours)
        for a in db.query(Attendance).filter(
            Attendance.staff_id == staff.id, Attendance.day >= days[0], Attendance.day <= days[-1])
    }
    leaves_by_month: dict = {}
    for (d,) in db.query(Attendance.day).filter(
            Attendance.staff_id == staff.id, Attendance.status == "leave", Attendance.day < days[0]):
        leaves_by_month[(d.year, d.month)] = leaves_by_month.get((d.year, d.month), 0) + 1
    frozen = {(p.year, p.month): p.figures["leave_carry_out"]
              for p in db.query(Payslip).filter(Payslip.staff_id == staff.id, Payslip.paid_on.isnot(None))
              if p.figures}
    carry = payroll.carry_into(
        since=db.query(func.min(Attendance.day)).filter(Attendance.staff_id == staff.id).scalar(),
        year=y, month=m, leaves_per_month=s.paid_leaves_per_month,
        carry_over=s.carry_over, leaves_by_month=leaves_by_month, frozen_carry=frozen)
    repayment = row.repayment if row else Decimal(0)
    figures = payroll.compute(
        salary=staff.monthly_salary, joined_on=staff.joined_on, left_on=staff.left_on,
        year=y, month=m, marks=marks, weekly_offs=_offs(s), weekly_off_paid=s.weekly_off_paid,
        leaves_per_month=s.paid_leaves_per_month, carry_in=carry, carry_over=s.carry_over,
        repayment=repayment, overtime_pay=row.overtime_pay if row else Decimal(0), pay_type=staff.pay_type or "monthly",
        hours_per_day=Decimal(staff.hours_per_day or 8))
    before = _outstanding_before(db, staff, y, m)
    figures["advance_before"] = payroll._s(before)
    figures["advance_after"] = payroll._s(before - repayment)
    figures["joined_on"] = staff.joined_on.isoformat()
    figures["left_on"] = staff.left_on.isoformat() if staff.left_on else None
    return {**figures, **base}


def _locked(db: Session, staff_id: int, day: date) -> bool:
    row = _slip(db, staff_id, day.year, day.month)
    return bool(row and row.paid_on)


# ---------- Staff and settings (owner) ----------

@router.get("")
def list_staff(db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    return [_staff_out(s) for s in db.query(Staff).order_by(Staff.left_on.isnot(None), Staff.name)]


@router.post("", status_code=201)
def add_staff(data: StaffIn, db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    staff = Staff(**data.model_dump())
    _check_dates(staff)
    db.add(staff)
    db.commit()
    return _staff_out(staff)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    return _settings_out(_settings(db))


@router.put("/settings")
def put_settings(data: SettingsIn, db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    s = _settings(db)
    s.weekly_offs = ",".join(str(d) for d in data.weekly_offs)
    s.weekly_off_paid = data.weekly_off_paid
    s.paid_leaves_per_month = data.paid_leaves_per_month
    s.carry_over = data.carry_over
    db.commit()
    return _settings_out(s)


# ---------- Marking (any login) ----------

@router.get("/attendance")
def get_day(day: date, db: Session = Depends(get_db), _: TokenData = Depends(get_current_user)):
    marks = {a.staff_id: a for a in db.query(Attendance).filter(Attendance.day == day)}
    staff = [s for s in db.query(Staff).order_by(Staff.name)
             if s.id in marks or _works_on(s, day)]
    return {
        "day": day.isoformat(),
        "weekly_off": day.weekday() in _offs(_settings(db)),
        "rows": [{
            "staff_id": s.id, "name": s.name,
            "status": marks[s.id].status if s.id in marks else None,
            "overtime_hours": str(marks[s.id].overtime_hours) if s.id in marks else "0",
            "locked": _locked(db, s.id, day),
        } for s in staff],
    }


@router.put("/attendance")
def mark_day(data: MarkDayIn, db: Session = Depends(get_db), user: TokenData = Depends(get_current_user)):
    owner = access.is_owner(user)
    if not owner and data.day != access.business_today():
        raise HTTPException(403, "Only the owner can mark a day other than today.")
    for r in data.rows:
        staff = _get_staff(db, r.staff_id)
        if r.status is not None and r.status not in STATUSES:
            raise HTTPException(400, f"Status must be one of {', '.join(STATUSES)}.")
        if r.status is None and r.overtime_hours:
            raise HTTPException(400, f"Mark {staff.name} for the day before adding overtime.")
        if data.day < staff.joined_on:
            raise HTTPException(400, f"{staff.name} joined on {staff.joined_on:%d %b %Y}.")
        if staff.left_on and data.day > staff.left_on and r.status is not None:
            raise HTTPException(400, f"{staff.name}'s last working day was {staff.left_on:%d %b %Y}.")
        row = db.query(Attendance).filter_by(staff_id=staff.id, day=data.day).first()
        same = (row.status, row.overtime_hours) == (r.status, r.overtime_hours) if row else r.status is None
        if same:
            continue
        if not owner:
            if row is not None:
                raise HTTPException(403, f"{staff.name} is already marked. Only the owner can change it.")
            if r.status not in ADMIN_STATUSES:
                raise HTTPException(403, "Only the owner can mark this attendance status.")
            if r.overtime_hours:
                raise HTTPException(403, "Only the owner can mark overtime.")
        if _locked(db, staff.id, data.day):
            raise HTTPException(409, f"{staff.name}'s pay for this month is marked paid. Unmark it to change the days.")
        if r.status is None:
            db.delete(row)
        elif row is None:
            db.add(Attendance(staff_id=staff.id, day=data.day, status=r.status,
                              overtime_hours=r.overtime_hours, marked_by=user.username))
        else:
            row.status, row.overtime_hours, row.marked_by = r.status, r.overtime_hours, user.username
    db.commit()
    return get_day(data.day, db, user)


@router.get("/{staff_id}/month")
def get_staff_month(
    staff_id: int,
    month: str = MonthParam,
    db: Session = Depends(get_db),
    user: TokenData = Depends(get_current_user),
):
    """Per-staff whole-month sheet: every day of the month with attendance, OT, and (for owner) advances."""
    staff = _get_staff(db, staff_id)
    y, m = _ym(month)
    days = payroll.month_days(y, m)
    offs = _offs(_settings(db))
    today = access.business_today()
    slip = _slip(db, staff.id, y, m)
    locked = bool(slip and slip.paid_on)
    is_owner = access.is_owner(user)

    marks = {
        a.day: a
        for a in db.query(Attendance).filter(
            Attendance.staff_id == staff.id, Attendance.day >= days[0], Attendance.day <= days[-1]
        )
    }

    advances_by_day: dict[date, list[dict]] = {}
    advance_total = Decimal(0)
    if is_owner:
        for a in (
            db.query(StaffAdvance)
            .filter(StaffAdvance.staff_id == staff.id, StaffAdvance.day >= days[0], StaffAdvance.day <= days[-1])
            .order_by(StaffAdvance.day, StaffAdvance.id)
        ):
            advances_by_day.setdefault(a.day, []).append(_advance_out(a))
            advance_total += Decimal(a.amount)

    totals = {k: 0 for k in ("present", "absent", "double", "one_half", "half", "leave", "off")}
    ot_days = 0
    day_rows = []
    for d in days:
        mark = marks.get(d)
        status = mark.status if mark else None
        ot = Decimal(mark.overtime_hours) if mark else Decimal(0)
        if status in totals:
            totals[status] += 1
        ot_days += ot > 0
        # The admin marks today only, and only if it isn't marked yet.
        editable = (not locked) and _works_on(staff, d) and (is_owner or (d == today and mark is None))
        day_rows.append({
            "day": d.isoformat(),
            "weekday": d.weekday(),
            "weekly_off": d.weekday() in offs,
            "status": status,
            "overtime_hours": payroll._s(ot),
            "editable": editable,
            "advances": advances_by_day.get(d, []) if is_owner else [],
        })

    return {
        "staff_id": staff.id,
        "name": staff.name,
        "phone": staff.phone if is_owner else None,
        "pay_type": (staff.pay_type or "monthly") if is_owner else None,
        "monthly_salary": str(staff.monthly_salary) if is_owner else None,
        "joined_on": staff.joined_on.isoformat(),
        "left_on": staff.left_on.isoformat() if staff.left_on else None,
        "month": month,
        "locked": locked,
        "paid_on": slip.paid_on.isoformat() if slip and slip.paid_on else None,
        "totals": {
            **totals,
            "overtime_days": ot_days,
            "advance_total": payroll._s(advance_total) if is_owner else "0",
        },
        "days": day_rows,
    }


# ---------- Pay (owner) ----------

@router.get("/pay")
def month_pay(month: str = MonthParam, db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    y, m = _ym(month)
    days = payroll.month_days(y, m)
    marked = {sid for (sid,) in db.query(Attendance.staff_id).filter(
        Attendance.day >= days[0], Attendance.day <= days[-1]).distinct()}
    staff = [s for s in db.query(Staff).order_by(Staff.name)
             if s.id in marked or _slip(db, s.id, y, m)
             or (s.joined_on <= days[-1] and (s.left_on is None or s.left_on >= days[0]))]
    return [_payslip(db, s, y, m) for s in staff]


@router.get("/{staff_id}/payslip")
def get_payslip(staff_id: int, month: str = MonthParam, db: Session = Depends(get_db),
                _: TokenData = Depends(get_current_owner)):
    return _payslip(db, _get_staff(db, staff_id), *_ym(month))


def _open_slip(db: Session, staff: Staff, y: int, m: int) -> Payslip:
    row = _slip(db, staff.id, y, m)
    if row is None:
        row = Payslip(staff_id=staff.id, year=y, month=m, repayment=0)
        db.add(row)
    return row


@router.put("/{staff_id}/payslip")
def set_payslip(staff_id: int, data: PayslipIn, month: str = MonthParam,
                db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    """The owner's two figures on a payslip: advance repaid and overtime pay. Either may be left out."""
    staff = _get_staff(db, staff_id)
    y, m = _ym(month)
    if _locked(db, staff.id, date(y, m, 1)):
        raise HTTPException(409, "This month is marked paid. Unmark it to change the payslip.")
    if data.repayment is not None:
        owed = _outstanding_before(db, staff, y, m)
        if data.repayment > owed:
            raise HTTPException(400, f"Only ₹{payroll._s(owed)} of advances is outstanding.")
    row = _open_slip(db, staff, y, m)
    if data.repayment is not None:
        row.repayment = data.repayment
    if data.overtime_pay is not None:
        row.overtime_pay = data.overtime_pay
    db.commit()
    return _payslip(db, staff, y, m)


@router.post("/{staff_id}/payslip/paid")
def mark_paid(staff_id: int, data: PaidIn, month: str = MonthParam,
              db: Session = Depends(get_db), user: TokenData = Depends(get_current_owner)):
    staff = _get_staff(db, staff_id)
    y, m = _ym(month)
    if _locked(db, staff.id, date(y, m, 1)):
        raise HTTPException(409, "Already marked paid.")
    row = _open_slip(db, staff, y, m)
    db.flush()
    figures = _payslip(db, staff, y, m)
    for k in ("staff_id", "name", "month", "paid_on", "paid_by"):
        figures.pop(k)
    row.figures, row.paid_on, row.paid_by = figures, data.paid_on, user.username
    db.commit()
    return _payslip(db, staff, y, m)


@router.delete("/{staff_id}/payslip/paid")
def unmark_paid(staff_id: int, month: str = MonthParam,
                db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    staff = _get_staff(db, staff_id)
    y, m = _ym(month)
    row = _slip(db, staff.id, y, m)
    if row and row.paid_on:
        row.paid_on, row.paid_by, row.figures = None, None, None
        db.commit()
    return _payslip(db, staff, y, m)


# ---------- Advances (owner) ----------

def _advance_out(a: StaffAdvance) -> dict:
    return {"id": a.id, "day": a.day.isoformat(), "amount": str(a.amount), "note": a.note,
            "recorded_by": a.recorded_by}


@router.get("/{staff_id}/advances")
def list_advances(staff_id: int, db: Session = Depends(get_db), _: TokenData = Depends(get_current_owner)):
    staff = _get_staff(db, staff_id)
    given = db.query(StaffAdvance).filter_by(staff_id=staff.id).order_by(StaffAdvance.day.desc(), StaffAdvance.id.desc()).all()
    repaid = sum((p.repayment for p in db.query(Payslip).filter_by(staff_id=staff.id)), Decimal(0))
    return {"advances": [_advance_out(a) for a in given],
            "balance": payroll._s(sum((a.amount for a in given), Decimal(0)) - repaid)}


@router.post("/{staff_id}/advances", status_code=201)
def add_advance(staff_id: int, data: AdvanceIn, db: Session = Depends(get_db),
                user: TokenData = Depends(get_current_owner)):
    staff = _get_staff(db, staff_id)
    db.add(StaffAdvance(staff_id=staff.id, day=data.day, amount=data.amount,
                        note=(data.note or "").strip() or None, recorded_by=user.username))
    db.commit()
    return list_advances(staff.id, db, user)


@router.patch("/{staff_id}/advances/{advance_id}")
def edit_advance(
    staff_id: int,
    advance_id: int,
    data: AdvancePatch,
    db: Session = Depends(get_db),
    user: TokenData = Depends(get_current_owner),
):
    a = db.query(StaffAdvance).filter_by(id=advance_id, staff_id=staff_id).first()
    if a is None:
        raise HTTPException(404, "No such advance.")
    if data.amount is not None:
        repaid = sum((p.repayment for p in db.query(Payslip).filter_by(staff_id=staff_id)), Decimal(0))
        other_given = sum(
            (x.amount for x in db.query(StaffAdvance).filter_by(staff_id=staff_id) if x.id != advance_id),
            Decimal(0),
        )
        if other_given + data.amount < repaid:
            raise HTTPException(409, "Already repaid more than this on payslips. Lower the repayment first.")
        a.amount = data.amount
    if data.note is not None:
        a.note = data.note.strip() or None
    db.commit()
    return list_advances(staff_id, db, user)


@router.delete("/{staff_id}/advances/{advance_id}")
def delete_advance(staff_id: int, advance_id: int, db: Session = Depends(get_db),
                   user: TokenData = Depends(get_current_owner)):
    a = db.query(StaffAdvance).filter_by(id=advance_id, staff_id=staff_id).first()
    if a is None:
        raise HTTPException(404, "No such advance.")
    if Decimal(list_advances(staff_id, db, user)["balance"]) < a.amount:
        raise HTTPException(409, "Some of this advance is already repaid on a payslip. Change that repayment first.")
    db.delete(a)
    db.commit()
    return list_advances(staff_id, db, user)


@router.patch("/{staff_id}")
def edit_staff(staff_id: int, data: StaffPatch, db: Session = Depends(get_db),
               _: TokenData = Depends(get_current_owner)):
    staff = _get_staff(db, staff_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is None and k not in ("phone", "left_on"):
            raise HTTPException(400, f"{k} can't be empty.")
        setattr(staff, k, v)
    _check_dates(staff)
    db.commit()
    return _staff_out(staff)
