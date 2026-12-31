"""Submission and review: people decide, everything is recorded, consent always wins."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.tekaim.test_contributions import URL, save, start
from tests.tekaim.test_media import PDF, upload

REVIEWS = "/api/tekaim/reviews"
ANSWERS = {"plant_part": "Flowers", "season": ["March"], "drying": "one two three four five six seven eight nine"}


def submit(client, answers=ANSWERS, draft=None, **save_options):
    draft = draft or start(client)
    revision = save(client, draft, answers=answers, **save_options).json()["contribution"]["revision"]
    response = client.post(f"{URL}/{draft['contribution_id']}/submit", json={"revision": revision, "confirmed": True})
    assert response.status_code == 200, response.text
    return response.json()["contribution"]


def decide(client, item, action, note="", revision=None):
    body = {"action": action, "revision": revision or item["revision"], "note": note}
    return client.post(f"{REVIEWS}/{item['contribution_id']}/decision", json=body)


def test_full_path_to_verified_with_history(login):
    coord, reviewer = login("coord"), login("reviewer")
    item = submit(coord)
    assert item["status"] == "submitted"
    assert [r["contribution_id"] for r in reviewer.get(REVIEWS).json()["reviews"]] == [item["contribution_id"]]
    assert decide(reviewer, item, "start").json() == {"status": "under_review"}
    assert decide(reviewer, item, "verify", "Looks right").json() == {"status": "verified"}
    review = reviewer.get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]
    assert [(e["action"], e["by"]) for e in review["events"]] == \
        [("submit", "coord"), ("start", "reviewer"), ("verify", "reviewer")]
    own = coord.get(f"{URL}/{item['contribution_id']}").json()["contribution"]
    assert own["status"] == "verified" and own["events"][-1]["by"] == "Reviewer"


def test_submission_needs_confirmation_complete_answers_and_latest_revision(login):
    client = login("coord")
    draft = start(client)
    url = f"{URL}/{draft['contribution_id']}/submit"
    assert client.post(url, json={"revision": 1}).status_code == 422
    incomplete = client.post(url, json={"revision": 1, "confirmed": True})
    assert incomplete.status_code == 422 and "part of the plant" in incomplete.json()["detail"]
    save(client, draft, answers=ANSWERS)
    assert client.post(url, json={"revision": 1, "confirmed": True}).status_code == 409
    levels = {c["level"] for c in client.get(f"{URL}/{draft['contribution_id']}/checks").json()["checks"]}
    assert levels == {"note"}


def test_submitted_knowledge_is_frozen(login):
    client = login("coord")
    draft = start(client)
    media_id = upload(client, draft, PDF).json()["media"]["media_id"]
    item = submit(client, draft=draft)
    assert save(client, item, answers={}).status_code == 409
    assert upload(client, item, PDF + b"2").status_code == 409
    assert client.delete(f"/api/tekaim/media/{media_id}").status_code == 409
    assert client.patch(f"/api/tekaim/media/{media_id}", json={"private": True}).status_code == 409
    assert client.delete(f"{URL}/{item['contribution_id']}").status_code == 409


def test_return_for_changes_and_resubmit(login):
    client, reviewer = login("coord"), login("reviewer")
    item = submit(client)
    decide(reviewer, item, "start")
    assert decide(reviewer, item, "return", " ").status_code == 422
    assert decide(reviewer, item, "return", "Say how long drying takes").json() == {"status": "draft"}
    assert reviewer.get(f"{REVIEWS}/{item['contribution_id']}").status_code == 404
    own = client.get(f"{URL}/{item['contribution_id']}").json()["contribution"]
    assert own["events"][-1]["note"] == "Say how long drying takes"
    again = submit(client, draft=own)
    assert [e["action"] for e in again["events"]] == ["submit", "start", "return", "submit"]
    # A decision made on the earlier text cannot apply to the new text.
    decide(reviewer, again, "start")
    assert decide(reviewer, item, "verify").status_code == 409


def test_reject_needs_a_reason_and_is_final(login):
    reviewer = login("reviewer")
    item = submit(login("coord"))
    assert decide(reviewer, item, "verify").status_code == 409  # must be opened for review first
    decide(reviewer, item, "start")
    assert decide(reviewer, item, "reject").status_code == 422
    assert decide(reviewer, item, "reject", "Not about this material").json() == {"status": "rejected"}
    for action in ("start", "verify", "return"):
        assert decide(reviewer, item, action, "x").status_code == 409


def test_nobody_reviews_their_own_entry(login, store):
    item = submit(login("coord"))
    store.update_user("coord", {"role": "reviewer"})
    former = login("coord")
    assert former.get(REVIEWS).json()["reviews"][0]["can_decide"] is False
    refused = decide(former, item, "start")
    assert refused.status_code == 422 and "another reviewer" in refused.json()["detail"]


@pytest.mark.parametrize("username", ["coord", "expert", "admin"])
def test_only_reviewers_review(login, username):
    item = submit(login("coord"))
    other = login(username)
    assert other.get(REVIEWS).status_code == 403
    assert other.get(f"{REVIEWS}/{item['contribution_id']}").status_code == 403
    assert decide(other, item, "start").status_code == 403


def test_drafts_and_withdrawn_knowledge_are_hidden_from_reviewers(login):
    client, reviewer = login("coord"), login("reviewer")
    draft = start(client)
    draft_media = upload(client, draft, PDF).json()["media"]["media_id"]
    assert reviewer.get(REVIEWS).json()["reviews"] == []
    assert reviewer.get(f"{REVIEWS}/{draft['contribution_id']}").status_code == 404
    assert reviewer.get(f"/api/tekaim/media/{draft_media}").status_code == 404
    item = submit(client, draft=draft)
    assert reviewer.get(f"/api/tekaim/media/{draft_media}").content == PDF
    decide(reviewer, item, "start")
    client.post(f"/api/tekaim/profiles/{item['profile_id']}/withdraw")
    assert reviewer.get(REVIEWS).json()["reviews"] == []
    assert reviewer.get(f"{REVIEWS}/{item['contribution_id']}").status_code == 404
    assert reviewer.get(f"/api/tekaim/media/{draft_media}").status_code == 404
    assert decide(reviewer, item, "verify").status_code == 404


def test_reviewer_sees_flags_against_other_accounts(login):
    first, second = submit(login("coord")), submit(login("coord2"), {**ANSWERS, "season": ["May"]})
    review = login("reviewer").get(f"{REVIEWS}/{second['contribution_id']}").json()["review"]
    assert [r["contribution_id"] for r in review["related"]] == [first["contribution_id"]]
    assert {f["kind"] for f in review["related"][0]["flags"]} == {"duplicate", "contradiction"}


def test_same_file_is_flagged(login):
    ids = []
    for username in ("coord", "coord2"):
        client = login(username)
        draft = start(client)
        upload(client, draft, PDF)
        ids.append(submit(client, {"plant_part": "Flowers", "drying": username}, draft)["contribution_id"])
    review = login("reviewer").get(f"{REVIEWS}/{ids[1]}").json()["review"]
    assert "same file" in review["related"][0]["flags"][0]["text"]


def test_unnamed_expert_stays_unnamed_to_the_reviewer(login):
    expert, reviewer = login("expert"), login("reviewer")
    draft = start(expert)
    profile_url = f"/api/tekaim/profiles/{draft['profile_id']}"
    consent = {**expert.get(profile_url).json()["profile"]["consent"], "collect": True, "attribution": "anonymous"}
    assert expert.post(profile_url + "/consent", json=consent).status_code == 200
    item = submit(expert, draft=draft)
    response = reviewer.get(f"{REVIEWS}/{item['contribution_id']}")
    assert response.json()["review"]["contributor"] is None
    assert "Sample Person" not in response.text and '"expert"' not in response.text


def test_place_is_kept_as_submitted(login):
    client = login("coord")
    item = submit(client)
    profile_url = f"/api/tekaim/profiles/{item['profile_id']}"
    profile = client.get(profile_url).json()["profile"]
    assert client.put(profile_url, json={**profile, "state": "Kerala"}).status_code == 200
    assert login("reviewer").get(REVIEWS).json()["reviews"][0]["state"] == "Odisha"


def test_only_one_parallel_decision_wins(login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    item = submit(login("coord"))
    def go(i):
        event = {"event_id": f"e{turn}-{i}", "action": "x"}
        return store.transition(item["contribution_id"], [before], item["revision"], {"status": after}, event)
    with ThreadPoolExecutor(8) as pool:
        for turn in range(30):
            before, after = ("submitted", "under_review") if turn % 2 == 0 else ("under_review", "submitted")
            assert sum(bool(r) for r in pool.map(go, range(8))) == 1
    assert [e["number"] for e in store.list_events(item["contribution_id"])] == list(range(1, 32))
