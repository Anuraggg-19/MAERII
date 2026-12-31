"""Verified local knowledge reaches the material and market pages, without changing saved results."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from app import market_service, product_service, server
from app.server import app
from app.tekaim import outside
from app.tekaim.accounts import AccountService
from app.tekaim.config import Settings
from app.tekaim.engines import local_evidence
from app.tekaim.router import get_service
from tests.tekaim.test_ask import verified
from tests.tekaim.test_reviews import decide, submit

PRICE = {"sold": "Dried flowers", "amount": 80, "basis": "per kg", "place": "Weekly market", "period": "May"}
DRYING = {"plant_part": "Flowers", "drying": "In shade for 3 days", "storage": "In a closed tin"}


def prices(*rows, **more):
    return {"plant_part": "Flowers", "prices": [{**PRICE, **row} for row in rows], **more}


def page(view, mfp_id=25, client=None):
    response = (client or TestClient(app)).get(f"/api/tekaim/evidence/{mfp_id}", params={"view": view})
    assert response.status_code == 200, response.text
    return response.json()


def shown(view, group=None, **options):
    return [i["text"] for g in page(view, **options)["groups"] if group in (None, g["id"]) for i in g["items"]]


@pytest.fixture(autouse=True)
def nothing_leaves_maerii(monkeypatch):
    def refuse(*_):
        raise AssertionError("An outside service was contacted")
    monkeypatch.setattr(outside, "choose", refuse)
    monkeypatch.setattr(outside, "search", refuse)


def test_drying_and_price_reach_their_own_engine_without_asking(login):
    assert page("overview")["groups"] == page("market")["groups"] == []
    verified(login, answers=DRYING)
    verified(login, "coord2", prices({}))
    assert shown("overview") == ["In shade for 3 days", "In a closed tin"] == shown("making")
    assert shown("market") == ["Dried flowers: ₹80, per kg, Weekly market, May"]


def test_nothing_is_carried_to_another_material(login):
    verified(login, answers=DRYING)
    for view in ("overview", "making", "market"):
        assert page(view, 6)["groups"] == page(view, 10)["groups"] == []
    assert TestClient(app).get("/api/tekaim/evidence/999?view=market").status_code == 404
    assert TestClient(app).get("/api/tekaim/evidence/25?view=secret").status_code == 422


def test_two_methods_stay_separate_and_gaps_are_named(login):
    verified(login, answers={**DRYING, "storage": ""})
    verified(login, "coord2", {"plant_part": "Flowers", "drying": "In the sun for 6 days"})
    overview = page("overview")
    drying = next(g for g in overview["groups"] if g["id"] == "drying")
    assert len(drying["items"]) == drying["accounts"] == overview["accounts"] == 2
    assert "Storing and preserving" in overview["gaps"] and "Drying" not in overview["gaps"]


def test_waiting_and_unpermitted_knowledge_stays_out(login):
    submit(login("coord"), DRYING)
    verified(login, "coord2", DRYING, audience="internal")
    verified(login, "expert", DRYING, use_in_answers=False)
    for view in ("overview", "making", "market"):
        assert page(view)["groups"] == []


def test_private_sections_and_names_stay_out(login):
    verified(login, answers={**DRYING, "cleaning": "Sample Person washes them", "inherited": "Hidden family method"})
    for view in ("overview", "making", "market"):
        text = json.dumps(page(view))
        assert not any(private in text for private in ("Hidden", "Sample Person", "Sample Village", "sample-contact"))


def test_anonymous_contributors_show_no_place(login):
    verified(login, answers=DRYING, attribution="anonymous")
    item = page("overview")["groups"][0]["items"][0]
    assert item["state"] is None and "anonymous" in item["credit"]


def test_withdrawal_removes_the_account_and_what_was_worked_out_from_it(login):
    client, _, url = verified(login, answers=prices({}))
    verified(login, "coord2", prices({"amount": 70}, buyers="Traders"))
    assert [f["text"] for f in page("market")["findings"]] == [
        "2 accounts report ₹70 to ₹80 per kg for dried flowers, for the same state, market and season."]
    client.post(url + "/withdraw")
    after = page("market")
    assert after["findings"] == [] and after["accounts"] == 1 and "80" not in json.dumps(after["groups"])
    assert shown("market", "buyers") == ["Traders"]


def test_a_correction_and_a_report_reach_the_engines(login):
    client, item, _ = verified(login, answers=DRYING)
    draft = client.post(f"/api/tekaim/contributions/{item['contribution_id']}/correction", json={"reason": "It takes longer"})
    draft = draft.json()["contribution"]
    new = submit(client, {**DRYING, "drying": "In shade for 5 days"}, draft)
    assert shown("overview", "drying") == ["In shade for 3 days"]  # not before a person approves it
    reviewer = login("reviewer")
    decide(reviewer, new, "start")
    assert decide(reviewer, new, "verify").status_code == 200
    assert shown("overview", "drying") == shown("making", "drying") == ["In shade for 5 days"]
    current = page("overview")["groups"][0]["items"][0]
    assert current["version"] == 2
    client.post("/api/tekaim/feedback", json={
        "mfp_id": 25, "topic": "drying", "kind": "privacy", "comment": "This names a person",
        "target": {"kind": "expert", "contribution_id": current["contribution_id"], "label": current["label"]},
    })
    assert page("overview")["groups"] == []


# ── Prices ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("other", [
    {"place": "Town shop"}, {"period": "December"}, {"basis": "per basket"}, {"place": None}, {"basis": "per litre"},
])
def test_unlike_prices_are_never_put_together(login, other):
    verified(login, answers=prices({}))
    verified(login, "coord2", prices({"amount": 300, **{k: v or "" for k, v in other.items()}}))
    found = page("market")["findings"]
    assert len(found) == 1 and "are not compared" in found[0]["text"] and "300" not in found[0]["text"]


def test_different_goods_are_not_mentioned_together(login):
    verified(login, answers=prices({}))
    verified(login, "coord2", prices({"sold": "Mahua sweets", "amount": 300}))
    assert page("market")["findings"] == [] and len(shown("market", "prices")) == 2


def test_units_are_converted_only_when_certain_and_gaps_are_flagged(login):
    verified(login, answers=prices({"amount": 8000, "basis": "per quintal"}, {"basis": "per basket", "place": "", "period": ""}))
    first, second = page("market")["groups"][0]["items"]
    assert first["per_unit"] == "₹80 per kg" and first["missing"] == []
    assert second["per_unit"] is None
    assert second["missing"] == ["where it was sold", "when"]
    assert first["clarify"] is None and second["clarify"] == "Please confirm the weight or pack size."


@pytest.mark.parametrize("amount,basis,rate", [
    *((100, basis, "₹200 per kg") for basis in ("1/2 kg", "½ kg", "0.5 kg", "500 g", "2 × 250 g")),
    (100, "2 x 500 g", "₹100 per kg"), (100, "2×500g", "₹100 per kg"),
    (150, "one basket of 5 kg", "₹30 per kg"), (90, "500 ml", "₹180 per litre"),
    *((100, basis, None) for basis in ("1/0 kg", "0 kg", "-2 kg", "1–2 kg", "2 x ? kg", "5 kg or 2 litres")),
])
def test_the_rate_shown_covers_the_whole_quantity(login, amount, basis, rate):
    verified(login, answers=prices({"amount": amount, "basis": basis}, costs=[{"type": "Transport", "amount": amount, "basis": basis}]))
    for group in page("market")["groups"]:
        item = group["items"][0]
        assert f"₹{amount}, {basis}" in item["text"]  # what the person reported is always kept
        assert item["per_unit"] == rate and bool(item["clarify"]) == (rate is None)


def test_the_same_rate_in_different_quantities_is_one_rate(login):
    verified(login, answers=prices({"amount": 100, "basis": "1/2 kg"}))
    verified(login, "coord2", prices({"amount": 200}))
    agreed = "2 accounts report ₹200 per kg for dried flowers, for the same state, market and season."
    assert [f["text"] for f in page("market")["findings"]] == [agreed]
    verified(login, "expert", prices({"amount": 5, "basis": "1–2 kg"}))
    found = [f["text"] for f in page("market")["findings"]]
    assert found[0] == agreed and len(found) == 2 and "not compared" in found[1]


def test_prices_and_costs_are_separate(login):
    verified(login, answers=prices({}, costs=[{"type": "Transport", "amount": 20, "basis": "per trip"}], season=["May"]))
    groups = {g["id"]: g["items"] for g in page("market")["groups"]}
    assert set(groups) == {"prices", "costs", "season"} and groups["costs"][0]["missing"] == []


def test_linked_repeats_count_once(login, store, monkeypatch):
    verified(login, answers=prices({}))
    verified(login, "coord2", prices({"amount": 70}))
    monkeypatch.setattr("app.tekaim.evidence._linked", lambda s, m, items: {c["contribution_id"]: "one" for c in items})
    assert local_evidence(store, 25, "market")["accounts"] == 1 and local_evidence(store, 25, "market")["findings"] == []


# ── The engines' own results ────────────────────────────────────────────────

SAVED_MARKET = {"status": "complete", "mfp_id": 25, "market_summary": {"demand_score": 0.42, "avg_price": 300},
                "top_products": [{"title": "Mahua sweets 500 g", "price": 300}]}
SAVED_PRODUCTS = {"product_categories": [{"category_name": "Food", "products": [{"name": "Mahua Laddu"}]}]}


@pytest.fixture(params=["saved", "new"])
def engines(request, monkeypatch):
    """Both engines, once returning an old saved result and once a new one."""
    item = {"mfp_id": 25, "name": "Mahua Flowers (dried)", "msp": 30}
    if request.param == "saved":
        monkeypatch.setattr(product_service, "_find_mfp_item", lambda i: item)
        monkeypatch.setattr(product_service, "latest_payload", lambda i, task: copy.deepcopy(SAVED_PRODUCTS))
        monkeypatch.setattr(market_service, "_find_mfp_item", lambda i: item, raising=False)
        monkeypatch.setattr(market_service, "latest_payload", lambda i, task: copy.deepcopy(SAVED_MARKET))
    else:
        monkeypatch.setattr(server, "analyze_market_realtime", lambda i: copy.deepcopy(SAVED_MARKET))
        monkeypatch.setattr(server, "get_product_categories", lambda i, refresh=False: {
            "status": "complete", **copy.deepcopy(SAVED_PRODUCTS)})

    def run():
        client = TestClient(app)
        market, products = (client.post(f"/api/materials/25/{task}") for task in ("market", "categories"))
        assert market.status_code == products.status_code == 200, market.text + products.text
        products = products.json()
        products.pop("elapsed_seconds", None)
        return market.json(), products
    return run


def test_saved_and_new_results_are_unchanged_while_local_knowledge_comes_and_goes(login, engines):
    before = engines()
    assert before[0]["market_summary"]["demand_score"] == 0.42
    client, _, url = verified(login, answers={**prices({}), "drying": "In shade"})
    verified(login, "coord2", {"plant_part": "Flowers", "drying": "In the sun", "buyers": "Traders"})
    assert engines() == before
    assert shown("making", "drying") and shown("market", "prices")
    client.post(url + "/withdraw")
    assert engines() == before
    assert shown("making", "drying") == ["In the sun"]
    assert shown("market") == ["Traders"]


def test_switched_off_shows_nothing_and_engines_still_work(store, engines, monkeypatch):
    service = AccountService(store, Settings(enabled=False))
    monkeypatch.setitem(app.dependency_overrides, get_service, lambda: service)
    assert TestClient(app).get("/api/tekaim/evidence/25?view=market").status_code == 404
    assert engines()[0]["status"] == "complete"


def test_only_reviewers_get_a_link_to_the_account(login):
    verified(login, answers=DRYING)
    assert page("overview")["can_open"] is False
    for username, expected in (("reviewer", True), ("coord", False), ("expert", False), ("admin", False)):
        assert page("overview", client=login(username))["can_open"] is expected
    response = TestClient(app).get("/api/tekaim/evidence/25?view=overview")
    assert response.headers["cache-control"] == "no-store"
