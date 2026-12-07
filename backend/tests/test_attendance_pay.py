"""Attendance and salary: one hand-worked month, end to end through the API.

October 2026 has 31 days; Sundays (4, 11, 18, 25) are the weekly off, paid. One paid leave a
month. Salary ₹15,000 → day rate ₹15,000 ÷ 31 (₹483.87…, never rounded). Overtime ₹80/hour.

Marks: every other day present, except half days on the 2nd and 3rd, leave on the 9th and
10th (the second is over the allowance, so unpaid), absent on the 15th. Overtime 2.5 h on the
5th and 1.5 h on the 12th.

  paid days = 22 present + 2 × ½ + 1 paid leave + 4 Sundays = 28
  gross     = 15,000 × 28 ÷ 31 = 13,548.387…  (a rupee-rounded day rate would give 13,552)
  overtime  = 4 h × 80 = 320
  repayment = 1,000 of a 3,000 advance
  net       = 13,548.387 + 320 − 1,000 = 12,868.39 → ₹12,868
"""

from datetime import date
from decimal import Decimal

import pytest

from app.core.security import create_access_token
from app.utils import payroll

STAFF = "/api/v1/staff"
MONTH = {"month": "2026-10"}
HALF, LEAVE, ABSENT = {2, 3}, {9, 10}, {15}
OVERTIME = {5: "2.5", 12: "1.5"}


@pytest.fixture
def admin_headers():
    return {"Authorization": f"Bearer {create_access_token(data={'sub': 'admin', 'role': 'admin'})}"}


def _status(day: int):
    if date(2026, 10, day).weekday() == 6:
        return None  # the weekly off needs no mark
    return "half" if day in HALF else "leave" if day in LEAVE else "absent" if day in ABSENT else "present"


def test_the_month_by_hand():
    marks = {date(2026, 10, d): (_status(d), Decimal(OVERTIME.get(d, "0"))) for d in range(1, 32) if _status(d)}
    slip = payroll.compute(
        salary=Decimal(15000), overtime_rate=Decimal(80), joined_on=date(2026, 1, 1), year=2026, month=10,
        marks=marks, weekly_offs={6}, weekly_off_paid=True, leaves_per_month=Decimal(1),
        carry_in=Decimal(0), carry_over=False, repayment=Decimal(1000),
    )
    assert slip["counts"] == {"present": "22", "half": "2", "absent": "1", "leave_paid": "1",
                              "leave_unpaid": "1", "off_paid": "4", "off_unpaid": "0", "unmarked": "0"}
    assert (slip["paid_days"], slip["gross"], slip["overtime"], slip["net"]) == ("28", "13548.39", "320", 12868)


def test_a_mid_month_joiner_is_paid_from_joining_and_unmarked_days_pay_nothing():
    slip = payroll.compute(
        salary=Decimal(15000), overtime_rate=Decimal(0), joined_on=date(2026, 10, 16), year=2026, month=10,
        marks={}, weekly_offs={6}, weekly_off_paid=True, leaves_per_month=Decimal(1),
        carry_in=Decimal(0), carry_over=False, repayment=Decimal(0),
    )
    # 16th–31st: Sundays 18 and 25 paid as weekly offs, the other 14 days not marked.
    assert (slip["counts"]["off_paid"], slip["counts"]["unmarked"], slip["net"]) == ("2", "14", 968)


def test_unused_leave_carries_over_month_to_month():
    # Marked since 5 Aug, one paid leave a month: August unused (+1), September used one (+1 − 1).
    args = dict(year=2026, month=10, leaves_per_month=Decimal(1), frozen_carry={})
    assert payroll.carry_into(**args, since=date(2026, 8, 5), carry_over=True, leaves_by_month={(2026, 9): 1}) == 1
    assert payroll.carry_into(**args, since=date(2026, 8, 5), carry_over=True, leaves_by_month={(2026, 9): 3}) == 0
    assert payroll.carry_into(**args, since=date(2026, 8, 5), carry_over=False, leaves_by_month={}) == 0
    # Nothing marked before October: no carried leave, however long ago they joined.
    assert payroll.carry_into(**args, since=date(2026, 10, 1), carry_over=True, leaves_by_month={}) == 0
    assert payroll.carry_into(**args, since=None, carry_over=True, leaves_by_month={}) == 0


