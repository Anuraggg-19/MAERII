"""Expert profiles: consent first, private by role, history never lost."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim.accounts import AccountService
from app.tekaim.config import Settings
from app.tekaim.options import CONSENT_VERSION
from app.tekaim.router import get_service

PASSWORD = "forest-honey-1"
URL = "/api/tekaim/profiles"
# Invented sample data, not a real contributor.
PROFILE = {
    "name": "Sample Person", "state": "Odisha", "district": "Sample District", "block": None, "village": "Sample Village",
    "contributor_types": ["collector", "processor"], "mfp_ids": [25], "years_experience": 12,
    "language": "Odia", "contact": "sample-contact",
}
CONSENT = {
    "collect": True, "statement_version": CONSENT_VERSION, "audience": "public",
    "attribution": "named", "use_in_answers": True, "method": "verbal", "explained_in": "Odia",
}


@pytest.fixture
def login(store):
    service = AccountService(store, Settings(enabled=True))
    app.dependency_overrides[get_service] = lambda: service
    for username, role in (
        ("expert", "expert"), ("expert2", "expert"), ("coord", "coordinator"),
        ("coord2", "coordinator"), ("reviewer", "reviewer"), ("admin", "admin"),
    ):
        service.create_user(username, username, role, PASSWORD)

    def make(username):
        client = TestClient(app)
        assert client.post("/api/tekaim/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return client

    yield make
    app.dependency_overrides.pop(get_service)


def body(profile=None, consent=None):
    return {"profile": {**PROFILE, **(profile or {})}, "consent": {**CONSENT, **(consent or {})}}


def create(client, **changes):
    response = client.post(URL, json=body(**changes))
    assert response.status_code == 201, response.text
    return response.json()["profile"]


def test_expert_registers_self(login):
    expert = login("expert")
    profile = create(expert)
    assert profile["materials"] == ["Mahua Flowers (dried)"]
    assert profile["consent"]["method"] == "self" and profile["consent"]["version"] == 1
    assert profile["consent"]["recorded_by"] == "expert" and profile["can_edit"]
    assert expert.get(URL).json()["profiles"] == [profile]
    second = expert.post(URL, json=body())
    assert second.status_code == 422 and "already have" in second.json()["detail"]


def test_coordinator_registers_several_people(login):
    coordinator = login("coord")
    create(coordinator)
    create(coordinator, profile={"name": None}, consent={"attribution": "anonymous", "method": "written"})
    assert len(coordinator.get(URL).json()["profiles"]) == 2
    assert coordinator.post(URL, json=body(consent={"method": "self"})).status_code == 422


@pytest.mark.parametrize("consent", [
    {"collect": False}, {"statement_version": "old"}, {"audience": "everyone"},
    {"attribution": "maybe"}, {"explained_in": "Unknown"},
])
def test_nothing_is_saved_without_valid_consent(login, store, consent):
    assert login("expert").post(URL, json=body(consent=consent)).status_code == 422
    assert store.list_profiles() == []


@pytest.mark.parametrize("profile", [
    {"name": " "}, {"state": "Atlantis"}, {"district": " "}, {"contributor_types": []},
    {"contributor_types": ["king"]}, {"mfp_ids": []}, {"mfp_ids": [999]}, {"years_experience": 91},
    {"years_experience": -1}, {"language": "Unknown"}, {"village": "x" * 101},
])
def test_invalid_profiles_are_refused(login, store, profile):
    assert login("expert").post(URL, json=body(profile)).status_code == 422
    assert store.list_profiles() == []


def test_unanswered_experience_is_not_zero(login):
    assert create(login("coord"), profile={"years_experience": None})["years_experience"] is None
    assert create(login("coord"), profile={"years_experience": 0})["years_experience"] == 0


def test_other_contributors_cannot_see_or_change_a_profile(login):
    url = f"{URL}/{create(login('coord'))['profile_id']}"
    for username in ("coord2", "expert2"):
        other = login(username)
        assert other.get(URL).json()["profiles"] == []
        assert other.get(url).status_code == 404
        assert other.put(url, json=PROFILE).status_code == 404
        assert other.post(url + "/withdraw").status_code == 404
        assert other.post(url + "/consent", json=CONSENT).status_code == 404
    assert TestClient(app).get(url).status_code == 401


def test_reviewer_and_admin_read_but_do_not_edit(login):
    url = f"{URL}/{create(login('coord'))['profile_id']}"
    for username, contact in (("reviewer", None), ("admin", "sample-contact")):
        client = login(username)
        profile = client.get(url).json()["profile"]
        assert profile["name"] == "Sample Person" and profile["contact"] == contact
        assert not profile["can_edit"]
        assert client.put(url, json=PROFILE).status_code == 403
        assert client.post(URL, json=body()).status_code == 403


@pytest.mark.parametrize("attribution", ["anonymous", "role_place"])
def test_reviewer_does_not_see_the_name_of_unnamed_contributors(login, attribution):
    profile = create(login("coord"), consent={"attribution": attribution})
    seen = login("reviewer").get(URL).json()["profiles"][0]
    assert seen["name"] is None and seen["profile_id"] == profile["profile_id"]


def test_update_profile(login):
    coordinator = login("coord")
    url = f"{URL}/{create(coordinator)['profile_id']}"
    updated = coordinator.put(url, json={**PROFILE, "mfp_ids": [25, 6], "contact": None}).json()["profile"]
    assert updated["mfp_ids"] == [6, 25] and updated["contact"] is None
    assert coordinator.get(url).json()["profile"] == updated
    refused = coordinator.put(url, json={**PROFILE, "name": None})
    assert refused.status_code == 422 and "chose to be named" in refused.json()["detail"]


def test_consent_changes_keep_the_old_version(login):
    expert = login("expert")
    url = f"{URL}/{create(expert)['profile_id']}"
    changed = expert.post(url + "/consent", json={**CONSENT, "audience": "internal"}).json()["profile"]
    assert changed["consent"]["audience"] == "internal"
    assert [(c["version"], c["audience"]) for c in changed["consent_history"]] == [(2, "internal"), (1, "public")]


def test_withdrawal_hides_details_and_blocks_edits_until_consent_returns(login):
    expert, reviewer = login("expert"), login("reviewer")
    url = f"{URL}/{create(expert)['profile_id']}"
    withdrawn = expert.post(url + "/withdraw").json()["profile"]
    assert withdrawn["consent"]["status"] == "withdrawn" and not withdrawn["consent"]["use_in_answers"]
    assert expert.post(url + "/withdraw").status_code == 422
    assert expert.put(url, json=PROFILE).status_code == 422
    hidden = reviewer.get(url).json()["profile"]
    assert hidden["name"] is None and hidden["village"] is None and hidden["materials"] == []
    assert expert.post(url + "/consent", json=CONSENT).json()["profile"]["consent"]["version"] == 3
    assert reviewer.get(url).json()["profile"]["name"] == "Sample Person"


def test_parallel_consent_changes_get_unique_versions(login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    profile_id = create(login("coord"))["profile_id"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda i: store.add_consent(profile_id, {"consent_id": f"c{i}", "status": "given"}, "now"), range(8)))
    assert sorted(c["version"] for c in store.get_profile(profile_id)["consents"]) == list(range(1, 10))


def test_status_and_options(login):
    assert TestClient(app).get("/api/tekaim/status").json() == {"enabled": True}
    assert TestClient(app).get("/api/tekaim/options").status_code == 401
    assert login("expert").get("/api/tekaim/options").json()["consent"]["version"] == CONSENT_VERSION
