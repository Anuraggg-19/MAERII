"""The mentors' demonstration from start to finish, on clearly marked samples."""
import json
import sys

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim import demo, outside
from app.tekaim.accounts import AccountError
from app.tekaim.ask import AskService
from app.tekaim.evidence import expert_sources
from app.tekaim.media import LocalFiles
from app.tekaim.router import get_ask
from scripts import tekaim_demo
from tests.tekaim.memory_store import MemoryStore
from tests.tekaim.test_ask import WEB, verified
from tests.tekaim.test_media import photo, upload
from tests.tekaim.test_reviews import REVIEWS, decide

PROFILES = "/api/tekaim/profiles"


def echo(prompt):
    """An AI stand-in that finds every source relevant."""
    return {"choices": [
        {"id": s["id"], "topic": topic} for s in json.loads(prompt.rsplit("Sources:\n", 1)[1]) for topic in s.get("topics", ["other"])
    ]}


@pytest.fixture
def files(media_dir):
    return LocalFiles(media_dir)


@pytest.fixture
def ask(store):
    """Ask through the public endpoint, as a visitor without a login."""
    service = AskService(store, 50, lambda query: WEB, echo)
    app.dependency_overrides[get_ask] = lambda: service
    yield lambda: TestClient(app).post("/api/tekaim/ask", json={"mfp_id": 25, "question": demo.QUESTION}).json()
    app.dependency_overrides.pop(get_ask)


def said(answer, topic, kind="expert"):
    section = next(s for s in answer["sections"] if s["topic"] == topic)
    return [s["text"] for s in section["statements"] if s["kind"] == kind]


def test_demonstration_from_start_to_finish(login, store, files, ask):
    coord, reviewer = login("coord"), login("reviewer")
    demo.add_samples(store, files, "coord")

    # The three asked topics come first; two differing drying methods stay separate.
    answer = ask()
    assert [s["title"] for s in answer["sections"]][:3] == ["Collecting", "Drying", "Storing and preserving"]
    assert len([t for t in said(answer, "drying") if "4 days" in t or "6 days" in t]) == 2
    assert said(answer, "preservation") == [] and said(answer, "preservation", "published")
    # Samples are never counted or credited as real people, and private ones never appear.
    assert (answer["expert_accounts"], answer["sample_accounts"]) == (0, 2)
    assert {s["credit"] for s in answer["sources"] if s["kind"] == "expert"} == {"Made-up sample entry, not a real person"}
    assert demo.PRIVATE_MARK not in json.dumps(answer)

    # A reviewer verifies the waiting entry, and the storage gap is filled.
    waiting = [r for r in reviewer.get(REVIEWS).json()["reviews"] if r["status"] == "submitted"]
    assert len(waiting) == 1 and waiting[0]["sample"] is True and waiting[0]["can_decide"] is True
    assert decide(reviewer, waiting[0], "start").status_code == 200
    assert said(ask(), "preservation") == []
    assert decide(reviewer, waiting[0], "verify").status_code == 200
    answer = ask()
    assert "8 months" in said(answer, "preservation")[0] and answer["sample_accounts"] == 3

    # The contributor withdraws, and the next answer no longer uses the account.
    person = next(p for p in coord.get(PROFILES).json()["profiles"] if p["name"].startswith("Sample person 1"))
    assert coord.post(f"{PROFILES}/{person['profile_id']}/withdraw").status_code == 200
    answer = ask()
    assert "4 days" not in json.dumps(answer) and answer["sample_accounts"] == 2


def test_samples_pass_their_own_automatic_checks(login, store, files):
    reviewer = login("reviewer")
    assert demo.add_samples(store, files, "coord") == 4
    reviews = reviewer.get(REVIEWS).json()["reviews"]
    assert sorted(r["status"] for r in reviews) == ["submitted", "verified", "verified", "verified"]
    for item in reviews:
        events = reviewer.get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]["events"]
        assert events[0]["action"] == "submit" and (item["status"] == "submitted" or events[-1]["by"] == "sample-setup")


def test_samples_and_real_knowledge_are_labelled_apart(login, store, files, ask):
    verified(login)
    demo.add_samples(store, files, "coord")
    answer = ask()
    assert (answer["expert_accounts"], answer["sample_accounts"]) == (1, 2)
    marks = {s["credit"]: s["sample"] for s in answer["sources"] if s["kind"] == "expert"}
    assert marks == {"Made-up sample entry, not a real person": True, "A collector or gatherer from Odisha": False}


