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


# One name rule everywhere: any capitals or category, unless both items carry different brands.

def _add(client, headers, name, **fields):
    return client.post(URL, headers=headers, json={"name": name, "unit": "kg", **fields})


def test_adding_a_name_already_in_the_list_is_refused(client, owner_headers, items):
    for name, category in [("CHILLI OIL", None), (" chilli oil ", items["sauces"].id)]:
        response = _add(client, owner_headers, name, category_id=category)
        assert response.status_code == 409, name
        assert "Chilli oil is already in the list, under Sauces" in response.json()["detail"]


def test_adding_a_retired_name_says_to_restore_it(client, owner_headers, items):
    client.patch(f"{URL}/{items['oil'].id}", headers=owner_headers, json={"is_active": False})
    response = _add(client, owner_headers, "chilli OIL", category_id=items["sauces"].id)
    assert response.status_code == 409
    assert "Chilli oil is retired" in response.json()["detail"]


def test_two_brands_of_one_thing_are_two_items(client, owner_headers):
    first = _add(client, owner_headers, " Butter ", brand="Amul")
    assert (first.status_code, first.json()["name"], first.json()["brand"]) == (201, "Butter", "Amul")
    assert _add(client, owner_headers, "butter", brand="amul").status_code == 409
    assert _add(client, owner_headers, "Butter").status_code == 409  # could be either
    second = _add(client, owner_headers, "Butter", brand="Nandini")
    assert second.status_code == 201, second.json()
    # Retired and restored beside the other brand.
    one = f"{URL}/{second.json()['id']}"
    assert client.patch(one, headers=owner_headers, json={"is_active": False}).status_code == 200
    assert client.patch(one, headers=owner_headers, json={"is_active": True}).status_code == 200


def test_renaming_onto_another_item_is_refused_and_saves_nothing(client, owner_headers, items, test_db):
    single = client.patch(f"{URL}/{items['oil'].id}", headers=owner_headers, json={"name": "choc syrup"})
    assert single.status_code == 409
    grid = client.patch(URL, headers=owner_headers, json={"items": [
        {"id": items["syrup"].id, "min_threshold": 7}, {"id": items["oil"].id, "name": "choc syrup"},
    ]})
    assert grid.status_code == 409
    assert "choc syrup" in grid.json()["detail"]
    test_db.expire_all()
    assert test_db.get(InventoryItem, items["oil"].id).name == "Chilli oil"
    assert test_db.get(InventoryItem, items["syrup"].id).min_threshold == 0


def test_grid_checks_names_as_they_end_up(client, owner_headers, items):
    """Retire one and give its name to another, or swap two names, in one Save."""
    syrup, dupe, oil = (items[key].id for key in ("syrup", "dupe", "oil"))
    assert client.patch(URL, headers=owner_headers, json={"items": [
        {"id": oil, "name": "Choc syrup"}, {"id": syrup, "is_active": False}, {"id": dupe, "name": "Chilli oil"},
    ]}).status_code == 200
    assert client.patch(URL, headers=owner_headers, json={"items": [
        {"id": oil, "name": "Same"}, {"id": dupe, "name": "SAME"},
    ]}).status_code == 409


def test_a_repeat_from_before_the_rule_can_still_be_edited(client, owner_headers, items):
    syrup, dupe = items["syrup"].id, items["dupe"].id
    assert client.patch(URL, headers=owner_headers, json={"items": [
        {"id": dupe, "name": "Choc Syrup", "min_threshold": 1},  # only the capitals
    ]}).status_code == 200
    assert client.patch(f"{URL}/{syrup}", headers=owner_headers, json={"brand": "Hershey's"}).status_code == 200


def test_other_fields_save_while_stock_is_below_zero(client, owner_headers, items, test_db):
    items["oil"].current_quantity = Decimal("-4")
    test_db.commit()
    response = client.patch(URL, headers=owner_headers, json={"items": [{"id": items["oil"].id, "min_threshold": 2}]})
    assert response.json() == {"updated": 1, "adjusted": 0}


def test_a_zero_price_is_no_price_not_a_crash(client, owner_headers):
    response = _add(client, owner_headers, "Water", cost_per_unit=0)
    assert (response.status_code, response.json()["typed_price"]) == (201, None)


def test_accented_capitals_count_as_the_same_name(client, owner_headers):
    assert _add(client, owner_headers, "JALAPEÑO").status_code == 201
    assert _add(client, owner_headers, "JALAPEÑO").status_code == 409
    assert _add(client, owner_headers, "jalapeño").status_code == 409
