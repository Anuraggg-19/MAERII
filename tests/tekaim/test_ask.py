"""Answers use only permitted knowledge, keep sources apart and never trust the AI blindly."""
import json

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim import evidence, outside
from app.tekaim.ask import AskService, LimitReached, _accept
from app.tekaim.router import get_ask
from tests.tekaim.test_contributions import save, start
from tests.tekaim.test_profiles import CONSENT
from tests.tekaim.test_reviews import decide, submit

QUESTION = "What are the traditional methods used by tribal communities for collecting, drying and preserving Mahua flowers?"
ANSWERS = {
    "plant_part": "Flowers", "drying": "Sample Person spreads them in shade for 3 days in Sample Village",
    "storage": "In a sample jar", "inherited": "Hidden family method",
    "techniques": [{"method": "Sample picking at dawn"}],
}
WEB = [{"title": "Paper", "link": "https://example.org/a", "site": "example.org", "text": "Dried flowers keep for 6 months in bags."}]


class Fake:
    """Stands in for Serper and Gemini and remembers what they were sent."""
    def __init__(self, statements=(), web=WEB):
        self.statements, self.web, self.queries, self.prompts = statements, web, [], []

    def search(self, query):
        self.queries.append(query)
        return self.web

    def write(self, prompt):
        self.prompts.append(prompt)
        return None if self.statements is None else {"statements": list(self.statements)}


def service(store, fake, limit=50):
    return AskService(store, limit, fake.search, fake.write)


def verified(login, username="coord", answers=ANSWERS, **consent):
    client = login(username)
    draft = start(client)
    url = f"/api/tekaim/profiles/{draft['profile_id']}"
    consent = {**CONSENT, "attribution": "role_place", **consent}
    assert client.post(url + "/consent", json=consent).status_code == 200
    item = submit(client, answers, draft, restricted_sections=["traditional"])
    reviewer = login("reviewer")
    decide(reviewer, item, "start")
    assert decide(reviewer, item, "verify").status_code == 200
    return client, item, url


def drying(text="The contributor dries them in shade for 3 days", quote="in shade for 3 days", key=None, **extra):
    return {"topic": "drying", "text": text, "evidence": [{"id": key or "E1", "quote": quote}], **extra}


def ids(store):
    return {s["topic"]: s["id"] for s in evidence.expert_sources(store, 25, ["collection", "drying", "preservation"], None)}


# ── What may be used ────────────────────────────────────────────────────────

def test_mentor_question_end_to_end(login, store):
    verified(login)
    key = ids(store)
    fake = Fake([
        drying(key=key["drying"]),
        {"topic": "collection", "text": "The contributor picks at dawn", "evidence": [{"id": key["collection"], "quote": "Sample picking at dawn"}]},
        {"topic": "preservation", "text": "Dried flowers may keep for 6 months", "evidence": [{"id": "W1", "quote": "keep for 6 months"}]},
    ])
    answer = service(store, fake).ask(25, QUESTION)
    assert [(s["topic"], [x["kind"] for x in s["statements"]]) for s in answer["sections"]] == \
        [("collection", ["expert"]), ("drying", ["expert"]), ("preservation", ["published"])]
    assert answer["written_by_ai"] and answer["expert_accounts"] == 1
    assert {s.get("credit") for s in answer["sources"] if s["kind"] == "expert"} == {"A collector or gatherer from Odisha"}


def test_outside_services_receive_only_what_was_agreed(login, store):
    verified(login)
    fake = Fake([drying()])
    service(store, fake).ask(25, QUESTION + " My name is Asker.")
    prompt = fake.prompts[0]
    assert "spreads them in shade" in prompt
    for private in ("Sample Person", "Sample Village", "sample-contact", "Sample District", "Hidden family method"):
        assert private not in prompt
    # Search gets the material and topic, not the question or any contributor's words.
    assert len(fake.queries) == 3 and all("Mahua" in q and "Asker" not in q and "shade" not in q for q in fake.queries)


