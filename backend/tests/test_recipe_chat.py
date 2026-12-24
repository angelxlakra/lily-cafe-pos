"""Recipe chat with the model replaced by canned readings.

Covers what code is responsible for: ids are checked, units are checked, nothing
ambiguous is picked silently, a line the owner touched survives the model, and a
draft that is ready saves through the ordinary /costing endpoints.
"""

from decimal import Decimal

import pytest

from app.api.v1.endpoints.recipe_chat import extractor_factory
from app.main import app
from app.models.inventory_models import InventoryItem
from app.recipe_chat.llm import ExtractedLine, ExtractedRecipe, Extraction

API = "/api/v1"


class FakeExtractor:
    def __init__(self, extraction: Extraction):
        self.extraction, self.calls = extraction, []

    def extract(self, text, kind_hint, catalogue, card):
        self.calls.append((text, kind_hint, catalogue, card))
        return self.extraction


def recipe(lines, key=None, kind="unknown", name=None, batch_makes=None, ignored=()) -> ExtractedRecipe:
    return ExtractedRecipe(key=key, name=name, kind=kind, batch_makes=batch_makes, batch_unit_as_said=None,
                           lines=lines, ignored=list(ignored))


def reading(lines, rkey=None, subject_kind="unknown", subject_name=None, batch_makes=None, ignored=()) -> Extraction:
    """One recipe. rkey is the open card's key when the message is about that card."""
    return Extraction(recipes=[recipe(lines, rkey, subject_kind, subject_name, batch_makes, ignored)])


def xline(heard, item_id, quantity, unit, name=None, alternatives=(), key=None, brand=None) -> ExtractedLine:
    return ExtractedLine(key=key, heard=heard, name_as_said=name or heard, brand_as_said=brand, item_id=item_id,
                         alternatives=list(alternatives), quantity=quantity, unit_as_said=unit)


@pytest.fixture
def stock(test_db):
    def add(name, unit="kg", **kw):
        item = InventoryItem(name=name, unit=unit, **kw)
        test_db.add(item)
        test_db.commit()
        return item
    return {
        "haldi": add("Turmeric powder", price_amount=Decimal("120"), price_qty=Decimal("1"), price_unit="kg"),
        "jeera": add("Cumin seeds", price_amount=Decimal("400"), price_qty=Decimal("1"), price_unit="kg"),
        "onion": add("Onion"),
        "amul": add("Butter", brand="Amul"),
        "local": add("Butter", brand="Local"),
        "chilli": add("Chilli oil", unit="pcs", count_mode="presence"),
        "oldsalt": add("Salt", is_active=False),
        "cream": add("Fresh cream", brand="Mother Dairy"),
    }


