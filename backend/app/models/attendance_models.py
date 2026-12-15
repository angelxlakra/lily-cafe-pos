"""Staff, daily attendance, advances and monthly payslips.

Staff are people, not app logins. The owner manages staff and pay; the admin
marks attendance. Pay maths lives in ``app.utils.payroll``.
"""

from sqlalchemy import (
    JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.session import Base

# What a day can be marked as. Unmarked days are simply absent rows.
# double = P + P (2 paid days), one_half = P + 1/2 (1.5 paid days).
STATUSES = ("present", "half", "absent", "leave", "off", "double", "one_half")
ADMIN_STATUSES = ("present", "absent")
PAY_TYPES = ("monthly", "daily", "hourly")


def _branch():
    return Column(String(20), nullable=False, default="lily", server_default="lily")


class Staff(Base):
    __tablename__ = "staff"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(20), nullable=True)
    monthly_salary = Column(Numeric(10, 2), nullable=False)
    pay_type = Column(String(10), nullable=False, default="monthly", server_default="monthly")
    hours_per_day = Column(Numeric(4, 2), nullable=False, default=8, server_default="8")
    overtime_rate = Column(Numeric(10, 2), nullable=False, default=0)  # unused: OT is paid as the owner types it on the payslip
    joined_on = Column(Date, nullable=False)
    left_on = Column(Date, nullable=True)  # last working day; paid up to and including it
    branch = _branch()
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AttendanceSettings(Base):
    """One row per branch."""
    __tablename__ = "attendance_settings"

    id = Column(Integer, primary_key=True)
    branch = Column(String(20), nullable=False, default="lily", server_default="lily", unique=True)
    # Weekdays as Python numbers, Monday = 0 … Sunday = 6, comma separated ("6" = Sundays).
    weekly_offs = Column(String(20), nullable=False, default="")
    weekly_off_paid = Column(Boolean, nullable=False, default=True)
    paid_leaves_per_month = Column(Numeric(4, 1), nullable=False, default=0)
    carry_over = Column(Boolean, nullable=False, default=False)


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("staff_id", "day", name="uq_attendance_staff_day"),)

    id = Column(Integer, primary_key=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False, index=True)
    day = Column(Date, nullable=False, index=True)
    status = Column(String(20), nullable=False)
    overtime_hours = Column(Numeric(5, 2), nullable=False, default=0)  # over 0 = an OT day (the app sends 1)
    marked_by = Column(String(100), nullable=False)
    marked_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    branch = _branch()


class StaffAdvance(Base):
    __tablename__ = "staff_advances"

    id = Column(Integer, primary_key=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False, index=True)
    day = Column(Date, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    note = Column(String(200), nullable=True)
    recorded_by = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    branch = _branch()


class Payslip(Base):
    """A month's repayment and paid mark. Once paid, ``figures`` holds the frozen payslip."""
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("staff_id", "year", "month", name="uq_payslip_staff_month"),)

    id = Column(Integer, primary_key=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    repayment = Column(Numeric(10, 2), nullable=False, default=0)
    overtime_pay = Column(Numeric(10, 2), nullable=False, default=0, server_default="0")  # typed by the owner
    paid_on = Column(Date, nullable=True)
    paid_by = Column(String(100), nullable=True)
    figures = Column(JSON, nullable=True)
    branch = _branch()
