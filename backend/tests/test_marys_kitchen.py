"""Mary's Kitchen: branch from the login, isolation, transfers from Lily, daily sales and the cash counter."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.core import access
from app.core.security import create_access_token
from app.main import app
from app.models.branch_models import DailySalesEdit
from app.models.inventory_models import InventoryItem

INV = "/api/v1/inventory"
MK = "/api/v1/marys"


def D(v):
    return Decimal(str(v))


def _headers(sub, role, branch="lily", **extra):
    return {"Authorization": f"Bearer {create_access_token({'sub': sub, 'role': role, 'branch': branch})}", **extra}


LILY = _headers("lily_admin", "admin")
MARYS = _headers("mk_admin", "admin", "mk")
OWNER = _headers("owner", "owner")
OWNER_AT_MK = _headers("owner", "owner", **{"X-Branch": "mk"})


@pytest.fixture
def client(test_db):
    """A fresh session per request, as in production: no identity-map hits across requests."""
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


@pytest.fixture
def lily_item(client):
    r = client.post(f"{INV}/items", headers=OWNER, json={
        "name": "Onion", "unit": "kg", "current_quantity": 20, "min_threshold": 2, "cost_per_unit": 40,
    })
    assert r.status_code == 201, r.text
    return r.json()


# --- branch from the login -------------------------------------------------

def test_the_same_name_at_the_other_cafe_is_no_clash(client, lily_item):
    r = client.post(f"{INV}/items", headers=OWNER_AT_MK, json={"name": "onion", "unit": "kg"})
    assert r.status_code == 201, r.text


def test_mk_admin_cannot_read_or_touch_lilys_data(client, lily_item):
    assert [i["id"] for i in client.get(f"{INV}/items", headers=LILY).json()["items"]] == [lily_item["id"]]
    assert client.get(f"{INV}/items", headers=MARYS).json()["items"] == []
    assert client.get(f"{INV}/items/{lily_item['id']}", headers=MARYS).status_code == 404
    r = client.post(f"{INV}/transactions/usage", headers=MARYS, json={"items": [{"item_id": lily_item["id"], "quantity": 1}]})
    assert r.status_code == 400
    assert D(client.get(f"{INV}/items/{lily_item['id']}", headers=LILY).json()["current_quantity"]) == 20


def test_mk_admin_naming_lily_is_refused_owner_may_switch(client, lily_item):
    assert client.get(f"{INV}/items", headers={**MARYS, "X-Branch": "lily"}).status_code == 403
    assert client.get(f"{INV}/items", headers={**LILY, "X-Branch": "mk"}).status_code == 403
    assert client.get(f"{INV}/items", headers={**OWNER, "X-Branch": "nope"}).status_code == 400
    assert len(client.get(f"{INV}/items", headers=OWNER).json()["items"]) == 1
    assert client.get(f"{INV}/items", headers=OWNER_AT_MK).json()["items"] == []


def test_mk_admin_is_refused_lilys_orders_menu_and_analytics(client):
    for path in ("/api/v1/orders", "/api/v1/menu", "/api/v1/admin/stats"):
        assert client.get(path, headers=MARYS).status_code == 403, path
        assert client.get(path, headers=LILY).status_code == 200, path
        assert client.get(path, headers=OWNER_AT_MK).status_code == 200, path


def test_rows_made_at_mk_are_marys(client, test_db):
    r = client.post(f"{INV}/items", headers=OWNER_AT_MK, json={"name": "Milk", "unit": "L"})
    assert r.status_code == 201, r.text
    # A session with no branch set reads Lily's rows only.
    assert test_db.get(InventoryItem, r.json()["id"]) is None
    test_db.info["branch"] = "mk"
    assert test_db.get(InventoryItem, r.json()["id"]).branch == "mk"
    assert client.get(f"{INV}/items", headers=LILY).json()["items"] == []
    assert client.post("/api/v1/waste", headers=MARYS, json={"item": "Milk", "quantity": "1 L"}).status_code in (200, 201)
    assert client.get("/api/v1/waste", headers=LILY).json() == []
    assert len(client.get("/api/v1/waste", headers=OWNER_AT_MK).json()) == 1


def test_mk_admin_login_carries_branch(client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MK_ADMIN_PASSWORD", "")
    assert client.post("/api/v1/auth/login", json={"username": "mk_admin", "password": ""}).status_code == 401
    monkeypatch.setattr(settings, "MK_ADMIN_PASSWORD", "mk-secret")
    r = client.post("/api/v1/auth/login", json={"username": "mk_admin", "password": "mk-secret"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/v1/auth/verify", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["role"], me["branch"]) == ("admin", "mk")


# --- transfers ---------------------------------------------------------------

def test_transfer_send_receive_adjusted(client, lily_item):
    r = client.post(f"{MK}/transfers", headers=LILY, json={"item_id": lily_item["id"], "quantity": 5})
    assert r.status_code == 201, r.text
    t = r.json()
    assert (t["status"], D(t["unit_price"]), D(t["quantity_sent"])) == ("sent", 40, 5)
    assert D(client.get(f"{INV}/items/{lily_item['id']}", headers=LILY).json()["current_quantity"]) == 15
    # Mary's can't send, Lily can't receive.
    assert client.post(f"{MK}/transfers", headers=MARYS, json={"item_id": lily_item["id"], "quantity": 1}).status_code == 400
    assert client.post(f"{MK}/transfers/{t['id']}/receive", headers=LILY, json={}).status_code == 400

    # Both sides see it on its way; Mary's has no item yet.
    assert [x["status"] for x in client.get(f"{MK}/transfers", headers=MARYS).json()] == ["sent"]
    assert client.get(f"{INV}/items", headers=MARYS).json()["items"] == []

    r = client.post(f"{MK}/transfers/{t['id']}/receive", headers=MARYS, json={"quantity": 4, "note": "1 kg short"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["status"], D(got["quantity_received"]), got["receive_note"]) == ("adjusted", 4, "1 kg short")
    assert client.post(f"{MK}/transfers/{t['id']}/receive", headers=MARYS, json={}).status_code == 409

    [mk_item] = client.get(f"{INV}/items", headers=MARYS).json()["items"]
    assert mk_item["id"] == got["to_item_id"] != lily_item["id"]
    assert (mk_item["name"], D(mk_item["current_quantity"]), D(mk_item["cost_per_unit"])) == ("Onion", 4, 40)

    # Lily's price moves; the next transfer reuses Mary's item at the new price.
    client.patch(f"{INV}/items/{lily_item['id']}", headers=OWNER, json={"cost_per_unit": 50})
    t2 = client.post(f"{MK}/transfers", headers=LILY, json={"item_id": lily_item["id"], "quantity": 2}).json()
    assert client.post(f"{MK}/transfers/{t2['id']}/receive", headers=MARYS, json={}).json()["status"] == "received"
    [mk_item] = client.get(f"{INV}/items", headers=MARYS).json()["items"]
    assert (D(mk_item["current_quantity"]), D(mk_item["cost_per_unit"])) == (6, 50)

    # All purchases happen at Lily.
    assert client.post(f"{INV}/transactions/purchase", headers=MARYS, json={"items": [{"item_id": mk_item["id"], "quantity": 1}]}).status_code == 400

    # Mary's sheet shows what it received as its In; Lily's shows the transfer out as used, not wastage.
    mk_sheet = client.get(f"{INV}/purchases", headers=MARYS).json()
    assert sorted(D(p["quantity"]) for p in mk_sheet["purchases"]) == [2, 4]
    assert sorted(D(p["total_amount"]) for p in mk_sheet["purchases"]) == [100, 160]
    assert D(mk_sheet["total_amount"]) == 0     # nothing was spent: it came from Lily
    client.post(f"{INV}/transactions/purchase", headers=LILY, json={"items": [{"item_id": lily_item["id"], "quantity": 1, "total_amount": 40}]})
    row = client.get(f"{INV}/purchases", headers=LILY).json()["items"][str(lily_item["id"])]
    assert row["used"] is not None and D(row["used"]) == 7


# --- daily sales -------------------------------------------------------------

def test_sales_maths_and_edit_history(client):
    day = access.business_today().isoformat()
    assert client.put(f"{MK}/sales/{day}", headers=LILY, json={"orders": 1, "cash": 1, "upi": 0, "card": 0}).status_code == 400
    r = client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 40, "cash": "3000.50", "upi": "4500", "card": "499.50"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (D(body["total"]), D(body["average"]), body["edits"]) == (D("8000.00"), D("200.00"), [])

    # A change needs a reason; the history keeps old and new.
    assert client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 41, "cash": 3000, "upi": 4500, "card": 500}).status_code == 422
    r = client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 0, "cash": 0, "upi": 0, "card": 0, "reason": "typo"})
    body = r.json()
    assert body["average"] is None and D(body["total"]) == 0
    [edit] = body["edits"]
    assert (edit["old"]["orders"], edit["new"]["orders"], edit["reason"]) == (40, 0, "typo")

    # Mary's sales never show at Lily.
    assert client.get(f"{MK}/sales", headers=LILY, params={"start": day, "end": day}).json() == []
    assert len(client.get(f"{MK}/sales", headers=MARYS, params={"start": day, "end": day}).json()) == 1


def test_sales_edit_history_is_append_only(client, test_db):
    day = access.business_today().isoformat()
    client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 1, "cash": 1, "upi": 0, "card": 0})
    client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 2, "cash": 1, "upi": 0, "card": 0, "reason": "late order"})
    from sqlalchemy import text
    with pytest.raises(Exception, match="append-only"):
        test_db.execute(text("DELETE FROM daily_sales_edits"))
    test_db.rollback()
    test_db.info["branch"] = "mk"
    assert test_db.query(DailySalesEdit).count() == 1


# --- cash counter --------------------------------------------------------------

def _open(client, headers):
    zero = {f"opening_{k}": 0 for k in ("500s", "200s", "100s", "50s", "20s", "10s")}
    return client.post("/api/v1/cash-counter/open", headers=headers, json={**zero, "opening_100s": 10})


def test_each_branch_has_its_own_cash_counter(client):
    assert _open(client, LILY).status_code == 201
    assert _open(client, MARYS).status_code == 201          # same day, other branch
    assert _open(client, MARYS).status_code == 400          # but only one per branch
    day = access.business_today().isoformat()
    client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 3, "cash": 600, "upi": 0, "card": 0})
    today = client.get("/api/v1/cash-counter/today", headers=MARYS).json()
    assert today["cash_payments_total"] == 600
    lily = client.get("/api/v1/cash-counter/today", headers=LILY).json()
    assert lily["cash_payments_total"] == 0


# --- fail closed -----------------------------------------------------------------

LILY_ONLY_GETS = ["/api/v1/orders", "/api/v1/menu", "/api/v1/admin/stats", "/api/v1/config",
                  "/api/v1/settings", "/api/v1/ask/digest", "/api/v1/print-jobs/status",
                  "/api/v1/analytics/revenue"]


@pytest.mark.parametrize("path", LILY_ONLY_GETS)
def test_mk_admin_is_refused_every_lily_only_router(client, path):
    assert client.get(path, headers=MARYS).status_code == 403


def test_every_router_declares_a_branch_scope():
    """Every endpoint module is mounted with a scope; only login and categories go unguarded."""
    import pkgutil
    from app.api.v1 import endpoints
    from app.api.v1.router import _ROUTERS
    mounted = {m.__name__.rsplit(".", 1)[1]: scope for m, _, _, scope in _ROUTERS}
    modules = {n for _, n, _ in pkgutil.iter_modules(endpoints.__path__)
               if hasattr(__import__(f"app.api.v1.endpoints.{n}", fromlist=["router"]), "router")}
    assert set(mounted) == modules
    assert {n for n, s in mounted.items() if s == "shared"} == {"auth", "categories"}


def test_db_get_does_not_cross_branches(client, lily_item, test_db):
    test_db.info["branch"] = "mk"
    assert test_db.get(InventoryItem, lily_item["id"]) is None
    assert client.get(f"{INV}/items/{lily_item['id']}", headers=OWNER_AT_MK).status_code == 404


def test_bulk_update_and_delete_stay_in_branch(client, lily_item, test_db):
    from sqlalchemy import delete, update
    test_db.info["branch"] = "mk"
    assert test_db.execute(update(InventoryItem).values(min_threshold=99)).rowcount == 0
    assert test_db.query(InventoryItem).filter(InventoryItem.id == lily_item["id"]).delete() == 0
    assert test_db.execute(delete(InventoryItem)).rowcount == 0
    test_db.commit()
    test_db.info["branch"] = "lily"
    assert test_db.get(InventoryItem, lily_item["id"]).min_threshold != 99


def test_login_names_must_differ(monkeypatch):
    from app.core.config import settings
    from app.core.security import check_login_names
    check_login_names()
    monkeypatch.setattr(settings, "MK_ADMIN_USERNAME", settings.ADMIN_USERNAME)
    with pytest.raises(RuntimeError, match="must all differ"):
        check_login_names()


# --- transfer guards ----------------------------------------------------------------

def test_transfer_quantity_guards(client, lily_item):
    assert client.post(f"{MK}/transfers", headers=LILY, json={"item_id": lily_item["id"], "quantity": 21}).status_code == 422
    t = client.post(f"{MK}/transfers", headers=LILY, json={"item_id": lily_item["id"], "quantity": 5}).json()
    rcv = f"{MK}/transfers/{t['id']}/receive"
    assert client.post(rcv, headers=MARYS, json={"quantity": 6, "note": "extra"}).status_code == 422
    assert client.post(rcv, headers=MARYS, json={"quantity": 4}).status_code == 422
    assert client.post(rcv, headers=MARYS, json={"quantity": 4, "note": "  "}).status_code == 422
    assert client.post(rcv, headers=MARYS, json={"quantity": 4, "note": "1 short"}).status_code == 200
    assert client.post(rcv, headers=MARYS, json={}).status_code == 409
    [mk_item] = client.get(f"{INV}/items", headers=MARYS).json()["items"]
    assert D(mk_item["current_quantity"]) == 4


def test_sales_edit_history_refuses_update_too(client, test_db):
    day = access.business_today().isoformat()
    client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 1, "cash": 1, "upi": 0, "card": 0})
    client.put(f"{MK}/sales/{day}", headers=MARYS, json={"orders": 2, "cash": 1, "upi": 0, "card": 0, "reason": "late"})
    from sqlalchemy import text
    with pytest.raises(Exception, match="append-only"):
        test_db.execute(text("UPDATE daily_sales_edits SET reason = 'x'"))
    test_db.rollback()


def test_each_branch_has_its_own_attendance_settings(client):
    """Mary's staff pages read and write Mary's settings row, not Lily's (was a 500 once Lily had one)."""
    staff = "/api/v1/staff"
    assert client.put(f"{staff}/settings", headers=OWNER, json={"weekly_offs": [0], "paid_leaves_per_month": 2}).status_code == 200
    r = client.get(f"{staff}/settings", headers=OWNER_AT_MK)
    assert r.status_code == 200, r.text
    assert r.json()["weekly_offs"] == []
    assert client.put(f"{staff}/settings", headers=OWNER_AT_MK, json={"weekly_offs": [6]}).status_code == 200
    assert client.get(f"{staff}/settings", headers=OWNER).json()["weekly_offs"] == [0]
    assert client.get(f"{staff}/settings", headers=OWNER_AT_MK).json()["weekly_offs"] == [6]
