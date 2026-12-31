"""What a device sends after working without internet arrives once, and never bypasses consent or review."""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim import options, questions
from app.tekaim.accounts import AccountService
from app.tekaim.config import Settings
from app.tekaim.router import get_service
from tests.tekaim.test_ask import sources
from tests.tekaim.test_contributions import URL
from tests.tekaim.test_media import media_in, photo, upload
from tests.tekaim.test_profiles import URL as PROFILES, body
from tests.tekaim.test_reviews import REVIEWS

new = lambda: str(uuid.uuid4())


def send_profile(client, key, **changes):
    return client.post(PROFILES, json={**body(**changes), "profile_id": key})


def send_draft(client, profile_id, key, mfp_id=25):
    return client.post(URL, json={"profile_id": profile_id, "mfp_id": mfp_id, "roles": ["collector"], "contribution_id": key})


def send_answers(client, key, revision, operation, drying="In shade"):
    return client.put(f"{URL}/{key}", json={
        "revision": revision, "answers": {"plant_part": "Flowers", "drying": drying}, "restricted_sections": [],
        "operation_id": operation,
    })


@pytest.fixture
def sent(login):
    """One interview, delivered once."""
    client, profile, draft, operation = login("coord"), new(), new(), new()
    assert send_profile(client, profile).status_code == 201
    assert send_draft(client, profile, draft).status_code == 201
    assert send_answers(client, draft, 1, operation).json()["contribution"]["revision"] == 2
    return client, profile, draft, operation


def test_sending_everything_twice_creates_one_of_each(sent, store, media_dir):
    client, profile, draft, operation = sent
    file = new()
    first = upload(client, {"contribution_id": draft}, photo(), upload_id=file).json()["media"]
    # The replies were lost, so the device sends all of it again.
    assert send_profile(client, profile).json()["profile"]["profile_id"] == profile
    assert send_draft(client, profile, draft).json()["contribution"]["revision"] == 2
    assert send_answers(client, draft, 1, operation).json()["contribution"]["revision"] == 2
    assert upload(client, {"contribution_id": draft}, photo(), upload_id=file).json()["media"] == first
    assert len(store.list_profiles()) == len(store.list_contributions(profile)) == 1
    assert len(media_in(client, {"contribution_id": draft})) == len(list(media_dir.iterdir())) == 1
    assert len(store.get_profile(profile)["consents"]) == 1


def test_syncing_never_submits_or_publishes(sent, login, store):
    _, _, draft, _ = sent
    reviewer = login("reviewer")
    assert reviewer.get(REVIEWS).json()["reviews"] == []
    assert reviewer.get(f"{REVIEWS}/{draft}").status_code == 404
    assert sources(store) == []


def test_other_answers_are_never_overwritten(sent):
    client, _, draft, _ = sent
    assert send_answers(client, draft, 1, new(), "Older").status_code == 409
    assert client.get(f"{URL}/{draft}").json()["contribution"]["answers"]["drying"] == "In shade"


def test_withdrawn_consent_is_not_restored_by_sending_again(sent, store):
    client, profile, draft, _ = sent
    client.post(f"{PROFILES}/{profile}/withdraw")
    assert send_profile(client, profile).json()["profile"]["consent"]["status"] == "withdrawn"
    for response in (
        send_answers(client, draft, 2, new()), send_draft(client, profile, new()),
        upload(client, {"contribution_id": draft}, photo(), upload_id=new()),
    ):
        assert response.status_code == 422 and "withdrawn" in response.json()["detail"]
    assert len(store.get_profile(profile)["consents"]) == 2


def test_an_old_consent_text_is_refused(login, store):
    response = send_profile(login("coord"), new(), consent={"statement_version": "draft-2"})
    assert response.status_code == 422 and store.list_profiles() == []


def test_device_time_is_kept_apart_from_server_time(login, store):
    key = new()
    assert send_profile(login("coord"), key, consent={"given_at": "2026-01-05T10:00:00+05:30"}).status_code == 201
    consent = store.get_profile(key)["consents"][0]
    assert consent["given_on_device_at"] == "2026-01-05T04:30:00+00:00" != consent["recorded_at"]
    for wrong in ("yesterday", "2026-01-05T10:00:00"):
        assert send_profile(login("coord"), new(), consent={"given_at": wrong}).status_code == 422


def test_ids_cannot_reach_other_peoples_records(sent, login):
    _, profile, draft, operation = sent
    other = login("coord2")
    assert send_profile(other, profile).status_code == 404
    assert send_draft(other, profile, draft).status_code == 404
    assert send_answers(other, draft, 1, operation).status_code == 404


def test_an_id_cannot_be_reused_for_something_else(sent):
    client, profile, draft, _ = sent
    assert send_draft(client, profile, draft, mfp_id=6).status_code == 409
    for wrong in ("x", "../../etc/passwd", draft.upper() + " "):
        assert send_draft(client, profile, wrong[:36]).status_code == 422
        assert send_profile(client, wrong[:36]).status_code == 422


def test_the_same_request_arriving_together_creates_one(login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    client = login("coord")
    with ThreadPoolExecutor(6) as pool:
        for _ in range(5):
            profile, draft, operation, file = new(), new(), new(), new()
            for request in (
                lambda _: send_profile(client, profile), lambda _: send_draft(client, profile, draft),
                lambda _: send_answers(client, draft, 1, operation),
                lambda _: upload(client, {"contribution_id": draft}, photo(), upload_id=file),
            ):
                codes = {r.status_code for r in pool.map(request, range(6))}
                assert codes <= {200, 201}, codes
            assert len(store.list_contributions(profile)) == len(store.list_media(draft)) == 1
            assert store.get_contribution(draft)["revision"] == 2


def test_the_kit_holds_only_what_an_interview_needs(sent, login):
    client, profile, _, _ = sent
    response = client.get("/api/tekaim/offline/kit")
    kit = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert [p["profile_id"] for p in kit["profiles"]] == [profile]
    assert kit["options"]["consent"]["version"] == options.CONSENT_VERSION
    assert kit["questionnaire"]["version"] == questions.QUESTIONNAIRE_VERSION and len(kit["materials"]) == 3
    for private in ("sample-contact", "Sample Village", "In shade"):
        assert private not in response.text
    assert login("coord2").get("/api/tekaim/offline/kit").json()["profiles"] == []
    for username in ("reviewer", "admin"):
        assert login(username).get("/api/tekaim/offline/kit").status_code == 403
    client.post(f"{PROFILES}/{profile}/withdraw")
    assert client.get("/api/tekaim/offline/kit").json()["profiles"] == []
    assert TestClient(app).get("/api/tekaim/offline/kit").status_code == 401


def test_offline_use_is_off_until_switched_on(store, monkeypatch):
    assert Settings().offline is False
    monkeypatch.setenv("TEKAIM_OFFLINE_ENABLED", "true")
    for enabled in (True, False):
        service = AccountService(store, Settings(enabled=enabled))
        monkeypatch.setitem(app.dependency_overrides, get_service, lambda: service)
        assert TestClient(app).get("/api/tekaim/status").json() == {"enabled": enabled, "offline": enabled}
