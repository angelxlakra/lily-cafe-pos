"""A month's pay from its attendance marks. Pure Decimal maths; nothing here touches the database.

Day rate = monthly salary ÷ days in that month, never rounded. Present = 1 day, half day = ½,
absent = 0, leave paid while the allowance (this month's plus any carried over) lasts, weekly off
paid or not per the settings. Overtime = hours × the staff member's ₹/hour. Only the net is
rounded, to the rupee, half up. Days before joining or after the last working day don't count.
"""

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
PAISE = Decimal("0.01")


def _s(value: Decimal) -> str:
    """A Decimal for JSON, trailing zeros dropped (1.50 → "1.5", 2.00 → "2")."""
    return format(value.normalize(), "f")


def month_days(year: int, month: int) -> list[date]:
    first = date(year, month, 1)
    return [first + timedelta(days=i) for i in range(calendar.monthrange(year, month)[1])]


def compute(
    *,
    salary: Decimal,
    overtime_rate: Decimal,
    joined_on: date,
    left_on: date | None = None,
    year: int,
    month: int,
    marks: dict,  # date → (status, overtime hours)
    weekly_offs: set,  # Python weekdays, Monday = 0
    weekly_off_paid: bool,
    leaves_per_month: Decimal,
    carry_in: Decimal,
    carry_over: bool,
    repayment: Decimal,
    pay_type: str = "monthly",
    hours_per_day: Decimal = Decimal(8),
) -> dict:
    days = month_days(year, month)
    shift_hours = Decimal(hours_per_day) if Decimal(hours_per_day) > ZERO else Decimal(8)
    if pay_type == "daily":
        day_rate = Decimal(salary)
        hourly_rate = day_rate / shift_hours
    elif pay_type == "hourly":
        hourly_rate = Decimal(salary)
        day_rate = hourly_rate * shift_hours
    else:
        day_rate = Decimal(salary) / len(days)
        hourly_rate = day_rate / shift_hours
    eff_ot_rate = Decimal(overtime_rate) if Decimal(overtime_rate) > ZERO else hourly_rate

    allowance = Decimal(leaves_per_month) + carry_in
    left = allowance
    counts = {k: ZERO for k in (
        "present", "double", "one_half", "half", "absent", "leave_paid", "leave_unpaid", "off_paid", "off_unpaid", "unmarked"
    )}
    paid_days = ZERO
    ot_hours = ZERO
    leave_used = ZERO

    for d in days:
        if d < joined_on or (left_on and d > left_on):
            continue
        status, hours = marks.get(d, (None, ZERO))
        ot_hours += Decimal(hours or 0)
        if status is None and d.weekday() in weekly_offs:
            status = "off"  # the declared weekly off needs no mark
        if status == "present":
            counts["present"] += 1
            paid_days += 1
        elif status == "double":
            counts["double"] += 1
            paid_days += Decimal(2)
        elif status == "one_half":
            counts["one_half"] += 1
            paid_days += Decimal("1.5")
        elif status == "half":
            counts["half"] += 1
            paid_days += Decimal("0.5")
        elif status == "absent":
            counts["absent"] += 1
        elif status == "leave":
            leave_used += 1
            paid = min(Decimal(1), max(left, ZERO))  # an allowance of 1½ pays half the second leave
            left -= paid
            paid_days += paid
            counts["leave_paid"] += paid
            counts["leave_unpaid"] += 1 - paid
        elif status == "off":
            if weekly_off_paid:
                counts["off_paid"] += 1
                paid_days += 1
            else:
                counts["off_unpaid"] += 1
        else:
            counts["unmarked"] += 1

    gross = day_rate * paid_days
    overtime = ot_hours * eff_ot_rate
    net = (gross + overtime - Decimal(repayment)).quantize(Decimal(1), ROUND_HALF_UP)
    return {
        "days_in_month": len(days),
        "pay_type": pay_type,
        "hours_per_day": _s(shift_hours),
        "salary": _s(Decimal(salary)),
        "day_rate": _s(day_rate.quantize(PAISE, ROUND_HALF_UP)),
        "hourly_rate": _s(hourly_rate.quantize(PAISE, ROUND_HALF_UP)),
        "counts": {k: _s(v) for k, v in counts.items()},
        "paid_days": _s(paid_days),
        "leave_allowance": _s(allowance),
        "leave_used": _s(leave_used),
        "leave_carry_out": _s(max(left, ZERO) if carry_over else ZERO),
        "gross": _s(gross.quantize(PAISE, ROUND_HALF_UP)),
        "overtime_hours": _s(ot_hours),
        "overtime_rate": _s(eff_ot_rate.quantize(PAISE, ROUND_HALF_UP)),
        "overtime": _s(overtime.quantize(PAISE, ROUND_HALF_UP)),
        "repayment": _s(Decimal(repayment)),
        "net": int(net),
    }


def carry_into(
    *, since: date | None, year: int, month: int, leaves_per_month: Decimal,
    carry_over: bool, leaves_by_month: dict, frozen_carry: dict,
) -> Decimal:
    """Unused paid leave carried into (year, month), walked month by month from ``since``.

    ``since`` is the first day attendance was marked for this person, not the joining date: months
    from before the café tracked attendance here earn no carried leave.

    A paid month's frozen carry-out wins over a recompute, so a later settings change can't
    rewrite history. ``leaves_by_month``: (y, m) → leave days used; ``frozen_carry``: (y, m) → carry-out.
    """
    # ponytail: walks every month since joining on each payslip; fine for years of history, cache if it ever shows.
    if not carry_over or since is None:
        return ZERO
    carry = ZERO
    y, m = since.year, since.month
    while (y, m) < (year, month):
        if (y, m) in frozen_carry:
            carry = Decimal(frozen_carry[(y, m)])
        else:
            carry = max(Decimal(leaves_per_month) + carry - leaves_by_month.get((y, m), ZERO), ZERO)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return carry
