"""Daily sheet edit history: every edit or delete of a purchase line needs a reason and leaves an
append-only row with old -> new values, shown under that day's sheet."""

from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import StaticPool

from app.db.session import ensure_purchase_edit_guard
from app.models.inventory_models import InventoryItem, InventoryTransaction
from app.models.purchase_edit_models import PurchaseEditLog

PURCHASE = "/api/v1/inventory/transactions/purchase"
PURCHASES = "/api/v1/inventory/purchases"


@pytest.fixture
def chicken(test_db):
    item = InventoryItem(name="Chicken boneless", unit="kg", current_quantity=Decimal("2"),
                         cost_per_unit=Decimal("300"))
    test_db.add(item)
    test_db.commit()
    return item


def _log(client, headers, item, quantity, total):
    body = client.post(PURCHASE, headers=headers, json={
        "items": [{"item_id": item.id, "quantity": quantity, "total_amount": total}],
    }).json()
    return body["transactions"][0]["id"]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_edit_and_delete_are_refused_without_a_reason(client, auth_headers, test_db, chicken, reason):
    line = _log(client, auth_headers, chicken, 4, 1280)  # stock 2 -> 6
    body = {"quantity": 3} if reason is None else {"quantity": 3, "reason": reason}
    params = None if reason is None else {"reason": reason}

    edit = client.patch(f"{PURCHASES}/{line}", headers=auth_headers, json=body)
    delete = client.delete(f"{PURCHASES}/{line}", headers=auth_headers, params=params)

    assert (edit.status_code, delete.status_code) == (422, 422)
    test_db.expire_all()
    assert test_db.get(InventoryItem, chicken.id).current_quantity == Decimal("6")
    assert test_db.get(InventoryTransaction, line).quantity == Decimal("4")
    assert test_db.query(PurchaseEditLog).count() == 0


def test_an_edit_records_only_the_changed_fields_old_to_new(client, auth_headers, test_db, chicken):
    line = _log(client, auth_headers, chicken, 4, 1280)

    r = client.patch(f"{PURCHASES}/{line}", headers=auth_headers,
                     json={"quantity": 3, "total_amount": 1280, "reason": "  one kg was returned "})

    assert r.status_code == 200, r.text
    day = client.get(PURCHASES, headers=auth_headers).json()
    [entry] = day["edit_history"]
    assert entry["action"] == "edit" and entry["purchase_id"] == line
    assert entry["item_name"] == "Chicken boneless"
    assert entry["reason"] == "one kg was returned"
    assert entry["actor"] and entry["unit"] == "kg"
    assert set(entry["changes"]) == {"quantity"}  # the total didn't change
    old, new = entry["changes"]["quantity"]
    assert (Decimal(old), Decimal(new)) == (Decimal("4"), Decimal("3"))


def test_a_delete_records_the_old_values_and_outlives_the_line(client, auth_headers, test_db, chicken):
    line = _log(client, auth_headers, chicken, 4, 1280)

    r = client.delete(f"{PURCHASES}/{line}", headers=auth_headers, params={"reason": "logged twice"})

    assert r.status_code == 204, r.text
    test_db.expire_all()
    assert test_db.get(InventoryTransaction, line) is None
    [entry] = client.get(PURCHASES, headers=auth_headers).json()["edit_history"]
    assert (entry["action"], entry["reason"]) == ("delete", "logged twice")
    assert Decimal(entry["changes"]["total_amount"][0]) == Decimal("1280")
    assert entry["changes"]["total_amount"][1] is None


def test_the_history_table_refuses_update_and_delete():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    PurchaseEditLog.__table__.create(engine)
    assert ensure_purchase_edit_guard(engine) and ensure_purchase_edit_guard(engine)  # idempotent
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO purchase_edits (purchase_id, item_id, item_name, business_date, action, unit, changes, reason, actor) "
            "VALUES (1, 1, 'x', '2026-12-07', 'edit', 'kg', '{}', 'why', 'admin')"))
        assert conn.execute(text("SELECT branch FROM purchase_edits")).scalar() == "lily"
    for sql in ("UPDATE purchase_edits SET reason = 'y'", "DELETE FROM purchase_edits"):
        with pytest.raises(DatabaseError, match="append-only"):
            with engine.begin() as conn:
                conn.execute(text(sql))
