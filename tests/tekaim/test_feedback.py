"""Reports lead to different, traceable outcomes and never publish anything themselves."""
import json

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim.evidence import expert_sources
from tests.tekaim.test_ask import STORAGE, WEB, Fake, service, texts, verified
from tests.tekaim.test_contributions import URL
from tests.tekaim.test_corrections import FOUR, approve, proposed
from tests.tekaim.test_reviews import REVIEWS, decide

FEEDBACK = "/api/tekaim/feedback"
QUESTION = "How are Mahua flowers dried and stored?"


def report(client, kind="interpretation", topic="drying", target=None, comment="This does not look right", **body):
    return client.post(FEEDBACK, json={"mfp_id": 25, "topic": topic, "kind": kind, "comment": comment, "target": target, **body})


def about(item, label="How do you dry it?"):
    return {"kind": "expert", "contribution_id": item["contribution_id"], "label": label}


PAGE = {"kind": "published", "link": WEB[0]["link"], "title": "Paper"}


def act(client, feedback, action, outcome=None, note="Checked and explained"):
    return client.post(f"{FEEDBACK}/{feedback['feedback_id']}/decision", json={"action": action, "outcome": outcome, "note": note})


def resolve(reviewer, feedback, outcome):
    assert act(reviewer, feedback, "start").status_code == 200
    response = act(reviewer, feedback, "resolve", outcome)
    assert response.status_code == 200, response.text
    return response.json()["feedback"]


@pytest.fixture
def world(login, store):
    client, item, _ = verified(login, answers=FOUR)
    return client, item, login("expert"), login("reviewer"), service(store, Fake(STORAGE))


def test_a_correct_source_used_wrongly_is_left_unchanged(world, store):
    client, item, expert, reviewer, asker = world
    before = store.get_contribution(item["contribution_id"])
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))
    feedback = report(expert, target=about(item)).json()["feedback"]
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))  # a report alone changes nothing
    resolve(reviewer, feedback, "excluded")
    assert "4 days" not in json.dumps(asker.ask(25, QUESTION))
    assert store.get_contribution(item["contribution_id"]) == before
    assert expert_sources(store, 25, [])  # other passages of the account stay available
    act(reviewer, feedback, "reopen")
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))


def test_an_outdated_source_leads_to_a_reviewed_correction(world, store):
    client, item, expert, reviewer, asker = world
    feedback = report(expert, "outdated", target=about(item)).json()["feedback"]
    resolve(reviewer, feedback, "correction")
    own = client.get(f"{URL}/{item['contribution_id']}").json()["contribution"]
    assert own["change_requested"] and own["status"] == "verified"
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))
    approve(reviewer, proposed(client, item))
    assert "5 days" in json.dumps(asker.ask(25, QUESTION))
    mine = expert.get(FEEDBACK).json()["feedback"][0]
    assert (mine["status"], mine["outcome"], mine["source_state"]) == ("resolved", "correction", "updated")
    # Too late to ask for the same correction again.
    late = report(expert, "outdated", target=about(item))
    assert late.status_code == 422 and "no longer used" in late.json()["detail"]


def test_a_missing_step_needs_new_knowledge_and_publishes_nothing(world):
    _, _, expert, reviewer, asker = world
    before = asker.ask(25, QUESTION)
    feedback = report(expert, "missing", "preservation", comment="Nothing about keeping insects away").json()["feedback"]
    assert resolve(reviewer, feedback, "new_account")["outcome"] == "new_account"
    assert asker.ask(25, QUESTION) == before and "insects" not in json.dumps(before)


def test_a_privacy_report_stops_the_use_at_once(world):
    client, item, expert, reviewer, asker = world
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))
    response = report(expert, "privacy", target=about(item), comment="This tells who the person is")
    assert response.json()["feedback"]["source_state"] == "on_hold"
    assert "4 days" not in json.dumps(asker.ask(25, QUESTION))
    # The contributor learns what happened, but not who reported it or what they wrote.
    own = client.get(f"{URL}/{item['contribution_id']}")
    assert own.json()["contribution"]["events"][-1]["by"] == "MAERII team"
    assert "tells who" not in own.text and '"expert"' not in own.text
    review = reviewer.get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]
    assert review["events"][-1]["by"] == "Someone who reported it"
    assert decide(reviewer, item, "release", "Nothing private here").status_code == 200
    assert "4 days" in json.dumps(asker.ask(25, QUESTION))


