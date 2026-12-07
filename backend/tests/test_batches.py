"""Made a batch: recipe lines × batches out of stock (units converted as sales usage does), yield in."""

from decimal import Decimal

import pytest

from app.models.batch_models import Batch
from app.models.costing_models import DishCosting, DishCostingIngredient
from app.models.inventory_models import InventoryItem, InventoryTransaction

API = "/api/v1/batches"


def D(v):
    return Decimal(str(v))


@pytest.fixture
def dough(test_db):
    """Dough (g) per batch: 500 g flour (kg), 70 ml sauce (bottles of 700 ml), chilli oil (yes/no). Makes 1000 g."""
    flour = InventoryItem(name="Flour", unit="kg", current_quantity=Decimal("10"))
    sauce = InventoryItem(name="Sauce", unit="bottle", current_quantity=Decimal("5"), pack_size=700, pack_unit="ml")
    oil = InventoryItem(name="Chilli oil", unit="bottle", current_quantity=Decimal("1"), count_mode="presence")
    made = InventoryItem(name="Dough", unit="g", current_quantity=Decimal("0"))
    test_db.add_all([flour, sauce, oil, made])
    test_db.commit()
    recipe = DishCosting(inventory_item_id=made.id, yield_units=Decimal("1000"))
    for item, qty, unit in [(flour, 500, "g"), (sauce, 70, "ml"), (oil, 10, "ml")]:
        recipe.ingredients.append(DishCostingIngredient(inventory_item_id=item.id, quantity=Decimal(qty), unit=unit))
    test_db.add(recipe)
    test_db.commit()
    return flour, sauce, oil, made


def test_batch_moves_stock_with_unit_conversion_and_yield_loss(client, auth_headers, test_db, dough):
    flour, sauce, oil, made = dough
    # Admin may log it; 1.5 batches should make 1500 g, only 1400 g came out.
    r = client.post(API, headers=auth_headers, json={"made_item_id": made.id, "batches": "1.5", "actual_yield": "1400"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert D(body["expected_yield"]) == 1500 and D(body["actual_yield"]) == 1400 and D(body["yield_loss"]) == 100

    for item in (flour, sauce, oil, made):
        test_db.refresh(item)
    assert flour.current_quantity == D("9.25")     # 750 g out of a kg item
    assert sauce.current_quantity == D("4.85")     # 105 ml = 0.15 of a 700 ml bottle
    assert oil.current_quantity == 1               # yes/no line: not deducted
    assert made.current_quantity == 1400
    lines = {l["name"]: D(l["quantity"]) for l in body["lines"]}
    assert lines == {"Flour": D("0.75"), "Sauce": D("0.15")}
    assert all(t.batch_id == body["id"] for t in test_db.query(InventoryTransaction).filter_by(transaction_type="BATCH"))

    # The sheet: a flour purchase today shows the batch in its Out, and the batch is listed.
    saved = client.post("/api/v1/inventory/transactions/purchase", headers=auth_headers,
                         json={"items": [{"item_id": flour.id, "quantity": 1, "total_amount": 50}]})
    assert saved.status_code == 201, saved.text
    row = client.get("/api/v1/inventory/purchases", headers=auth_headers).json()["items"][str(flour.id)]
    assert D(row["used"]) == D("0.75")
    assert D(row["remaining"]) == D("10.25")       # 10 opening + 1 bought − 0.75 used
    listed = client.get(API, headers=auth_headers).json()
    assert [(b["name"], D(b["yield_loss"])) for b in listed] == [("Dough", 100)]


def test_yield_defaults_to_batches_times_recipe(client, owner_headers, test_db, dough):
    made = dough[3]
    body = client.post(API, headers=owner_headers, json={"made_item_id": made.id, "batches": 2}).json()
    assert D(body["actual_yield"]) == 2000 and D(body["yield_loss"]) == 0
    test_db.refresh(made)
    assert made.current_quantity == 2000


def test_unconvertible_line_refuses_and_moves_nothing(client, auth_headers, test_db, dough):
    flour, _, _, made = dough
    eggs = InventoryItem(name="Eggs", unit="pcs", current_quantity=Decimal("30"))
    test_db.add(eggs)
    test_db.commit()
    made.recipe.ingredients.append(DishCostingIngredient(inventory_item_id=eggs.id, quantity=Decimal(50), unit="g"))
    test_db.commit()

    r = client.post(API, headers=auth_headers, json={"made_item_id": made.id, "batches": 1})
    assert r.status_code == 422 and "Eggs" in r.json()["detail"]
    test_db.refresh(flour)
    assert flour.current_quantity == 10
    assert test_db.query(Batch).count() == 0


def test_made_items_list_has_no_costs(client, auth_headers, dough):
    rows = client.get(f"{API}/made-items", headers=auth_headers).json()
    assert rows == [{"id": dough[3].id, "name": "Dough", "unit": "g", "yield_per_batch": rows[0]["yield_per_batch"]}]
    assert D(rows[0]["yield_per_batch"]) == 1000
