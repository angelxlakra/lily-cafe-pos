"""
Setup grid's one Save: PATCH /inventory/items applies every changed row in one
commit, retires by deactivating, and records stock changes as adjustments.
"""

from decimal import Decimal

import pytest

from app.models.inventory_models import InventoryCategory, InventoryItem, InventoryTransaction

URL = "/api/v1/inventory/items"


@pytest.fixture
def items(test_db):
    sauces = InventoryCategory(name="Sauces")
    test_db.add(sauces)
    test_db.flush()
    rows = {
        "oil": InventoryItem(name="Chilli oil", unit="bottle", current_quantity=Decimal("3"),
                             cost_per_unit=Decimal("0"), category_id=sauces.id),
        "syrup": InventoryItem(name="Choc syrup", unit="pcs", current_quantity=Decimal("2")),
        "dupe": InventoryItem(name="CHOC SYRUP", unit="pcs", current_quantity=Decimal("0")),
    }
    test_db.add_all(rows.values())
    test_db.commit()
    return {**rows, "sauces": sauces}


def test_save_applies_fields_retires_and_logs_stock(client, owner_headers, items, test_db):
    response = client.patch(URL, headers=owner_headers, json={"items": [
        {"id": items["syrup"].id, "unit": "bottle", "pack_size": 700, "pack_unit": "ml",
         "min_threshold": 1, "cost_per_unit": 250, "current_quantity": 1.5},
        {"id": items["dupe"].id, "is_active": False},
    ]})

    assert response.status_code == 200, response.json()
    assert response.json() == {"updated": 2, "adjusted": 1}
    test_db.expire_all()
    syrup = test_db.get(InventoryItem, items["syrup"].id)
    assert (syrup.unit, syrup.pack_size, syrup.pack_unit, syrup.cost_per_unit, syrup.current_quantity) == (
        "bottle", Decimal("700"), "ml", Decimal("250"), Decimal("1.5"))
    # Retire is a soft delete: the row stays so its transactions stay valid.
    assert test_db.get(InventoryItem, items["dupe"].id).is_active is False
    log = test_db.query(InventoryTransaction).one()
    assert (log.item_id, log.transaction_type, log.quantity, log.previous_quantity, log.new_quantity) == (
        syrup.id, "ADJUSTMENT", Decimal("-0.5"), Decimal("2"), Decimal("1.5"))


def test_presence_item_drops_price_and_clamps_stock(client, owner_headers, items, test_db):
    response = client.patch(URL, headers=owner_headers, json={"items": [
        {"id": items["oil"].id, "count_mode": "presence"},
    ]})

    assert response.status_code == 200, response.json()
    test_db.expire_all()
    oil = test_db.get(InventoryItem, items["oil"].id)
    assert (oil.count_mode, oil.unit, oil.min_threshold, oil.cost_per_unit, oil.current_quantity) == (
        "presence", "yes/no", Decimal("1"), None, Decimal("1"))
    assert test_db.query(InventoryTransaction).one().quantity == Decimal("-2")


@pytest.mark.parametrize("bad_row", [
    {"id": 9999, "unit": "kg"},       # unknown item
    {"unit": None},                   # required column blanked
    {"category_id": 9999},            # unknown category
])
def test_one_bad_row_saves_nothing(client, owner_headers, items, test_db, bad_row):
    bad_row = {"id": items["dupe"].id, **bad_row}
    response = client.patch(URL, headers=owner_headers, json={"items": [
        {"id": items["syrup"].id, "unit": "kg"},
        bad_row,
    ]})

    assert response.status_code in (400, 404, 422)
    test_db.expire_all()
    assert test_db.get(InventoryItem, items["syrup"].id).unit == "pcs"


def test_staff_cannot_bulk_edit(client, auth_headers, items):
    response = client.patch(URL, headers=auth_headers, json={"items": [{"id": items["oil"].id, "unit": "kg"}]})
    assert response.status_code == 403


