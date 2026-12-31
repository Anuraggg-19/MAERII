"""Approved knowledge can be corrected without losing or prematurely replacing anything."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.tekaim import demo
from app.tekaim.evidence import expert_sources
from app.tekaim.media import LocalFiles
from tests.tekaim.test_ask import ANSWERS, Fake, service, texts, verified
from tests.tekaim.test_contributions import URL, save
from tests.tekaim.test_media import PDF, photo, upload
from tests.tekaim.test_reviews import REVIEWS, decide, submit

FOUR = {**ANSWERS, "drying": "Dry in shade for 4 days"}
FIVE = {**ANSWERS, "drying": "Dry in shade for 5 days"}


def correct(client, item, reason="It takes five days, not four"):
    return client.post(f"{URL}/{item['contribution_id']}/correction", json={"reason": reason})


def proposed(client, item, answers=FIVE, **options):
    """Start a correction and submit it."""
    response = correct(client, item)
    assert response.status_code == 201, response.text
    return submit(client, answers, response.json()["contribution"], restricted_sections=["traditional"], **options)


def approve(reviewer, item):
    assert decide(reviewer, item, "start").status_code == 200
    return decide(reviewer, item, "verify")


def answer(asker):
    return texts(asker.ask(25, "How is it dried?"), "drying")[0]


def test_a_correction_replaces_the_old_version_only_after_approval(login, store):
    client, first, url = verified(login, answers=FOUR)
    reviewer, asker = login("reviewer"), service(store, Fake(web=[]))
    assert "4 days" in answer(asker)

    second = proposed(client, first)
    assert (second["version"], second["status"]) == (2, "submitted")
    assert "4 days" in answer(asker)
    decide(reviewer, second, "start")
    assert "4 days" in answer(asker)
    assert decide(reviewer, second, "reject", "Please check again").status_code == 200
    assert "4 days" in answer(asker)

    third = proposed(client, first)
    assert third["version"] == 3
    assert approve(reviewer, third).status_code == 200
    asked = asker.ask(25, "How is it dried?")
    assert "5 days" in texts(asked, "drying")[0] and "4 days" not in json.dumps(asked)
    assert [s["version"] for s in asked["sources"]] == [3]

    # The whole history stays readable to the contributor and the reviewer.
    history = [(1, "superseded"), (2, "rejected"), (3, "verified")]
    own = client.get(f"{URL}/{third['contribution_id']}").json()["contribution"]
    review = reviewer.get(f"{REVIEWS}/{first['contribution_id']}").json()["review"]
    for view in (own, review):
        assert [(v["version"], v["status"]) for v in view["versions"]] == history
    assert review["answers"]["drying"] == FOUR["drying"] and review["events"][-1]["action"] == "supersede"

    # Withdrawal takes every version out at once.
    client.post(url + "/withdraw")
    assert expert_sources(store, 25, [], None) == [] and "days" not in json.dumps(asker.ask(25, "How is it dried?"))
    assert reviewer.get(f"{REVIEWS}/{first['contribution_id']}").status_code == 404


def test_reviewer_sees_exactly_what_changed(login, store):
    client, first, url = verified(login, answers=FOUR)
    draft = correct(client, first).json()["contribution"]
    assert draft["answers"] == client.get(f"{URL}/{first['contribution_id']}").json()["contribution"]["answers"]
    assert draft["restricted_sections"] == ["traditional"]  # permissions are carried over, not widened
    profile = client.get(url).json()["profile"]
    client.put(url, json={**profile, "state": "Jharkhand"})
    upload(client, draft, PDF, caption="Notes")
    item = submit(client, FIVE, draft, restricted_sections=[])
    review = login("reviewer").get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]
    changed = {(c["section"], c["label"]): (c["before"], c["after"]) for c in review["changes"]}
    assert changed.pop(("Cleaning, drying and storing", "How do you dry it?")) == (FOUR["drying"], FIVE["drying"])
    assert changed.pop(("Traditional knowledge", "Who may see this section")) == ("MAERII team only", "As the consent allows")
    assert changed.pop(("Place", "State")) == ("Odisha", "Jharkhand")
    before, after = changed.pop(("Photos and files", "File"))
    assert before == "" and "Notes" in after
    assert changed == {}
    assert review["related"] == []  # its own earlier version is not a duplicate


def test_starting_and_submitting_a_correction_is_checked(login):
    client, first, url = verified(login)
    assert correct(client, first, " ").status_code == 422
    for other in ("coord2", "expert"):
        assert correct(login(other), first).status_code == 404
    assert correct(login("reviewer"), first).status_code == 403
    draft = correct(client, first).json()["contribution"]
    again = correct(client, first)
    assert again.status_code == 422 and "already in progress" in again.json()["detail"]
    unchanged = client.post(f"{URL}/{draft['contribution_id']}/submit", json={"revision": 1, "confirmed": True})
    assert unchanged.status_code == 422 and "Nothing has been changed" in unchanged.json()["detail"]
    assert client.get(f"{URL}/{draft['contribution_id']}/checks").json()["changes"] == []
    assert correct(client, draft).status_code == 422
    # Giving up a correction leaves the approved version alone, and another can start.
    assert client.delete(f"{URL}/{draft['contribution_id']}").status_code == 200
    assert correct(client, first).status_code == 201
    client.post(url + "/withdraw")
    assert correct(client, first).status_code == 422


def test_a_superseded_version_cannot_be_corrected_or_revived(login):
    client, first, _ = verified(login)
    reviewer = login("reviewer")
    assert approve(reviewer, proposed(client, first)).status_code == 200
    assert correct(client, first).status_code == 422
    for action in ("start", "verify", "hold", "release"):
        assert decide(reviewer, first, action, "x").status_code == 409


def test_each_version_keeps_its_own_files(login, media_dir):
    client, reviewer = login("coord"), login("reviewer")
    from tests.tekaim.test_contributions import start
    draft = start(client)
    upload(client, draft, photo(), caption="Old photo")
    first = submit(client, FOUR, draft)
    approve(reviewer, first)
    second = correct(client, first).json()["contribution"]
    copied = second["media"][0]
    assert client.patch(f"/api/tekaim/media/{copied['media_id']}", json={"private": True}).status_code == 200
    old = client.get(f"{URL}/{first['contribution_id']}").json()["contribution"]["media"][0]
    assert old["media_id"] != copied["media_id"] and old["private"] is False
    submit(client, FOUR, second)  # a privacy change alone is a real change
    assert client.delete(f"/api/tekaim/media/{copied['media_id']}").status_code == 409
    assert len(list(media_dir.iterdir())) == 2


def test_failed_copies_leave_nothing_behind(login, store, media_dir, monkeypatch):
    client, reviewer = login("coord"), login("reviewer")
    from tests.tekaim.test_contributions import start
    draft = start(client)
    upload(client, draft, photo())
    first = submit(client, FOUR, draft)
    approve(reviewer, first)
    with monkeypatch.context() as patch:
        patch.setattr(type(store), "create_correction", lambda *a: False)
        assert correct(client, first).status_code == 409
    assert len(list(media_dir.iterdir())) == 1
    for path in media_dir.iterdir():
        path.unlink()
    assert "missing" in correct(client, first).json()["detail"]


def test_hold_stops_use_at_once_and_can_be_released(login, store):
    client, first, _ = verified(login, answers=FOUR)
    reviewer, asker = login("reviewer"), service(store, Fake(web=[]))
    assert "4 days" in answer(asker)
    assert decide(reviewer, first, "hold").status_code == 422  # a reason is needed
    assert decide(reviewer, first, "hold", "Checking a concern").status_code == 200
    assert "4 days" not in json.dumps(asker.ask(25, "How is it dried?"))
    assert decide(reviewer, first, "release", "It is fine").status_code == 200
    assert "4 days" in answer(asker)
    # A held account can be corrected, and approving the correction ends the hold.
    decide(reviewer, first, "hold", "Wrong number")
    assert approve(reviewer, proposed(client, first)).status_code == 200
    assert "5 days" in answer(asker)


def test_reviewer_can_ask_for_a_correction_without_writing_it(login, store):
    client, first, _ = verified(login, answers=FOUR)
    reviewer = login("reviewer")
    url = f"{REVIEWS}/{first['contribution_id']}/request"
    assert client.post(url, json={"note": "x"}).status_code == 403
    assert reviewer.post(url, json={"note": "Is it really four days?"}).status_code == 200
    own = client.get(f"{URL}/{first['contribution_id']}").json()["contribution"]
    assert own["change_requested"] and own["status"] == "verified" and own["events"][-1]["note"] == "Is it really four days?"
    assert expert_sources(store, 25, [], None)


def test_what_was_submitted_is_kept_even_if_it_is_returned_and_rewritten(login, store):
    client, reviewer = login("coord"), login("reviewer")
    item = submit(client, FOUR)
    decide(reviewer, item, "start")
    decide(reviewer, item, "return", "Check the days")
    own = client.get(f"{URL}/{item['contribution_id']}").json()["contribution"]
    assert "snapshot" not in json.dumps(own)
    submit(client, FIVE, own)
    kept = [json.loads(json.loads(e["snapshot_json"])["answers_json"])["drying"]
            for e in store.list_events(item["contribution_id"]) if e["action"] == "submit"]
    assert kept == [FOUR["drying"], FIVE["drying"]]
    assert store.get_contribution(item["contribution_id"])["consent_id"]


def test_pilot_records_without_version_fields_still_work(login, store):
    """Records from before corrections existed need no migration."""
    client, first, _ = verified(login, answers=FOUR)
    raw = store.get_contribution(first["contribution_id"])
    assert not {"entry_id", "version", "parent_id"} & set(raw)
    own = client.get(f"{URL}/{first['contribution_id']}").json()["contribution"]
    assert own["version"] == 1 and len(own["versions"]) == 1
    assert approve(login("reviewer"), proposed(client, first)).status_code == 200
    assert [v["version"] for v in client.get(f"{URL}/{first['contribution_id']}").json()["contribution"]["versions"]] == [1, 2]


def test_samples_with_corrections_are_removed_completely(login, store, media_dir):
    client = login("coord")
    files = LocalFiles(media_dir)
    demo.add_samples(store, files, "coord")
    sample = next(c for c in store.list_submitted(25) if c["status"] == "verified")
    assert correct(client, sample).status_code == 201
    demo.remove_samples(store, files)
    assert store.list_versions(sample["contribution_id"]) == []


def test_competing_actions_have_one_winner(login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    client, first, _ = verified(login, answers=FOUR)
    reviewers = [login("reviewer"), login("reviewer2")]
    current = first
    for turn in range(6):
        with ThreadPoolExecutor(4) as pool:
            started = list(pool.map(lambda _: correct(client, current), range(4)))
        won = [r for r in started if r.status_code == 201]
        assert len(won) == 1, [r.status_code for r in started]
        item = submit(client, {**FOUR, "drying": f"Dry in shade for {10 + turn} days"}, won[0].json()["contribution"])
        decide(reviewers[0], item, "start")
        with ThreadPoolExecutor(4) as pool:
            codes = list(pool.map(lambda i: decide(reviewers[i % 2], item, "verify").status_code, range(4)))
        assert sorted(codes) == [200, 409, 409, 409]
        status = [v["status"] for v in client.get(f"{URL}/{item['contribution_id']}").json()["contribution"]["versions"]]
        assert status.count("verified") == 1 and status[-1] == "verified"
        current = item
