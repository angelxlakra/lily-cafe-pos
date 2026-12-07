"""Prices and MRP kept as typed ("₹58 / 400 g"), costed at full precision; MRP only ever a reference."""

from decimal import Decimal

from app.core.security import create_access_token
from app.models.costing_models import DishPriceHistory
from app.models.inventory_models import InventoryItem

API = "/api/v1"


def _item(test_db, name, unit="g", **extra):
    item = InventoryItem(name=name, unit=unit, **extra)
    test_db.add(item)
    test_db.commit()
    return item


def _pack(price, qty, unit):
    return {"price": str(price), "pack_quantity": str(qty), "pack_unit": unit}


def _patch(client, headers, item, **body):
    return client.patch(f"{API}/inventory/items/{item.id}", headers=headers, json=body)


def _cookie(client, owner_headers, menu, *lines):
    r = client.post(f"{API}/costing", headers=owner_headers, json={
        "menu_item_id": menu.id, "yield_units": "4",
        "ingredients": [{"inventory_item_id": i.id, "quantity": str(q), "unit": u} for i, q, u in lines],
    })
    assert r.status_code == 201, r.text
    return r.json()["breakdown"]


def test_full_precision_never_rounds_per_gram(client, test_db, owner_headers, sample_menu_items):
    # A 4-place rate (₹14.1429/g) would cost 700 g at ₹9,900.03.
    saffron = _item(test_db, "Saffron")
    r = _patch(client, owner_headers, saffron, typed_price=_pack(99, 7, "g"))
    assert r.status_code == 200, r.text
    assert r.json()["typed_price"] == {"price": "99.0000", "pack_quantity": "7.0000", "pack_unit": "g"}
    b = _cookie(client, owner_headers, sample_menu_items[0], (saffron, 700, "g"))
    assert Decimal(b["ingredients"][0]["line_cost"]) == Decimal("9900.00")


def test_unit_change_keeps_the_typed_price(client, test_db, owner_headers):
    butter = _item(test_db, "Butter")
    _patch(client, owner_headers, butter, typed_price=_pack(58, 400, "g"))
    r = client.patch(f"{API}/inventory/items", headers=owner_headers, json={"items": [{"id": butter.id, "unit": "kg"}]})
    assert r.status_code == 200, r.text
    out = client.get(f"{API}/inventory/items/{butter.id}", headers=owner_headers).json()
    assert out["typed_price"]["pack_unit"] == "g" and Decimal(out["current_price"]) == Decimal("145")
    # A bare number from before the pack form: g -> kg used to round ₹0.145/g via paise.
    ghee = _item(test_db, "Ghee", cost_per_unit=Decimal("0.145"))
    client.patch(f"{API}/inventory/items", headers=owner_headers, json={"items": [{"id": ghee.id, "unit": "kg"}]})
    test_db.refresh(ghee)
    assert ghee.cost_per_unit == Decimal("145")


def test_a_plain_number_replaces_the_typed_form(client, test_db, owner_headers):
    oil = _item(test_db, "Oil", "L")
    _patch(client, owner_headers, oil, typed_price=_pack(180, 1, "L"))
    out = _patch(client, owner_headers, oil, cost_per_unit="200").json()
    assert out["typed_price"] == {"price": "200.0000", "pack_quantity": "1.0000", "pack_unit": "L"}
    assert Decimal(out["current_price"]) == 200
    # Cleared, even when the cache was already empty (a packet price whose pack size went).
    _patch(client, owner_headers, oil, typed_price=_pack(58, 400, "g"), unit="pcs")
    client.patch(f"{API}/inventory/items", headers=owner_headers, json={"items": [{"id": oil.id, "pack_size": None, "pack_unit": None}]})
    test_db.refresh(oil)
    assert oil.cost_per_unit is None and oil.price_amount is not None
    out = _patch(client, owner_headers, oil, typed_price=None).json()
    assert out["typed_price"] is None and out["current_price"] is None


def test_mrp_is_owner_only_and_never_costs(client, test_db, owner_headers, sample_menu_items):
    biscuits = _item(test_db, "Biscuits", "pcs")
    admin = {"Authorization": f"Bearer {create_access_token(data={'sub': 'admin', 'role': 'admin'})}"}
    assert _patch(client, admin, biscuits, mrp=_pack(65, 400, "g")).status_code == 403

    # A packet priced by weight learns its weight as its pack size.
    out = _patch(client, owner_headers, biscuits, typed_price=_pack(58, 400, "g")).json()
    assert Decimal(out["pack_size"]) == 400 and Decimal(out["current_price"]) == 58
    history = test_db.query(DishPriceHistory).count()
    out = _patch(client, owner_headers, biscuits, mrp=_pack(65, 400, "g")).json()
    assert out["mrp"]["price"] == "65.0000" and Decimal(out["mrp_rate"]) == 65
    assert Decimal(out["current_price"]) == 58
    assert test_db.query(DishPriceHistory).count() == history

    salt = _item(test_db, "Salt")  # no MRP: left out of the discount
    _patch(client, owner_headers, salt, typed_price=_pack(20, 1, "kg"))
    b = _cookie(client, owner_headers, sample_menu_items[0], (biscuits, 200, "g"), (salt, 100, "g"))
    lines = {line["name"]: line for line in b["ingredients"]}
    assert Decimal(lines["Biscuits"]["line_cost"]) == Decimal("29.00")
    assert Decimal(lines["Biscuits"]["mrp_cost"]) == Decimal("32.50")
    assert lines["Salt"]["mrp_cost"] is None
    assert (Decimal(b["mrp_cost"]), Decimal(b["mrp_actual_cost"])) == (Decimal("32.50"), Decimal("29.00"))
    assert Decimal(b["raw_material_cost"]) == Decimal("31.00")  # MRP never in the cost

    # Clearing it from anywhere clears it everywhere.
    assert _patch(client, owner_headers, biscuits, mrp=None).json()["mrp"] is None


def test_same_rate_typed_another_way_adds_no_history(client, test_db, owner_headers, sample_menu_items):
    butter = _item(test_db, "Butter")
    _patch(client, owner_headers, butter, typed_price=_pack(58, 400, "g"))
    _cookie(client, owner_headers, sample_menu_items[0], (butter, 100, "g"))
    rows = test_db.query(DishPriceHistory).count()
    _patch(client, owner_headers, butter, typed_price=_pack(145, 1, "kg"))
    assert test_db.query(DishPriceHistory).count() == rows
    _patch(client, owner_headers, butter, typed_price=_pack(62, 400, "g"))
    assert test_db.query(DishPriceHistory).count() == rows + 1


def test_grams_on_a_packet_without_a_pack_size_ask_for_one(client, test_db, owner_headers, sample_menu_items):
    noodles = _item(test_db, "Noodles", "pkt")
    _patch(client, owner_headers, noodles, typed_price=_pack(40, 1, "pkt"))
    out = client.get(f"{API}/inventory/items/{noodles.id}", headers=owner_headers).json()
    assert out["pack_size"] is None and Decimal(out["current_price"]) == 40
    (line,) = _cookie(client, owner_headers, sample_menu_items[0], (noodles, 70, "g"))["ingredients"]
    assert line["reason"] == "needs_pack_size" and Decimal(line["line_cost"]) == 0
