"""Morning Market Run: owner night-before split, manager mobile drops, and
Lily Daily Sheet itemized invoicing with linked Mary's transfer backfill.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.core import business_day
from app.core.security import create_access_token
from app.main import app

INV = "/api/v1/inventory"
MK = "/api/v1/marys"
RUN = "/api/v1/market-runs"


def D(v):
    return Decimal(str(v))


def _headers(sub, role, branch="lily", **extra):
    return {"Authorization": f"Bearer {create_access_token({'sub': sub, 'role': role, 'branch': branch})}", **extra}


LILY = _headers("lily_admin", "admin")
MARYS = _headers("mk_admin", "admin", "mk")
OWNER = _headers("owner", "owner")


@pytest.fixture
def client(test_db):
    Session = sessionmaker(bind=test_db.get_bind(), autoflush=False)

    def fresh_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = fresh_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _create_item(client, name, unit="kg", qty=0, cost=None):
    payload = {"name": name, "unit": unit, "current_quantity": qty, "min_threshold": 2}
    if cost is not None:
        payload["cost_per_unit"] = cost
    r = client.post(f"{INV}/items", headers=OWNER, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_full_morning_run_backfills_marys_price_after_early_receipt(client):
    """Manager drops at Mary's at 8:00 AM, Mary's confirms at 8:05 AM, and Lily
    enters the itemized veg invoice at 8:30 AM -> Lily net stock = +bought - marys,
    Mary's stock = +marys, and Mary's item + transfer value backfill to today's rate.
    """
    chicken = _create_item(client, "Chicken", "kg", qty=0, cost=220)
    onion = _create_item(client, "Onion", "kg", qty=2, cost=30)
    today = business_day.count_night().isoformat()

    # 1. Owner plans the split
    plan = client.put(f"{RUN}/{today}", headers=OWNER, json={
        "note": "Morning market",
        "lines": [
            {"item_id": chicken["id"], "planned_marys_qty": 4, "planned_lily_qty": 6, "is_fixed_price": True},
            {"item_id": onion["id"], "planned_marys_qty": 5, "planned_lily_qty": 5, "is_fixed_price": False},
        ],
    })
    assert plan.status_code == 200, plan.text
    lines = {ln["name"]: ln for ln in plan.json()["lines"]}
    assert D(lines["Chicken"]["unit_price"]) == D("220")
    assert lines["Onion"]["unit_price"] is None

    # 2. Manager buys 9.6 kg Onion (weight variance) and drops 4.6 kg at Mary's (even with Lily at 2 kg)
    drop = client.patch(
        f"{RUN}/lines/{lines['Onion']['id']}/drop-marys",
        headers=LILY,
        json={"actual_bought_qty": 9.6, "actual_marys_qty": 4.6},
    )
    assert drop.status_code == 200, drop.text
    onion_line = {ln["name"]: ln for ln in drop.json()["lines"]}["Onion"]
    assert onion_line["status"] == "dropped_mk"
    assert D(onion_line["actual_lily_qty"]) == D("5.00")
    assert onion_line["transfer_id"] is not None

    # 3. Mary's confirms receipt BEFORE Lily has entered the veg invoice
    recv = client.post(f"{MK}/transfers/{onion_line['transfer_id']}/receive", headers=MARYS, json={})
    assert recv.status_code == 200, recv.text
    assert recv.json()["status"] == "received"

    # 4. Manager delivers remaining 5 kg Onion to Lily
    deliv = client.patch(f"{RUN}/lines/{onion_line['id']}/deliver-lily", headers=LILY, json={})
    assert deliv.status_code == 200, deliv.text
    assert {ln["name"]: ln for ln in deliv.json()["lines"]}["Onion"]["status"] == "delivered_lily"

    # 5. Counter enters itemized invoice: 9.6 kg Onion = ₹384 (₹40/kg)
    priced = client.post(f"{RUN}/lines/{onion_line['id']}/price", headers=LILY, json={"total_amount": 384})
    assert priced.status_code == 200, priced.text
    priced_onion = {ln["name"]: ln for ln in priced.json()["lines"]}["Onion"]
    assert priced_onion["status"] == "priced"
    assert D(priced_onion["unit_price"]) == D("40")

    # Verify Lily net stock: started at 2 + 9.6 bought - 4.6 transferred = 7.0 kg
    lily_items = {i["name"]: i for i in client.get(f"{INV}/items", headers=LILY).json()["items"]}
    assert D(lily_items["Onion"]["current_quantity"]) == D("7")

    # Verify Mary's stock & backfilled price: 4.6 kg at ₹40/kg
    mk_items = {i["name"]: i for i in client.get(f"{INV}/items", headers=MARYS).json()["items"]}
    assert D(mk_items["Onion"]["current_quantity"]) == D("4.6")
    assert D(mk_items["Onion"]["current_price"]) == D("40")

    # Verify transfer log shows the backfilled ₹40/kg rate
    transfers = {t["id"]: t for t in client.get(f"{MK}/transfers", headers=MARYS).json()}
    assert D(transfers[onion_line["transfer_id"]]["unit_price"]) == D("40")

    # Verify double-pricing is blocked
    dup = client.post(f"{RUN}/lines/{onion_line['id']}/price", headers=LILY, json={"total_amount": 384})
    assert dup.status_code == 409


def test_role_isolation_validation_and_adhoc_items(client):
    tomato = _create_item(client, "Tomato", "kg", qty=0)
    coriander = _create_item(client, "Coriander", "kg", qty=0)
    lemon = _create_item(client, "Lemon", "kg", qty=0)
    tomorrow = (business_day.count_night() + timedelta(days=1)).isoformat()

    # Non-owner cannot create a plan
    assert client.put(f"{RUN}/{tomorrow}", headers=LILY, json={"lines": []}).status_code == 403
    assert client.put(f"{RUN}/{tomorrow}", headers=MARYS, json={"lines": []}).status_code == 403

    # Owner plans one split item and one Lily-only item
    r = client.put(f"{RUN}/{tomorrow}", headers=OWNER, json={
        "lines": [
            {"item_id": tomato["id"], "planned_marys_qty": 3, "planned_lily_qty": 4},
            {"item_id": coriander["id"], "planned_marys_qty": 0, "planned_lily_qty": 2},
        ],
    })
    assert r.status_code == 200, r.text
    run_id = r.json()["id"]
    lines = {ln["name"]: ln for ln in r.json()["lines"]}

    # MK admin only sees Tomato (Mary's share > 0), not Lily-only Coriander
    mk_view = client.get(f"{RUN}/current?run_date={tomorrow}", headers=MARYS)
    assert mk_view.status_code == 200
    assert [ln["name"] for ln in mk_view.json()["run"]["lines"]] == ["Tomato"]

    # Mary's drop cannot exceed bought quantity
    bad = client.patch(
        f"{RUN}/lines/{lines['Tomato']['id']}/drop-marys",
        headers=LILY,
        json={"actual_bought_qty": 2, "actual_marys_qty": 3},
    )
    assert bad.status_code == 422

    # Manager adds an unplanned item mid-run
    added = client.post(
        f"{RUN}/{run_id}/lines",
        headers=LILY,
        json={"item_id": lemon["id"], "planned_marys_qty": 1, "planned_lily_qty": 0},
    )
    assert added.status_code == 201
    lemon_line = {ln["name"]: ln for ln in added.json()["lines"]}["Lemon"]

    # Dropping a Mary's-only item (0 remainder for Lily) marks it ready for pricing immediately
    drop_lemon = client.patch(
        f"{RUN}/lines/{lemon_line['id']}/drop-marys",
        headers=LILY,
        json={"actual_bought_qty": 1, "actual_marys_qty": 1},
    )
    assert drop_lemon.status_code == 200
    assert {ln["name"]: ln for ln in drop_lemon.json()["lines"]}["Lemon"]["status"] == "delivered_lily"

    # Re-editing plan preserves already-dropped Lemon line
    replan = client.put(f"{RUN}/{tomorrow}", headers=OWNER, json={
        "lines": [{"item_id": tomato["id"], "planned_marys_qty": 2, "planned_lily_qty": 5}],
    })
    assert replan.status_code == 200
    names = {ln["name"] for ln in replan.json()["lines"]}
    assert "Lemon" in names
    assert "Tomato" in names


def _vendor(client, name, **extra):
    r = client.post(f"{INV}/vendors", headers=OWNER, json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_adding_one_vendors_items_leaves_the_rest_of_the_run_alone(client):
    garlic, onion = _create_item(client, "Garlic"), _create_item(client, "Onion")
    chicken, potato = _create_item(client, "Chicken", cost=300), _create_item(client, "Potato")
    day = (business_day.count_night() + timedelta(days=1)).isoformat()

    def send(*lines, headers=OWNER):
        return client.patch(f"{RUN}/{day}", headers=headers, json={"lines": [
            {"item_id": i["id"], "planned_lily_qty": lily, "planned_marys_qty": marys, "is_fixed_price": i is chicken}
            for i, lily, marys in lines
        ]})

    def planned():
        run = client.get(f"{RUN}/current", headers=OWNER, params={"run_date": day}).json()["run"]
        return {l["name"]: (D(l["planned_lily_qty"]), D(l["planned_marys_qty"])) for l in run["lines"]}

    # Unticking something when nothing is planned yet makes no empty run.
    assert send((garlic, 0, 0)).json() is None

    # The vegetable market, then the chicken shop: both stay on the run.
    assert send((garlic, 0.25, 0), (onion, 8, 2)).status_code == 200
    r = send((chicken, 5, 3))
    assert planned() == {"Garlic": (D("0.25"), 0), "Onion": (8, 2), "Chicken": (5, 3)}
    assert D(next(l for l in r.json()["lines"] if l["name"] == "Chicken")["unit_price"]) == 300

    # The owner's note on a line and on the run survive a change of quantity.
    client.put(f"{RUN}/{day}", headers=OWNER, json={"note": "Go early", "lines": [
        {"item_id": garlic["id"], "planned_lily_qty": 0.25},
        {"item_id": onion["id"], "planned_lily_qty": 8, "planned_marys_qty": 2, "note": "small ones"},
        {"item_id": chicken["id"], "planned_lily_qty": 5, "planned_marys_qty": 3, "is_fixed_price": True},
    ]})
    # 0 takes an item off; one that isn't sent isn't touched.
    run = send((garlic, 0, 0), (onion, 6, 0)).json()
    assert planned() == {"Onion": (6, 0), "Chicken": (5, 3)}
    assert run["note"] == "Go early"
    onion_line = next(l for l in run["lines"] if l["name"] == "Onion")
    assert onion_line["note"] == "small ones"

    # Already bought: a late edit from the order page changes nothing and adds no second line.
    client.patch(f"{RUN}/lines/{onion_line['id']}/deliver-lily", headers=LILY, json={})
    send((onion, 20, 0), (potato, 5, 0))
    assert planned() == {"Onion": (6, 0), "Chicken": (5, 3), "Potato": (5, 0)}
    send((onion, 0, 0))
    assert "Onion" in planned()

    # Only the owner, and only at Lily.
    assert send((potato, 1, 0), headers=LILY).status_code == 403
    assert send((potato, 1, 0), headers={**OWNER, "X-Branch": "mk"}).status_code == 400
    assert planned()["Potato"] == (5, 0)


def test_everyday_amounts_follow_the_item_and_vendors_say_how_goods_arrive(client):
    assert _vendor(client, "Dairy")["on_morning_run"] is False
    market = _vendor(client, "Sabzi", on_morning_run=True)
    assert market["on_morning_run"] is True
    r = client.patch(f"{INV}/vendors/{market['id']}", headers=OWNER, json={"phone": "99"})
    assert r.json()["on_morning_run"] is True

    garlic = _create_item(client, "Garlic", unit="g")

    def edit(**fields):
        r = client.patch(f"{INV}/items", headers=OWNER, json={"items": [{"id": garlic["id"], **fields}]})
        assert r.status_code == 200, r.text
        items = client.get(f"{INV}/items", headers=LILY).json()["items"]
        return next(i for i in items if i["id"] == garlic["id"])

    assert garlic["daily_qty"] is None
    item = edit(daily_qty=250, daily_marys_qty=100)
    assert (D(item["daily_qty"]), D(item["daily_marys_qty"])) == (250, 100)
    # The same amount after g becomes kg, as stock and the alert level already are.
    item = edit(unit="kg")
    assert (D(item["daily_qty"]), D(item["daily_marys_qty"])) == (D("0.25"), D("0.1"))
    item = edit(daily_qty=None, daily_marys_qty=None)
    assert item["daily_qty"] is None and item["daily_marys_qty"] is None