def test_the_month_through_the_api(client, owner_headers, admin_headers):
    # Admin marks; only the owner manages staff and pay.
    assert client.post(STAFF, headers=admin_headers, json={"name": "X", "monthly_salary": 1, "joined_on": "2026-01-01"}).status_code == 403
    assert client.get(f"{STAFF}/pay", headers=admin_headers, params=MONTH).status_code == 403

    r = client.put(f"{STAFF}/settings", headers=owner_headers,
                   json={"weekly_offs": [6], "weekly_off_paid": True, "paid_leaves_per_month": 1, "carry_over": False})
    assert r.status_code == 200, r.text
    r = client.post(STAFF, headers=owner_headers, json={
        "name": " Ravi ", "phone": "98450 12345", "monthly_salary": "15000", "overtime_rate": "80", "joined_on": "2026-01-01"})
    assert r.status_code == 201, r.text
    ravi = r.json()["id"]
    assert r.json()["name"] == "Ravi"

    for d in range(1, 32):
        if _status(d):
            r = client.put(f"{STAFF}/attendance", headers=admin_headers, json={
                "day": f"2026-10-{d:02d}", "rows": [{"staff_id": ravi, "status": _status(d), "overtime_hours": OVERTIME.get(d, "0")}]})
            assert r.status_code == 200, r.text
    day = client.get(f"{STAFF}/attendance", headers=admin_headers, params={"day": "2026-10-05"}).json()
    assert day["rows"][0]["status"] == "present" and "monthly_salary" not in day["rows"][0]

    assert client.post(f"{STAFF}/{ravi}/advances", headers=owner_headers,
                       json={"day": "2026-10-07", "amount": "3000", "note": "rent"}).status_code == 201
    assert client.put(f"{STAFF}/{ravi}/payslip", headers=owner_headers, params=MONTH, json={"repayment": "3001"}).status_code == 400
    r = client.put(f"{STAFF}/{ravi}/payslip", headers=owner_headers, params=MONTH, json={"repayment": "1000"})
    assert r.status_code == 200, r.text
    assert (r.json()["net"], r.json()["advance_before"], r.json()["advance_after"]) == (12868, "3000", "2000")

    # Paid freezes the month: the days and the repayment can't change, and the figures hold.
    r = client.post(f"{STAFF}/{ravi}/payslip/paid", headers=owner_headers, params=MONTH, json={"paid_on": "2026-11-01"})
    assert r.status_code == 200, r.text
    assert (r.json()["net"], r.json()["paid_on"]) == (12868, "2026-11-01")
    edit = client.put(f"{STAFF}/attendance", headers=admin_headers, json={
        "day": "2026-10-15", "rows": [{"staff_id": ravi, "status": "present", "overtime_hours": 0}]})
    assert edit.status_code == 409
    client.patch(f"{STAFF}/{ravi}", headers=owner_headers, json={"monthly_salary": "20000"})
    assert client.get(f"{STAFF}/{ravi}/payslip", headers=owner_headers, params=MONTH).json()["net"] == 12868
    assert client.get(f"{STAFF}/{ravi}/advances", headers=owner_headers).json()["balance"] == "2000"


def test_a_leaver_is_paid_up_to_the_last_working_day(client, owner_headers, admin_headers):
    slip = payroll.compute(
        salary=Decimal(15500), overtime_rate=Decimal(0), joined_on=date(2026, 1, 1), left_on=date(2026, 10, 10),
        year=2026, month=10, marks={date(2026, 10, d): ("present", Decimal(0)) for d in range(1, 11) if d != 4},
        weekly_offs={6}, weekly_off_paid=True, leaves_per_month=Decimal(0),
        carry_in=Decimal(0), carry_over=False, repayment=Decimal(0),
    )
    # 1st–10th: 9 present + Sunday the 4th; the Sundays after leaving aren't paid. ₹15,500 ÷ 31 × 10.
    assert (slip["paid_days"], slip["counts"]["unmarked"], slip["net"]) == ("10", "0", 5000)

    r = client.post(STAFF, headers=owner_headers, json={
        "name": "Asha", "monthly_salary": "15500", "joined_on": "2026-01-01", "left_on": "2026-10-10"})
    asha = r.json()["id"]
    assert client.get(f"{STAFF}/attendance", headers=admin_headers, params={"day": "2026-10-11"}).json()["rows"] == []
    late = client.put(f"{STAFF}/attendance", headers=admin_headers, json={
        "day": "2026-10-12", "rows": [{"staff_id": asha, "status": "present", "overtime_hours": 0}]})
    assert late.status_code == 400
    assert [s["name"] for s in client.get(f"{STAFF}/pay", headers=owner_headers, params={"month": "2026-11"}).json()] == []
    assert client.patch(f"{STAFF}/{asha}", headers=owner_headers, json={"left_on": "2025-12-31"}).status_code == 400
    assert client.patch(f"{STAFF}/{asha}", headers=owner_headers, json={"left_on": None}).json()["left_on"] is None