@pytest.mark.parametrize("consent", [{"audience": "internal"}, {"audience": "authorised"}, {"use_in_answers": False}])
def test_restricted_knowledge_is_never_used_even_if_verified(login, store, consent):
    verified(login, **consent)
    assert evidence.expert_sources(store, 25, [], None) == []


def test_consent_given_before_the_ai_service_was_explained_is_not_enough(login, store, monkeypatch):
    verified(login)
    monkeypatch.setattr(evidence.options, "AI_CONSENT_VERSIONS", {"later"})
    assert evidence.expert_sources(store, 25, [], None) == []


def test_unverified_knowledge_is_never_used(login, store):
    client = login("coord")
    save(client, start(client), answers=ANSWERS)
    submit(login("coord2"), ANSWERS)
    assert evidence.expert_sources(store, 25, [], None) == []


def test_withdrawal_reaches_answers_immediately(login, store):
    client, _, url = verified(login)
    fake = Fake([drying(key=ids(store)["drying"])])
    asker = service(store, fake)
    assert asker.ask(25, QUESTION)["expert_accounts"] == 1
    client.post(url + "/withdraw")
    answer = asker.ask(25, QUESTION)
    assert answer["expert_accounts"] == 0 and "shade" not in json.dumps(answer)


def test_withdrawal_while_the_answer_is_written(login, store):
    client, _, url = verified(login)
    fake = Fake([drying(key=ids(store)["drying"])])
    write = fake.write
    def slow(prompt):
        if not fake.prompts:
            client.post(url + "/withdraw")
        return write(prompt)
    fake.write = slow
    assert "shade" not in json.dumps(service(store, fake).ask(25, QUESTION))


def test_other_materials_and_places_are_not_mixed_in(login, store):
    verified(login)
    assert evidence.expert_sources(store, 6, [], None) == []
    assert evidence.expert_sources(store, 25, [], "Jharkhand") == []
    assert evidence.expert_sources(store, 25, [], "Odisha")
    assert evidence.asked_state("How is it dried in jharkhand?") == "Jharkhand"


@pytest.mark.parametrize("attribution,expected", [
    ("named", "Sample Person"), ("role_place", "A collector or gatherer from Odisha"),
    ("anonymous", "A contributor who chose to stay anonymous"),
])
def test_credit_follows_the_contributor(login, store, attribution, expected):
    verified(login, attribution=attribution)
    source = evidence.expert_sources(store, 25, [], None)[0]
    assert source["credit"] == expected and (source["state"] is None) == (attribution == "anonymous")


@pytest.mark.parametrize("question,topics", [
    (QUESTION, ["collection", "drying", "preservation"]), ("What price do buyers pay?", ["market"]),
    ("महुआ के फूल कैसे सुखाते हैं?", ["drying"]), ("Tell me about it", []),
    ("Where are dried flowers sold and stored?", ["preservation"]),
])
def test_topics(question, topics):
    assert evidence.asked_topics(question) == topics


# ── What the AI writes is checked ───────────────────────────────────────────

SOURCES = {
    "E1": {"kind": "expert", "text": "How do you dry it? In shade for 3 days"},
    "W1": {"kind": "published", "text": "Tribal communities sun dry flowers."},
}


def test_supported_statements_are_kept():
    assert _accept(drying(), SOURCES)["kind"] == "expert"
    assert _accept(drying("Tribal communities dry them in the sun", "sun dry  FLOWERS", "W1"), SOURCES)["kind"] == "published"


@pytest.mark.parametrize("statement", [
    drying(quote="in the sun"),  # quote not in the source
    drying(key="E9"),  # no such source
    drying(text="The contributor dries for 5 days"),  # number not in the source
    drying(text="Tribal communities dry them in shade"),  # one person made into everyone
    drying(text="All tribes use shade"),
    drying(evidence=[{"id": "E1", "quote": "In shade"}, {"id": "W1", "quote": "sun dry"}]),  # mixed kinds
    drying(evidence=[]), drying(topic="gossip"), drying(text=" "), drying(quote=""), {}, "text", None,
    drying(evidence=[{"id": ["E1"], "quote": "In shade"}]), drying() | {"topic": ["drying"]},
])
def test_unsupported_statements_are_dropped(statement):
    assert _accept(statement, SOURCES) is None