def test_a_published_page_can_be_removed_for_one_topic_or_at_once_for_privacy(world):
    _, _, expert, reviewer, asker = world
    stored = lambda: texts(asker.ask(25, QUESTION), "preservation")
    assert stored() == [WEB[0]["text"]]
    wrong = report(expert, topic="preservation", target=PAGE).json()["feedback"]
    assert stored() == [WEB[0]["text"]]
    resolve(reviewer, wrong, "excluded")
    assert stored() == []
    act(reviewer, wrong, "reopen")
    act(reviewer, wrong, "dismiss")
    assert stored() == [WEB[0]["text"]]
    private = report(expert, "privacy", "drying", PAGE).json()["feedback"]
    assert stored() == []
    act(reviewer, private, "start")
    act(reviewer, private, "dismiss")
    assert stored() == [WEB[0]["text"]]


def test_reporter_follows_the_outcome_and_others_do_not_see_it(world, login):
    _, item, expert, reviewer, _ = world
    feedback = report(expert, target=about(item)).json()["feedback"]
    act(reviewer, feedback, "start")
    act(reviewer, feedback, "dismiss", note="It answers the question")
    mine = expert.get(FEEDBACK)
    assert mine.json()["feedback"][0]["events"][-1]["note"] == "It answers the question"
    assert mine.json()["feedback"][0]["events"][-1]["by"] == "Reviewer" and "contribution_id" not in mine.json()["feedback"][0]
    assert "4 days" not in mine.text  # reports keep a reference, not the contributor's words
    assert login("expert2").get(FEEDBACK).json()["feedback"] == []
    seen = reviewer.get(FEEDBACK)
    assert seen.json()["feedback"][0]["reported_by"] == "expert" and seen.json()["feedback"][0]["contribution_id"]


def test_after_withdrawal_a_report_shows_only_that_the_source_is_gone(world):
    client, item, expert, reviewer, _ = world
    report(expert, target=about(item))
    client.post(f"/api/tekaim/profiles/{item['profile_id']}/withdraw")
    seen = reviewer.get(FEEDBACK).json()["feedback"][0]
    assert seen["source_state"] == "unavailable" and seen["contribution_id"] is None


def test_only_logged_in_people_report_and_only_reviewers_decide(world, login):
    client, item, expert, reviewer, _ = world
    assert report(TestClient(app), target=about(item)).status_code == 401
    assert report(login("admin"), target=about(item)).status_code == 403
    feedback = report(client, target=about(item)).json()["feedback"]
    for other in (client, expert, login("admin")):
        assert act(other, feedback, "start").status_code == 403
    assert act(reviewer, {"feedback_id": "none"}, "start").status_code == 404


@pytest.mark.parametrize("body", [
    {"target": None}, {"kind": "missing", "target": PAGE}, {"comment": "bad"}, {"comment": "Call 98765 43210 please"},
    {"topic": "gossip"}, {"target": {**PAGE, "link": "javascript:alert(1)"}},
    {"target": {"kind": "expert", "contribution_id": "unknown", "label": "x"}},
])
def test_invalid_reports_are_refused(world, body):
    expert = world[2]
    assert report(expert, **{"target": PAGE, **body}).status_code == 422
    assert expert.get(FEEDBACK).json()["feedback"] == []


def test_private_answers_cannot_be_probed_through_reports(world):
    _, item, expert, *_ = world
    response = report(expert, topic="other", target=about(item, "What did you learn from your elders about this?"))
    assert response.status_code == 422 and "no longer used" in response.json()["detail"]


def test_decisions_follow_an_order_and_need_an_explanation(world):
    _, item, expert, reviewer, _ = world
    feedback = report(expert, target=about(item)).json()["feedback"]
    assert act(reviewer, feedback, "resolve", "excluded").status_code == 409
    act(reviewer, feedback, "start")
    assert act(reviewer, feedback, "resolve", "excluded", " ").status_code == 422
    for outcome in (None, "new_account"):
        assert act(reviewer, feedback, "resolve", outcome).status_code == 422
