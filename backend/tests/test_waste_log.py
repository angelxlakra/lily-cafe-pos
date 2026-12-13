"""Waste log: admin and owner add and read, corrections link both ways, the table refuses UPDATE/DELETE."""

from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.models.waste_models import WasteEntry

API = "/api/v1/waste"


def _headers(role):
    return {"Authorization": f"Bearer {create_access_token(data={'sub': f'{role}_user', 'role': role})}"}


def test_add_defaults_to_business_day_and_records_who(client, frozen_clock):
    r = client.post(API, headers=_headers("admin"), json={
        "item": "  Paneer tikka ", "quantity": "2 plates", "consumed_by": "Staff lunch", "made_by": "Ravi"})
    assert r.status_code == 201, r.text
    e = r.json()
    # 22:07 UTC on 20 Sep is 03:37 IST on 21 Sep: the business day is the 21st.
    assert e["day"] == "2026-09-21"
    assert (e["item"], e["recorded_by"], e["corrects_id"], e["corrected_by_id"]) == ("Paneer tikka", "admin_user", None, None)


def test_correction_links_both_ways_and_only_once(client):
    owner = _headers("owner")
    first = client.post(API, headers=owner, json={"day": "2026-12-01", "item": "Milk", "quantity": "1 L"}).json()
    fix = client.post(API, headers=owner, json={
        "day": "2026-12-01", "item": "Milk", "quantity": "2 L", "corrects_id": first["id"]}).json()
    assert fix["corrects_id"] == first["id"]

    again = client.post(API, headers=owner, json={"item": "Milk", "quantity": "3 L", "corrects_id": first["id"]})
    assert again.status_code == 409 and f"#{fix['id']}" in again.json()["detail"]
    assert client.post(API, headers=owner, json={"item": "x", "quantity": "1", "corrects_id": 999}).status_code == 404

    rows = {e["id"]: e for e in client.get(API, headers=_headers("admin")).json()}
    assert rows[first["id"]]["corrected_by_id"] == fix["id"]
    assert rows[fix["id"]]["corrected_by_id"] is None


def test_list_newest_first_and_filtered_by_days(client):
    h = _headers("admin")
    for day in ("2026-12-01", "2026-12-03", "2026-12-05"):
        client.post(API, headers=h, json={"day": day, "item": "Bread", "quantity": "1"})
    assert [e["day"] for e in client.get(API, headers=h).json()] == ["2026-12-05", "2026-12-03", "2026-12-01"]
    got = client.get(API, headers=h, params={"start": "2026-12-02", "end": "2026-12-03"}).json()
    assert [e["day"] for e in got] == ["2026-12-03"]


def test_needs_login_and_has_no_edit_or_delete(client):
    assert client.get(API).status_code == 401
    assert client.post(API, json={"item": "x", "quantity": "1"}).status_code == 401
    h = _headers("owner")
    entry = client.post(API, headers=h, json={"item": "x", "quantity": "1"}).json()
    for method in ("put", "patch", "delete"):
        assert getattr(client, method)(f"{API}/{entry['id']}", headers=h).status_code in (404, 405)


def test_table_refuses_update_and_delete():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    WasteEntry.__table__.create(engine)
    with engine.begin() as conn:
        conn.execute(WasteEntry.__table__.insert().values(
            day=date(2026, 12, 7), item="x", quantity="1", recorded_by="admin"))
    for sql in ("UPDATE waste_log SET item = 'y'", "DELETE FROM waste_log"):
        with pytest.raises(DatabaseError, match="append-only"):
            with engine.begin() as conn:
                conn.execute(text(sql))
    with engine.connect() as conn:
        assert conn.execute(text("SELECT item, branch FROM waste_log")).one() == ("x", "lily")