@pytest.mark.parametrize("statements", [None, [], [drying(quote="invented words")]])
def test_without_a_usable_ai_answer_the_sources_are_shown(login, store, statements):
    verified(login)
    answer = service(store, Fake(statements)).ask(25, QUESTION)
    assert answer["written_by_ai"] is False
    shown = json.dumps(answer)
    assert "in shade for 3 days" in shown and "keep for 6 months" in shown and "Hidden family" not in shown


def test_no_evidence_is_said_plainly_without_calling_the_ai(store):
    fake = Fake(web=[])
    answer = service(store, fake).ask(25, QUESTION)
    assert fake.prompts == [] and answer["sources"] == []
    assert [(s["topic"], s["statements"]) for s in answer["sections"]] == [("collection", []), ("drying", []), ("preservation", [])]


# ── Cost, errors and access ─────────────────────────────────────────────────

def test_repeat_questions_are_free_and_the_daily_limit_holds(login, store):
    verified(login)
    fake = Fake([drying(key=ids(store)["drying"])])
    asker = service(store, fake, limit=2)
    assert asker.ask(25, QUESTION) == asker.ask(25, QUESTION.upper()) | {"question": QUESTION}
    assert len(fake.prompts) == 1 and len(fake.queries) == 3
    asker.ask(25, "How is it dried?")
    with pytest.raises(LimitReached):
        asker.ask(25, "Another question here")
    asker.clock = lambda now=asker.clock(): now + 86400
    assert asker.ask(25, "Another question here")


def test_public_endpoint(login, store):
    verified(login)
    fake = Fake([drying(key=ids(store)["drying"])])
    asker = service(store, fake, limit=1)
    app.dependency_overrides[get_ask] = lambda: asker
    try:
        visitor = TestClient(app)
        post = lambda **body: visitor.post("/api/tekaim/ask", json={"mfp_id": 25, "question": QUESTION, **body})
        response = post()
        assert response.status_code == 200 and "Sample Person" not in response.text
        assert post(question="hi").status_code == 422
        assert post(mfp_id=999).status_code == 404
        assert post(question="Something else entirely").status_code == 429
    finally:
        app.dependency_overrides.pop(get_ask)


def test_search_skips_shops_and_social_sites(monkeypatch):
    from mfp_scraper import search_client
    link = lambda url, snippet="Text": {"title": "T", "link": url, "snippet": snippet}
    monkeypatch.setattr(outside.config, "SERPER_API_KEY", "key")
    monkeypatch.setattr(search_client.SerperClient, "search", lambda self, q, num_results: [
        link("https://www.amazon.in/x"), link("https://m.facebook.com/x"), link("javascript:alert(1)"), link(""),
        link("https://journal.example.org/x"), link("https://example.org/empty", ""),
    ])
    assert [r["site"] for r in outside.search("q")] == ["journal.example.org"]
    monkeypatch.setattr(outside.config, "SERPER_API_KEY", "")
    assert outside.search("q") == []


def test_gemini_request_and_failures(monkeypatch):
    from google import genai
    calls = []
    class Client:
        def __init__(self, **_):
            self.models = self
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "broken":
                raise RuntimeError("secret prompt")
            return type("Response", (), {"text": '{"statements": []}'})()
    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(outside.config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(outside.config, "GEMINI_MODELS", ["broken", "working"])
    assert outside.write("p") == {"statements": []} and calls == ["broken", "working"]
    monkeypatch.setattr(outside.config, "GEMINI_MODELS", ["broken"])
    assert outside.write("p") is None
    monkeypatch.setattr(outside.config, "GEMINI_API_KEY", "")
    assert outside.write("p") is None and len(calls) == 3
