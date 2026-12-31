"""A reviewer's decision about two accounts is kept, limited to reviewers, and changes neither account."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.tekaim.test_ask import ANSWERS, Fake, service, texts, verified
from tests.tekaim.test_contributions import start
from tests.tekaim.test_corrections import approve, proposed
from tests.tekaim.test_reviews import REVIEWS

SUN = {**ANSWERS, "drying": "Spread on a mat in sunlight for four days"}
SAME = {**ANSWERS, "drying": "Sun-dry on a mat for 96 hours"}


def related(reviewer, item, other):
    review = reviewer.get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]
    return next(r for r in review["related"] if r["contribution_id"] == other["contribution_id"])


def compare(reviewer, item, other, decision="duplicate", note="Read both", **changed):
    seen = related(reviewer, item, other)
    body = {"decision": decision, "note": note, "basis": seen["basis"], "revision": seen["comparison_revision"], **changed}
    return reviewer.post(f"{REVIEWS}/{item['contribution_id']}/comparisons/{other['contribution_id']}", json=body)


@pytest.fixture
def pair(login):
    first_client, first, _ = verified(login, answers=SUN)
    _, second, second_url = verified(login, "coord2", SAME)
    return first_client, first, second, second_url, login("reviewer")


def test_a_decision_is_kept_and_seen_from_both_sides(pair, store):
    _, first, second, _, reviewer = pair
    assert "duplicate" in {f["kind"] for f in related(reviewer, first, second)["flags"]}
    before = [store.get_contribution(i["contribution_id"]) for i in (first, second)]
    assert compare(reviewer, first, second, "unresolved", "Ask both again").status_code == 200
    assert compare(reviewer, second, first, "distinct", "Two households").status_code == 200
    for a, b in ((first, second), (second, first)):
        decision = related(reviewer, a, b)["decision"]
        assert decision["decision"] == "distinct" and decision["current"] is True
        assert [(e["action"], e["note"], e["by"]) for e in decision["events"]] == \
            [("unresolved", "Ask both again", "reviewer"), ("distinct", "Two households", "reviewer")]
    assert [store.get_contribution(i["contribution_id"]) for i in (first, second)] == before


def test_linked_repeats_count_once_but_both_stay_credited(pair, store):
    _, first, second, _, reviewer = pair
    ask = lambda: service(store, Fake(web=[])).ask(25, "How are the flowers dried?")
    assert ask()["expert_accounts"] == 2
    compare(reviewer, first, second)
    answer = ask()
    assert answer["expert_accounts"] == 1
    assert {SUN["drying"], SAME["drying"]} <= set(texts(answer, "drying"))
    compare(reviewer, first, second, "distinct")
    assert ask()["expert_accounts"] == 2


def test_a_new_version_needs_a_new_decision(pair, store):
    client, first, second, _, reviewer = pair
    compare(reviewer, first, second)
    newer = proposed(client, first, {**ANSWERS, "drying": "Dry in the shade on a tray for 6 days"})
    approve(reviewer, newer)
    seen = related(reviewer, newer, second)
    assert seen["decision"]["current"] is False and seen["decision"]["events"][0]["note"] == "Read both"
    assert service(store, Fake(web=[])).ask(25, "How are the flowers dried?")["expert_accounts"] == 2
    assert compare(reviewer, newer, second, "distinct").status_code == 200
    assert related(reviewer, newer, second)["decision"]["current"] is True


def test_outdated_or_incomplete_decisions_are_refused(pair):
    _, first, second, _, reviewer = pair
    assert compare(reviewer, first, second, note=" ").status_code == 422
    assert compare(reviewer, first, second, decision="merge").status_code == 422
    assert compare(reviewer, first, second, basis="other").status_code == 409
    assert compare(reviewer, first, second, revision=3).status_code == 409
    assert related(reviewer, first, second)["decision"] is None
    itself = f"{REVIEWS}/{first['contribution_id']}/comparisons/{first['contribution_id']}"
    assert reviewer.post(itself, json={"decision": "distinct", "note": "x", "basis": "", "revision": 0}).status_code == 404


def test_only_reviewers_who_recorded_neither_may_decide(pair, login, store):
    client, first, second, _, reviewer = pair
    seen = related(reviewer, first, second)
    body = {"decision": "distinct", "note": "x", "basis": seen["basis"], "revision": 0}
    url = f"{REVIEWS}/{first['contribution_id']}/comparisons/{second['contribution_id']}"
    for username in ("coord", "expert", "admin"):
        assert login(username).post(url, json=body).status_code == 403
    store.update_user("coord2", {"role": "reviewer"})
    former = login("coord2")
    assert related(former, first, second)["can_compare"] is False
    assert former.post(url, json=body).status_code == 422
    # The contributor's own view says nothing about other people's accounts.
    own = client.get(f"/api/tekaim/contributions/{first['contribution_id']}").json()["contribution"]
    assert "related" not in own


def test_drafts_and_withdrawn_accounts_are_never_compared(pair, login):
    _, first, second, second_url, reviewer = pair
    draft = start(login("coord2"))
    seen = related(reviewer, first, second)
    body = {"decision": "distinct", "note": "x", "basis": seen["basis"], "revision": 0}
    url = f"{REVIEWS}/{first['contribution_id']}/comparisons/"
    assert reviewer.post(url + draft["contribution_id"], json=body).status_code == 404
    login("coord2").post(second_url + "/withdraw")
    assert reviewer.post(url + second["contribution_id"], json=body).status_code == 404
    assert reviewer.get(f"{REVIEWS}/{first['contribution_id']}").json()["review"]["related"] == []


def test_samples_take_their_comparisons_with_them(pair, store):
    _, first, second, _, reviewer = pair
    compare(reviewer, first, second)
    store.update_profile(first["profile_id"], {"sample": True})
    store.delete_samples()
    assert store.list_comparisons(25) == []


def test_two_reviewers_cannot_overwrite_each_other(pair, login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    _, first, second, _, _ = pair
    clients = [login("reviewer"), login("reviewer2")]
    for turn in range(10):
        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(lambda i: compare(clients[i % 2], first, second, revision=turn).status_code, range(6)))
        assert sorted(codes) == [200] + [409] * 5