def test_unit_change_converts_stock_alert_and_price(client, owner_headers, test_db):
    # The grid tells owners to move per-g items to kg; 2000 g must become 2 kg, not 2000 kg.
    onion = InventoryItem(name="Pyaj", unit="g", current_quantity=Decimal("2000"),
                          min_threshold=Decimal("250"), cost_per_unit=Decimal("0.04"))
    chilli = InventoryItem(name="Thai chilli", unit="g", current_quantity=Decimal("60"),
                           min_threshold=Decimal("1"))
    test_db.add_all([onion, chilli])
    test_db.commit()

    response = client.patch(URL, headers=owner_headers, json={"items": [
        {"id": onion.id, "unit": "kg"},
        # Values sent alongside the new unit are already in it.
        {"id": chilli.id, "unit": "kg", "min_threshold": 0.5},
    ]})

    assert response.status_code == 200, response.json()
    assert response.json()["adjusted"] == 0  # same stock, new unit: not an adjustment
    test_db.expire_all()
    onion, chilli = test_db.get(InventoryItem, onion.id), test_db.get(InventoryItem, chilli.id)
    assert (onion.current_quantity, onion.min_threshold, onion.cost_per_unit) == (
        Decimal("2"), Decimal("0.25"), Decimal("40"))
    # 60 g is 0.06 kg; a positive amount never rounds away to nothing.
    assert (chilli.current_quantity, chilli.min_threshold) == (Decimal("0.06"), Decimal("0.5"))
    assert test_db.query(InventoryTransaction).count() == 0


def test_unit_change_rounds_small_amounts_up_not_to_zero(client, owner_headers, test_db):
    herb = InventoryItem(name="Dhaniya", unit="g", current_quantity=Decimal("1"), min_threshold=Decimal("1"))
    test_db.add(herb)
    test_db.commit()

    client.patch(URL, headers=owner_headers, json={"items": [{"id": herb.id, "unit": "kg"}]})

    test_db.expire_all()
    herb = test_db.get(InventoryItem, herb.id)
    # A 1 g alert that rounded to 0 kg would stop alerting when the item runs out.
    assert (herb.current_quantity, herb.min_threshold) == (Decimal("0.01"), Decimal("0.01"))


def test_unit_change_across_families_converts_nothing(client, owner_headers, items, test_db):
    client.patch(URL, headers=owner_headers, json={"items": [{"id": items["syrup"].id, "unit": "kg"}]})
    test_db.expire_all()
    assert test_db.get(InventoryItem, items["syrup"].id).current_quantity == Decimal("2")


def test_setup_order_and_pack_price_are_owner_only(client, auth_headers, items):
    # Item, category and grid writes are covered elsewhere; these are the rest of Setup.
    for method, path, body in (
        ("put", f"{URL}/order", {"ids": [items["oil"].id]}),
        ("put", "/api/v1/inventory/categories/order", {"ids": [items["sauces"].id]}),
        ("post", f"{URL}/{items['oil'].id}/pack-price", {"price": "10", "pack_quantity": "1", "pack_unit": "bottle"}),
    ):
        assert getattr(client, method)(path, headers=auth_headers, json=body).status_code == 403, path


def test_retired_item_is_listed_and_restored_with_its_history(client, owner_headers, items, test_db):
    syrup = items["syrup"]
    test_db.add(InventoryTransaction(item_id=syrup.id, transaction_type="PURCHASE", quantity=Decimal("2"),
                                     previous_quantity=Decimal("0"), new_quantity=Decimal("2"), recorded_by="owner"))
    test_db.commit()
    assert client.patch(URL, headers=owner_headers, json={"items": [
        {"id": syrup.id, "is_active": False}, {"id": items["dupe"].id, "is_active": False},
    ]}).status_code == 200

    # The default list hides it; is_active=false lists every item, retired ones flagged.
    assert syrup.id not in [i["id"] for i in client.get(URL, headers=owner_headers).json()["items"]]
    listed = {i["id"]: i["is_active"] for i in client.get(URL, headers=owner_headers, params={"is_active": False}).json()["items"]}
    assert listed[syrup.id] is False

    response = client.patch(f"{URL}/{syrup.id}", headers=owner_headers, json={"is_active": True})
    assert response.status_code == 200, response.json()
    assert response.json()["is_active"] is True
    assert test_db.query(InventoryTransaction).filter_by(item_id=syrup.id).count() == 1

    # "CHOC SYRUP" can't come back while "Choc syrup" is active again.
    clash = client.patch(f"{URL}/{items['dupe'].id}", headers=owner_headers, json={"is_active": True})
    assert clash.status_code == 409
