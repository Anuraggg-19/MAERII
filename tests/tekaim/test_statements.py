"""A report is about exactly one statement, and only that statement is affected."""
import json

import pytest

from app.tekaim.evidence import expert_sources
from tests.tekaim.test_ask import Fake, service, verified
from tests.tekaim.test_contributions import URL
from tests.tekaim.test_corrections import approve, proposed
from tests.tekaim.test_engines import page, prices
from tests.tekaim.test_feedback import FEEDBACK, act, report, resolve
from tests.tekaim.test_reviews import submit

ASK = "What price do buyers pay for Mahua flowers?"
TWO = prices({"amount": 80}, {"amount": 120})


def rows(where="page", asker=None):
    """{passage id: text} as Market Prices or Ask shows it."""
    if where == "page":
        return {i["passage_id"]: i["text"] for g in page("market")["groups"] if g["id"] == "prices" for i in g["items"]}
    answer = asker.ask(25, ASK)
    by_id = {s["id"]: s for s in answer["sources"]}
    return {by_id[x["source"]]["passage_id"]: x["text"] for s in answer["sections"] for x in s["statements"]}


def target(item, passage_id="prices:0", version=1, label="Price"):
    return {"kind": "expert", "contribution_id": item["contribution_id"], "version": version, "passage_id": passage_id, "label": label}


def exclude(login, item, passage_id="prices:0", **options):
    feedback = report(login("expert"), topic="market", target=target(item, passage_id, **options)).json()["feedback"]
    return resolve(login("reviewer"), feedback, "excluded")


@pytest.fixture
def world(login, store):
    client, item, url = verified(login, answers=TWO)
    asker = service(store, Fake([], []))
    assert set(rows()) == set(rows("ask", asker)) == {"prices:0", "prices:1"}  # both views agree and are warm
    return client, item, url, asker


@pytest.mark.parametrize("first,left", [("prices:0", "₹120"), ("prices:1", "₹80")])
def test_only_the_reported_price_disappears_everywhere(login, world, first, left):
    _, item, _, asker = world
    before = page("market")["accounts"]
    feedback = exclude(login, item, first)
    assert list(rows()) == list(rows("ask", asker)) == list({"prices:0", "prices:1"} - {first})
    assert left in str(rows()) and page("market")["accounts"] == before == asker.ask(25, ASK)["expert_accounts"] == 1
    act(login("reviewer"), feedback, "reopen")
    assert len(rows()) == len(rows("ask", asker)) == 2


def test_findings_are_worked_out_again_without_the_excluded_price(login, world):
    _, item, _, _ = world
    verified(login, "coord2", prices({"amount": 130}))
    assert "₹80 to ₹130" in page("market")["findings"][0]["text"]
    exclude(login, item)
    assert "₹120 to ₹130" in page("market")["findings"][0]["text"]


def test_identical_rows_are_told_apart(login):
    _, item, _ = verified(login, answers=prices({}, {}))
    exclude(login, item, "prices:1")
    assert list(rows()) == ["prices:0"]


def test_a_hidden_earlier_row_does_not_shift_the_others(login, store):
    _, item, _ = verified(login, answers=prices({"place": "Sample Person's shop"}, {"amount": 90}, {"amount": 95}))
    assert list(rows()) == ["prices:1", "prices:2"]
    exclude(login, item, "prices:1")
    assert list(rows()) == ["prices:2"]
    hidden = report(login("expert"), topic="market", target=target(item, "prices:0"))
    assert hidden.status_code == 422 and "Sample Person" not in hidden.text


def test_withdrawal_hides_every_row(login, world):
    client, item, url, asker = world
    feedback = exclude(login, item)
    client.post(url + "/withdraw")
    assert rows() == rows("ask", asker) == {}
    act(login("reviewer"), feedback, "reopen")
    assert rows() == {}


def test_a_report_never_reaches_a_corrected_version(login, world, store):
    client, item, _, _ = world
    done = exclude(login, item)
    late = report(login("expert"), topic="market", target=target(item, "prices:1")).json()["feedback"]
    draft = client.post(f"{URL}/{item['contribution_id']}/correction", json={"reason": "New prices"}).json()["contribution"]
    approve(login("reviewer"), submit(client, prices({"amount": 81}, {"amount": 121}), draft))
    assert len(rows()) == 2
    # A report left open cannot be used against the replacement, and the old one stays as history.
    reviewer = login("reviewer")
    act(reviewer, late, "start")
    response = act(reviewer, late, "resolve", "excluded")
    assert response.status_code == 422 and "updated" in response.json()["detail"] and len(rows()) == 2
    seen = {f["feedback_id"]: f for f in reviewer.get(FEEDBACK).json()["feedback"]}[done["feedback_id"]]
    assert (seen["outcome"], seen["version"], seen["source_state"], seen["statement"]) == ("excluded", 1, "updated", None)