def test_removal_deletes_samples_and_nothing_else(login, store, files, media_dir):
    coord, real, _ = verified(login)
    demo.add_samples(store, files, "coord")
    sample = next(p for p in coord.get(PROFILES).json()["profiles"] if p["sample"])
    draft = coord.post("/api/tekaim/contributions", json={
        "profile_id": sample["profile_id"], "mfp_id": 25, "roles": sample["contributor_types"]})
    assert upload(coord, draft.json()["contribution"], photo()).status_code == 201
    assert len(list(media_dir.iterdir())) == 1

    assert demo.remove_samples(store, files) == 4
    assert [p["sample"] for p in coord.get(PROFILES).json()["profiles"]] == [False]
    assert list(media_dir.iterdir()) == []
    assert {s["contribution_id"] for s in expert_sources(store, 25, [], None)} == {real["contribution_id"]}
    assert len(store.list_events(real["contribution_id"])) == 3
    assert store.material_names([6, 25]) and store.get_user("coord")
    assert demo.remove_samples(store, files) == 0


def test_no_leftovers_in_the_real_database(login, store, files, test_driver_if_real):
    labels = lambda: dict(test_driver_if_real.execute_query(
        "MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n").records)
    login("coord")
    before = labels()
    demo.add_samples(store, files, "coord")
    assert labels() != before
    demo.remove_samples(store, files)
    assert labels() == before


def test_adding_is_refused_when_unsafe(login, store, files, monkeypatch):
    for username in ("nobody", "reviewer", "expert"):
        with pytest.raises(AccountError, match="coordinator"):
            demo.add_samples(store, files, username)
    with monkeypatch.context() as patch:
        patch.setattr(store, "material_names", lambda ids: {25: "Tamarind"})
        with pytest.raises(AccountError, match="not Mahua flowers"):
            demo.add_samples(store, files, "coord")
    demo.add_samples(store, files, "coord")
    with pytest.raises(AccountError, match="already there"):
        demo.add_samples(store, files, "coord")


def test_a_failure_halfway_leaves_nothing_behind(login, store, files, monkeypatch):
    broken = [*demo.SAMPLES[:2], {**demo.SAMPLES[2], "answers": {"storage": 5}}]
    monkeypatch.setattr(demo, "SAMPLES", broken)
    with pytest.raises(AccountError):
        demo.add_samples(store, files, "coord")
    assert store.list_profiles() == []


def test_the_website_cannot_set_or_clear_the_sample_mark(login, store, files):
    coord, _, url = verified(login)
    profile = coord.get(url).json()["profile"]
    body = {k: profile[k] for k in ("name", "state", "district", "language", "contributor_types", "mfp_ids")}
    coord.put(url, json={**body, "sample": True})
    assert coord.get(url).json()["profile"]["sample"] is False
    demo.add_samples(store, files, "coord")
    sample = next(p for p in coord.get(PROFILES).json()["profiles"] if p["sample"])
    changed = coord.put(f"{PROFILES}/{sample['profile_id']}", json={**body, "sample": False})
    assert changed.status_code == 200 and changed.json()["profile"]["sample"] is True


# ── The rehearsal command ───────────────────────────────────────────────────

def test_rehearsal_passes_and_reports_problems(login, store, files):
    login("coord")
    demo.add_samples(store, files, "coord")
    text, results = tekaim_demo.rehearse(store, lambda query: WEB, echo)
    assert all(good for good, _ in results), results
    assert demo.QUESTION in text and "https://example.org/a" in text and demo.PRIVATE_MARK not in text
    failed = lambda results: [message for good, message in results if not good]

    def broken(query):
        raise outside.Unavailable()
    assert [m.split()[0] for m in failed(tekaim_demo.rehearse(store, broken, lambda prompt: None)[1])] == ["Serper", "Gemini"]
    demo.remove_samples(store, files)
    assert any("both drying methods" in m for m in failed(tekaim_demo.rehearse(store, lambda query: WEB, echo)[1]))


def test_command_line(monkeypatch, capsys, media_dir):
    store = MemoryStore()
    monkeypatch.setattr(tekaim_demo, "Neo4jStore", lambda: store)
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["tekaim_demo.py", *args])
        return tekaim_demo.main(), capsys.readouterr().out
    code, out = run("add", "--coordinator", "coord")
    assert code == 1 and "active coordinator" in out
    store.create_user({"username": "coord", "user_id": "1", "role": "coordinator", "active": True})
    assert run("add", "--coordinator", "coord")[0] == 0
    assert "4 sample accounts removed" in run("remove")[1]
    monkeypatch.setattr(store, "list_profiles", lambda: 1 / 0)
    code, out = run("add", "--coordinator", "coord")
    assert code == 1 and "ZeroDivisionError" in out
