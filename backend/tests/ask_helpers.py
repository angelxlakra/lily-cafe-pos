"""Small builders for sales data in the Ask and analytics tests."""

from datetime import UTC, datetime
from itertools import count

from app.ask.periods import IST
from app.models.models import Category, MenuItem, Order, OrderItem, OrderStatus

_order_numbers = count(1)


def ist(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST)


def make_dish(db, name: str, category: str, *, beverage: bool = False, price_paise: int = 3000) -> MenuItem:
    row = db.query(Category).filter(Category.name == category).first()
    if row is None:
        row = Category(name=category)
        db.add(row)
        db.flush()
    dish = MenuItem(name=name, category_id=row.id, price=price_paise, is_beverage=beverage)
    db.add(dish)
    db.flush()
    return dish


def paid_order(
    db,
    when_ist: datetime,
    lines: list[tuple[MenuItem, int]],
    *,
    gst_paise: int = 0,
    parcel: bool = False,
    status: OrderStatus = OrderStatus.PAID,
) -> Order:
    subtotal = sum(dish.price * quantity for dish, quantity in lines)
    order = Order(
        order_number=f"T-{next(_order_numbers)}",
        table_number=1,
        subtotal=subtotal,
        gst_amount=gst_paise,
        total_amount=subtotal + gst_paise,
        status=status,
        # Stored timestamps are naive UTC.
        created_at=when_ist.astimezone(UTC).replace(tzinfo=None),
    )
    order.order_items = [
        OrderItem(
            menu_item_id=dish.id,
            menu_item_name=dish.name,
            quantity=quantity,
            unit_price=dish.price,
            subtotal=dish.price * quantity,
            is_beverage=dish.is_beverage,
            is_parcel=parcel,
        )
        for dish, quantity in lines
    ]
    db.add(order)
    db.commit()
    return order