def use(extraction):
    fake = FakeExtractor(extraction)
    app.dependency_overrides[extractor_factory] = lambda: (lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def _clear_override():
    yield
    app.dependency_overrides.pop(extractor_factory, None)


def post(client, headers, text="", active=None, hint=None):
    r = client.post(f"{API}/recipe-chat/turn", headers=headers, json={"text": text, "active": active, "kind_hint": hint})
    assert r.status_code == 200, r.text
    return r.json()


def turn(client, headers, text="", draft=None, hint=None):
    """The one card a single-recipe turn gives back."""
    (card,) = post(client, headers, text, draft, hint)["drafts"]
    return card


def test_spoon_unit_is_asked_then_answer_makes_it_ready(client, owner_headers, stock):
    use(reading(
        [xline("haldi do chammach", stock["haldi"].id, 2, "chammach", name="haldi", alternatives=[]),
         xline("jeera 5 gram", stock["jeera"].id, 5, "gram", name="Cumin seeds")],
        subject_kind="made", subject_name="Garam mix"))
    d = turn(client, owner_headers, "garam mix: haldi do chammach, jeera 5 gram", hint="made")
    haldi, jeera = d["lines"]
    assert haldi["status"] == "check" and haldi["question"] == "How many g is 2 chammach of Turmeric powder?"
    assert jeera["status"] == "ok" and jeera["unit"] == "g" and jeera["question"] is None
    assert d["ready"] is False

    # She types "8" grams on the row: no model call, the server re-checks.
    haldi.update(quantity=8, unit="g", locked=True, confirmed=True)
    d["subject"].update(kind="made", name="Garam mix")
    d = turn(client, owner_headers, "", d)
    assert d["lines"][0]["question"] is None and d["lines"][0]["status"] == "ok"
    # A made item that doesn't exist yet still needs creating before it can be saved.
    assert d["subject"]["can_create"] is True and d["ready"] is False


def test_two_butters_are_never_picked_silently(client, owner_headers, stock):
    # The model picked Amul; she only said "butter", and Local butter exists too.
    use(reading([xline("butter 20 g", stock["amul"].id, 20, "g", name="butter")]))
    (line,) = turn(client, owner_headers, "butter 20 g")["lines"]
    assert line["status"] == "ask" and line["item_id"] is None
    assert {c["brand"] for c in line["candidates"]} == {"Amul", "Local"}
    # Naming the brand is a match.
    use(reading([xline("amul butter 20 g", stock["amul"].id, 20, "g", name="Amul butter")]))
    (line,) = turn(client, owner_headers, "amul butter 20 g")["lines"]
    assert line["status"] == "ok" and line["item_id"] == stock["amul"].id


def test_model_picked_match_needs_a_tap_and_invented_ids_are_dropped(client, owner_headers, stock):
    use(reading([
        xline("pyaaz 2", stock["onion"].id, 2, "kg", name="pyaaz", alternatives=[stock["jeera"].id]),
        xline("namak", stock["oldsalt"].id, 1, "kg", name="namak"),      # retired
        xline("kuch", 99999, 1, "kg", name="kuch"),                       # invented
    ]))
    onion, salt, ghost = turn(client, owner_headers, "x")["lines"]
    assert onion["status"] == "check" and [c["id"] for c in onion["candidates"]] == [stock["jeera"].id]
    assert salt["status"] == "ask" and salt["item_id"] is None
    assert ghost["status"] == "ask" and "couldn't find" in ghost["question"]


def test_owner_edits_survive_the_next_model_turn(client, owner_headers, stock):
    use(reading([xline("pyaaz", stock["onion"].id, 2, "kg", name="pyaaz")]))
    d = turn(client, owner_headers, "pyaaz 2 kilo")
    d["lines"][0].update(quantity=3, locked=True, confirmed=True)
    key = d["lines"][0]["key"]
    # The model now "re-reads" the line as 9 kg and adds one more.
    use(reading([xline("pyaaz", stock["onion"].id, 9, "kg", name="pyaaz", key=key),
                 xline("jeera 5 g", stock["jeera"].id, 5, "g", name="Cumin seeds")], rkey=d["key"]))
    d = turn(client, owner_headers, "jeera 5 gram bhi", d)
    assert [l["quantity"] for l in d["lines"]] == [3, 5]
    # And a model that forgets the touched line can't drop it.
    use(reading([xline("jeera 5 g", stock["jeera"].id, 5, "g", name="Cumin seeds")], rkey=d["key"]))
    d = turn(client, owner_headers, "kuch nahi", d)
    assert len(d["lines"]) == 2


def test_presence_items_take_no_amount(client, owner_headers, stock):
    use(reading([xline("chilli oil", stock["chilli"].id, None, None, name="Chilli oil")]))
    (line,) = turn(client, owner_headers, "chilli oil")["lines"]
    assert line["status"] == "ok" and line["quantity"] == 1 and line["not_costed"] and line["question"] is None


def test_dish_needs_a_yield_and_a_ready_draft_saves_through_costing(client, owner_headers, stock, sample_menu_items):
    dish = sample_menu_items[0]
    use(reading([xline("jeera 5 g", stock["jeera"].id, 5, "g", name="Cumin seeds")],
                subject_kind="dish", subject_name=dish.name))
    d = turn(client, owner_headers, f"{dish.name}: jeera 5 g", hint="dish")
    assert d["subject"]["status"] == "ok" and d["subject"]["menu_item_id"] == dish.id
    assert d["batch_question"] and d["ready"] is False

    d["batch_makes"], d["batch_locked"] = 2, True
    d = turn(client, owner_headers, "", d)
    assert d["ready"] is True and d["questions"] == []

    # A match the model picked (not an exact name) blocks saving until it is confirmed.
    d["lines"][0]["name_as_said"] = "jeera"
    d = turn(client, owner_headers, "", d)
    assert d["lines"][0]["status"] == "check" and d["ready"] is False
    d["lines"][0].update(confirmed=True, locked=True)
    d = turn(client, owner_headers, "", d)
    assert d["ready"] is True

    # What the page does on Save: the same call the recipe page makes.
    body = {"menu_item_id": d["subject"]["menu_item_id"], "yield_units": d["batch_makes"], "history_note": "via recipe chat",
            "ingredients": [{"inventory_item_id": l["item_id"], "quantity": l["quantity"], "unit": l["unit"]} for l in d["lines"]]}
    saved = client.post(f"{API}/costing", headers=owner_headers, json=body)
    assert saved.status_code == 201, saved.text
    assert Decimal(saved.json()["breakdown"]["raw_material_cost"]) == Decimal("2.00")   # 5 g at ₹400/kg
    # Asking again about the same dish now says a recipe exists, so the page can warn before replacing it.
    d = turn(client, owner_headers, "", d)
    assert d["subject"]["existing_costing_id"] == saved.json()["id"]


def test_no_text_needs_no_key_and_unconfigured_server_refuses_text(client, owner_headers, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    assert post(client, owner_headers, "")["drafts"] == []  # settling is code only: no key, no model call
    r = client.post(f"{API}/recipe-chat/turn", headers=owner_headers, json={"text": "pyaaz 2 kilo"})
    assert r.status_code == 503


def test_model_failure_is_a_clean_502(client, owner_headers):
    class Boom:
        def extract(self, *a):
            raise RuntimeError("provider down")
    app.dependency_overrides[extractor_factory] = lambda: (lambda: Boom())
    r = client.post(f"{API}/recipe-chat/turn", headers=owner_headers, json={"text": "pyaaz 2 kilo"})
    assert r.status_code == 502 and "still in the box" in r.json()["detail"]


def test_an_expired_key_is_not_blamed_on_the_recipe(client, owner_headers):
    import httpx
    import openai

    class Expired:
        def extract(self, *a):
            response = httpx.Response(401, request=httpx.Request("POST", "https://api.openai.com"))
            raise openai.AuthenticationError("expired", response=response, body={"code": "expired_secret_key"})
    app.dependency_overrides[extractor_factory] = lambda: (lambda: Expired())
    r = client.post(f"{API}/recipe-chat/turn", headers=owner_headers, json={"text": "pyaaz 2 kilo"})
    assert r.status_code == 502 and "AI key" in r.json()["detail"]


def test_owner_only(client, auth_headers):
    r = client.post(f"{API}/recipe-chat/turn", headers=auth_headers, json={"text": ""})
    assert r.status_code in (401, 403)


def test_brand_is_separated_from_the_name(client, owner_headers, stock):
    # Model says Amul but she named Local: the code follows her brand, not the model's pick.
    use(reading([xline("local butter 20 g", stock["amul"].id, 20, "g", name="butter", brand="Local")]))
    (line,) = turn(client, owner_headers, "local butter 20 g")["lines"]
    assert line["status"] == "ok" and line["item_id"] == stock["local"].id

    # A different brand on a single item is a Check with a plain note, never silent.
    use(reading([xline("amul fresh cream 50 g", stock["cream"].id, 50, "g", name="fresh cream", brand="Amul")]))
    (line,) = turn(client, owner_headers, "amul fresh cream 50 g")["lines"]
    assert line["status"] == "check" and line["note"] == "You said Amul; this one is Mother Dairy."

    # The same brand, or no brand, is a plain match.
    use(reading([xline("fresh cream 50 g", stock["cream"].id, 50, "g", name="fresh cream")]))
    assert turn(client, owner_headers, "fresh cream 50 g")["lines"][0]["status"] == "ok"


def test_named_brand_settles_a_model_that_gave_up(client, owner_headers, stock):
    use(reading([xline("amul butter 100 g", None, 100, "g", name="butter", brand="Amul", alternatives=[stock["amul"].id, stock["local"].id])]))
    (line,) = turn(client, owner_headers, "amul butter 100 g")["lines"]
    assert line["status"] == "ok" and line["item_id"] == stock["amul"].id


def test_several_recipes_become_separate_cards(client, owner_headers, stock):
    use(Extraction(recipes=[
        recipe([xline("jeera 5 g", stock["jeera"].id, 5, "g", name="Cumin seeds")], kind="made", name="Garam mix"),
        recipe([xline("pyaaz 2 kilo", stock["onion"].id, 2, "kg", name="Onion")], kind="made", name="Onion fry"),
        recipe([xline("haldi 3 g", stock["haldi"].id, 3, "g", name="haldi")], kind="made", name="Haldi paste"),
    ]))
    r = post(client, owner_headers, "garam mix: jeera 5 g. onion fry: pyaaz 2 kilo. haldi paste: haldi 3 g")
    assert [d["subject"]["name"] for d in r["drafts"]] == ["Garam mix", "Onion fry", "Haldi paste"]
    assert [len(d["lines"]) for d in r["drafts"]] == [1, 1, 1]          # nothing folded into the first
    assert r["focus_key"] == r["drafts"][0]["key"]
    assert len({d["key"] for d in r["drafts"]}) == 3
    assert r["message"].startswith("Added 3 recipes: Garam mix (") and "Haldi paste (" in r["message"]


def test_a_new_dish_dictated_while_a_card_is_open_leaves_that_card_alone(client, owner_headers, stock):
    use(reading([xline("jeera 5 g", stock["jeera"].id, 5, "g", name="Cumin seeds")], subject_kind="made", subject_name="Garam mix"))
    open_card = turn(client, owner_headers, "garam mix: jeera 5 g")
    # About another dish (key null): a new card; the open one is not in the answer.
    fake = use(reading([xline("pyaaz 2 kilo", stock["onion"].id, 2, "kg", name="Onion")], subject_kind="made", subject_name="Onion fry"))
    r = post(client, owner_headers, "onion fry: pyaaz 2 kilo", open_card)
    assert [d["subject"]["name"] for d in r["drafts"]] == ["Onion fry"] and r["focus_key"] != open_card["key"]
    assert fake.calls[0][3].key == open_card["key"]                     # the model was told which card is open
    # About the open card (its key): the same card comes back changed.
    use(reading([xline("jeera 9 g", stock["jeera"].id, 9, "g", name="Cumin seeds", key=open_card["lines"][0]["key"])], rkey=open_card["key"]))
    r = post(client, owner_headers, "jeera 9 gram", open_card)
    assert [d["key"] for d in r["drafts"]] == [open_card["key"]] and r["drafts"][0]["lines"][0]["quantity"] == 9
    assert r["message"].startswith("Updated Garam mix")


def test_nothing_found_says_so(client, owner_headers):
    use(Extraction(recipes=[]))
    r = post(client, owner_headers, "kya haal hai")
    assert r["drafts"] == [] and "couldn't find a recipe" in r["message"]



def test_a_bare_count_takes_the_items_own_unit(client, owner_headers, test_db, stock):
    buns = InventoryItem(name="Bao bun", unit="pcs")
    test_db.add(buns)
    test_db.commit()
    use(reading([xline("bao bun 4", buns.id, 4, None, name="Bao bun"), xline("pyaaz 2", stock["onion"].id, 2, None, name="Onion")]))
    bun, onion = turn(client, owner_headers, "bao bun 4, pyaaz 2")["lines"]
    assert bun["question"] is None and bun["unit"] == "pcs"
    assert onion["question"] and "How many g is 2 of Onion" in onion["question"]   # a kg item still needs to be asked


def test_unmatched_items_get_look_alike_suggestions_from_the_inventory(client, owner_headers, test_db, stock):
    sugar = InventoryItem(name="Sugar", unit="kg"); powder = InventoryItem(name="Powdered sugar", unit="kg")
    test_db.add_all([sugar, powder]); test_db.commit()
    # The model offers nothing; the code still suggests the existing sugars, and not unrelated items.
    use(reading([xline("25 g brown sugar", None, 25, "g", name="brown sugar")]))
    (line,) = turn(client, owner_headers, "25 g brown sugar")["lines"]
    assert line["status"] == "ask" and line["question"] == "Which item is “brown sugar”?"
    assert {c["name"] for c in line["candidates"]} == {"Sugar", "Powdered sugar"}
    # Something with no look-alike says so plainly, and the page offers a new item.
    use(reading([xline("oregano 1 g", None, 1, "g", name="oregano")]))
    (line,) = turn(client, owner_headers, "oregano 1 g")["lines"]
    assert line["candidates"] == [] and "couldn't find" in line["question"]


# ---------------------------------------------------------------------------
# Saved sessions
# ---------------------------------------------------------------------------

SID = "a1b2c3d4e5f6"


def card(saved=False, handed_off=False, lines=1, name="Garam mix"):
    return {"key": "k" + name, "saved": saved, "handed_off": handed_off, "subject": {"name": name}, "lines": [{"key": f"l{i}"} for i in range(lines)]}


def put(client, headers, state, base=None, sid=SID):
    return client.put(f"{API}/recipe-chat/sessions/{sid}", headers=headers, json={"state": state, "base_version": base})


def test_session_saves_loads_and_lists(client, owner_headers):
    r = put(client, owner_headers, {"cards": [card(), card(name="Onion fry")], "activeKey": "kGaram mix"})
    assert r.status_code == 200 and r.json() == {"version": 1, "status": "open"}
    got = client.get(f"{API}/recipe-chat/sessions/{SID}", headers=owner_headers).json()
    assert got["version"] == 1 and got["state"]["activeKey"] == "kGaram mix"
    (summary,) = client.get(f"{API}/recipe-chat/sessions", headers=owner_headers).json()
    assert summary["id"] == SID and summary["recipes"] == ["Garam mix", "Onion fry"] and summary["left"] == 2
    assert summary["todo"] == ["Garam mix", "Onion fry"]


def test_a_save_from_an_older_copy_is_refused(client, owner_headers):
    put(client, owner_headers, {"cards": [card()]})
    assert put(client, owner_headers, {"cards": [card(lines=2)]}, base=1).json()["version"] == 2
    stale = put(client, owner_headers, {"cards": [card(lines=3)]}, base=1)
    assert stale.status_code == 409 and "another device" in stale.json()["detail"]


def test_finished_sessions_are_done_and_leave_the_list(client, owner_headers):
    # Saved, handed off to the recipe page, or empty: nothing left, so the session is done.
    r = put(client, owner_headers, {"cards": [card(saved=True), card(handed_off=True, name="B"), card(lines=0, name="C")]})
    assert r.json()["status"] == "done"
    assert client.get(f"{API}/recipe-chat/sessions", headers=owner_headers).json() == []
    # Still loadable for a day, so Back and a refresh work.
    assert client.get(f"{API}/recipe-chat/sessions/{SID}", headers=owner_headers).status_code == 200
    # Reopening a card ("Edit again") makes it open again.
    assert put(client, owner_headers, {"cards": [card(saved=False)]}, base=1).json()["status"] == "open"


def test_old_sessions_expire(client, test_db, owner_headers):
    from datetime import timedelta
    from app.core.business_day import utcnow
    from app.models.recipe_chat_models import RecipeChatSession

    put(client, owner_headers, {"cards": [card()]}, sid="open00000001")
    put(client, owner_headers, {"cards": [card(saved=True)]}, sid="done00000001")
    put(client, owner_headers, {"cards": [card()]}, sid="fresh0000001")
    for sid, days in (("open00000001", 15), ("done00000001", 2)):
        test_db.query(RecipeChatSession).filter_by(id=sid).update({"updated_at": utcnow() - timedelta(days=days)})
    test_db.commit()
    ids = [s["id"] for s in client.get(f"{API}/recipe-chat/sessions", headers=owner_headers).json()]
    assert ids == ["fresh0000001"]
    assert client.get(f"{API}/recipe-chat/sessions/done00000001", headers=owner_headers).status_code == 404


def test_delete_and_other_peoples_sessions(client, test_db, owner_headers):
    from app.models.recipe_chat_models import RecipeChatSession

    put(client, owner_headers, {"cards": [card()]})
    test_db.query(RecipeChatSession).filter_by(id=SID).update({"owner": "someone_else"})
    test_db.commit()
    assert client.get(f"{API}/recipe-chat/sessions/{SID}", headers=owner_headers).status_code == 404
    assert put(client, owner_headers, {"cards": [card()]}).status_code == 404       # can't take over her id
    client.delete(f"{API}/recipe-chat/sessions/{SID}", headers=owner_headers)         # and can't delete it
    assert test_db.query(RecipeChatSession).filter_by(id=SID).count() == 1
    test_db.query(RecipeChatSession).filter_by(id=SID).update({"owner": "lily_owner"})
    test_db.commit()
    mine = put(client, owner_headers, {"cards": [card()]}, sid="mine00000001")
    assert client.delete(f"{API}/recipe-chat/sessions/mine00000001", headers=owner_headers).status_code == 204
    assert client.get(f"{API}/recipe-chat/sessions/mine00000001", headers=owner_headers).status_code == 404 and mine.status_code == 200


def test_sessions_are_owner_only(client, auth_headers):
    assert client.get(f"{API}/recipe-chat/sessions", headers=auth_headers).status_code in (401, 403)