@pytest.mark.parametrize("change", [
    {"passage_id": "prices:7"}, {"passage_id": "costs:0"}, {"passage_id": "nonsense"}, {"version": 2}, {"version": 0},
    {"version": None}, {"passage_id": None}, {"contribution_id": "unknown"},
])
def test_forged_stale_or_ambiguous_targets_are_refused(login, world, store, change):
    _, item, _, _ = world
    response = report(login("expert"), topic="market", target={**target(item), **change})
    assert response.status_code == 422 and store.list_feedback() == [] and len(rows()) == 2
    assert report(login("expert"), topic="drying", target=target(item)).status_code == 422
    if change == {"passage_id": None}:
        assert "Reload" in response.json()["detail"]


def test_the_reviewer_sees_which_statement_and_the_reporter_only_its_number(login, world):
    _, item, _, _ = world
    report(login("expert"), topic="market", target=target(item, "prices:1", label="Something else"))
    seen, mine = (login(who).get(FEEDBACK).json()["feedback"][0] for who in ("reviewer", "expert"))
    assert (seen["label"], seen["row"], seen["version"]) == ("Price", 2, 1) and "120" in seen["statement"]
    assert mine["row"] == 2 and "120" not in json.dumps(mine) and "statement" not in mine


def test_the_statement_id_never_goes_to_the_ai(login, world, store):
    fake = Fake([], [{"title": "P", "link": "https://example.org/a", "site": "e", "date": "", "text": "Mahua flowers sell at a good price"}])
    service(store, fake).ask(25, ASK)
    assert fake.prompts and "prices:0" not in fake.prompts[0]


# ── Reports made before statements had their own reference ──────────────────

def old_report(store, item, status="resolved", outcome="excluded", label="Price", topic="market"):
    saved = store.create_feedback({
        "feedback_id": "old", "kind": "interpretation", "comment": "An old report", "mfp_id": 25, "topic": topic,
        "target_kind": "expert", "contribution_id": item["contribution_id"], "version": 1, "label": label,
        "status": status, "outcome": outcome, "by_user_id": "someone", "by_role": "expert",
        "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00",
    }, {"event_id": "e", "action": "report", "note": "", "by_user_id": "someone", "by": "x", "by_role": "expert",
        "at": "2026-01-01T00:00:00+00:00"})
    return saved


def identify(client, passage_id):
    return client.post(f"{FEEDBACK}/old/decision", json={"action": "identify", "passage_id": passage_id})


def test_an_old_exclusion_protects_every_match_until_a_reviewer_says_which(login, world, store):
    _, item, _, asker = world
    old_report(store, item)
    assert rows() == rows("ask", asker) == {}
    reviewer = login("reviewer")
    seen = reviewer.get(FEEDBACK).json()["feedback"][0]
    assert [(r["passage_id"], r["row"]) for r in seen["choices"]] == [("prices:0", 1), ("prices:1", 2)]
    assert identify(login("coord"), "prices:0").status_code == 403
    assert identify(reviewer, "prices:9").status_code == identify(reviewer, None).status_code == 422
    assert rows() == {}
    done = identify(reviewer, "prices:0").json()["feedback"]
    assert (done["status"], done["outcome"], done["row"], done["choices"]) == ("resolved", "excluded", 1, [])
    assert done["events"][-1]["action"] == "identify"
    assert list(rows()) == list(rows("ask", asker)) == ["prices:1"]
    assert identify(reviewer, "prices:1").status_code == 409


def test_an_old_exclusion_with_one_match_needs_nobody(login, store):
    _, item, _ = verified(login, answers={**prices({}), "drying": "In shade"})
    old_report(store, item)
    assert rows() == {} and expert_sources(store, 25, ["drying"], exclusions=store.list_exclusions(25))
    assert login("reviewer").get(FEEDBACK).json()["feedback"][0]["choices"] == []


def test_an_old_open_report_must_be_made_exact_before_excluding(login, world, store):
    _, item, _, _ = world
    old_report(store, item, "in_review", None)
    reviewer = login("reviewer")
    refused = act(reviewer, {"feedback_id": "old"}, "resolve", "excluded")
    assert refused.status_code == 422 and "which statement" in refused.json()["detail"] and len(rows()) == 2
    identify(reviewer, "prices:1")
    assert len(rows()) == 2  # still being checked
    assert act(reviewer, {"feedback_id": "old"}, "resolve", "excluded").status_code == 200
    assert list(rows()) == ["prices:0"]


def test_an_old_exclusion_is_not_carried_to_a_correction(login, world, store):
    client, item, _, _ = world
    old_report(store, item)
    draft = client.post(f"{URL}/{item['contribution_id']}/correction", json={"reason": "New prices"}).json()["contribution"]
    approve(login("reviewer"), submit(client, prices({"amount": 81}, {"amount": 121}), draft))
    assert len(rows()) == 2


def test_choices_are_hidden_once_the_source_is_gone(login, world, store):
    client, item, url, _ = world
    old_report(store, item)
    client.post(url + "/withdraw")
    seen = login("reviewer").get(FEEDBACK).json()["feedback"][0]
    assert seen["choices"] == [] and seen["statement"] is None and seen["source_state"] == "unavailable"
    assert identify(login("reviewer"), "prices:0").status_code == 422
