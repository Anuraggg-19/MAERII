"""Answers use only permitted knowledge, in the sources' own words, and never trust the AI blindly."""
import json

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim import evidence, outside
from app.tekaim.accounts import AccountError
from app.tekaim.ask import AskService, LimitReached
from app.tekaim.router import get_ask
from tests.tekaim.test_contributions import save, start
from tests.tekaim.test_profiles import CONSENT
from tests.tekaim.test_reviews import REVIEWS, decide, submit
from tests.tekaim.test_scope import MENTORS as QUESTION

ANSWERS = {
    "plant_part": "Flowers", "drying": "Spread them in shade for 3 days. Do not use a metal pan",
    "cleaning": "Sample Person of Sample Village washes them", "inherited": "Hidden family method",
    "techniques": [{"method": "Pick at dawn", "tools": "Basket"}],
}
WEB = [{"title": "Paper", "link": "https://example.org/a", "site": "example.org", "date": "2020",
        "text": "Dried mahua flowers are stored for 6 months in bags."}]


STORAGE = [{"id": "W1", "topic": "preservation"}]


class Fake:
    """Stands in for Serper and Gemini and remembers what they were sent."""
    def __init__(self, choices=(), web=WEB):  # () is a valid reply that chooses nothing
        self.choices, self.web, self.queries, self.prompts = choices, web, [], []

    def search(self, query):
        self.queries.append(query)
        if self.web is None:
            raise outside.Unavailable()
        return self.web

    def choose(self, prompt):
        self.prompts.append(prompt)
        return None if self.choices is None else {"choices": list(self.choices)}


def service(store, fake, limit=50, **options):
    return AskService(store, limit, fake.search, fake.choose, **options)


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


def texts(answer, topic=None):
    return [x["text"] for s in answer["sections"] if topic in (None, s["topic"]) for x in s["statements"]]


def sources(store, mfp_id=25, topics=(), state=None, **options):
    return evidence.expert_sources(store, mfp_id, list(topics), state, **options)


# ── What may be used ────────────────────────────────────────────────────────

def test_mentor_question_end_to_end(login, store):
    verified(login)
    answer = service(store, Fake(STORAGE)).ask(25, QUESTION)
    assert [(s["topic"], [x["kind"] for x in s["statements"]]) for s in answer["sections"]] == \
        [("collection", ["expert"]), ("drying", ["expert"]), ("preservation", ["published"])]
    assert answer["status"] == "answered" and answer["chosen_by_ai"] and answer["expert_accounts"] == 1
    assert {s["credit"] for s in answer["sources"] if s["kind"] == "expert"} == {"A collector or gatherer from Odisha"}
    published = next(s for s in answer["sources"] if s["kind"] == "published")
    assert published["date"] == "2020" and published["retrieved_at"] and published["link"] == WEB[0]["link"]


def test_outside_services_receive_only_what_was_agreed(login, store):
    verified(login)
    fake = Fake()
    service(store, fake).ask(25, QUESTION + " I am Asker.")
    prompt = fake.prompts[0]
    assert "Spread them in shade" in prompt
    for private in ("Sample Person", "Sample Village", "sample-contact", "Sample District", "Hidden family method"):
        assert private not in prompt
    # Search gets the material and topic, not the question or any contributor's words.
    assert len(fake.queries) == 3 and all("Mahua" in q and "Asker" not in q and "shade" not in q for q in fake.queries)


@pytest.mark.parametrize("typed", ["Call 98765 43210", "Call 98765-43210", "Call ९८७६५ ४३२१०", "Sample-Person knows", "in SampleVillage"])
def test_personal_details_in_answers_are_withheld_whole_and_shown_to_the_reviewer(login, store, typed):
    _, item, _ = verified(login, answers={**ANSWERS, "drying": f"Dry in shade. {typed}"})
    fake = Fake()
    answer = service(store, fake).ask(25, QUESTION)
    assert typed not in fake.prompts[0] and "Dry in shade" not in json.dumps(answer)
    checks = login("reviewer").get(f"{REVIEWS}/{item['contribution_id']}").json()["review"]["checks"]
    assert any("How do you dry it?" in c["text"] and "will not use it" in c["text"] for c in checks)


@pytest.mark.parametrize("consent", [{"audience": "internal"}, {"audience": "authorised"}, {"use_in_answers": False}])
def test_restricted_knowledge_is_never_used_even_if_verified(login, store, consent):
    verified(login, **consent)
    assert sources(store) == []


def test_consent_given_before_the_ai_service_was_explained_is_not_enough(login, store, monkeypatch):
    verified(login)
    monkeypatch.setattr(evidence.options, "AI_CONSENT_VERSIONS", {"later"})
    assert sources(store) == []


def test_unverified_knowledge_is_never_used(login, store):
    client = login("coord")
    save(client, start(client), answers=ANSWERS)
    submit(login("coord2"), ANSWERS)
    assert sources(store) == []


def test_withdrawal_reaches_answers_immediately(login, store):
    client, _, url = verified(login)
    asker = service(store, Fake())
    assert asker.ask(25, QUESTION)["expert_accounts"] == 1
    client.post(url + "/withdraw")
    answer = asker.ask(25, QUESTION)
    assert answer["expert_accounts"] == 0 and "shade" not in json.dumps(answer)


def test_withdrawal_during_the_search_stops_sending(login, store):
    client, _, url = verified(login)
    fake = Fake()
    search = fake.search
    def slow(query):
        if not fake.queries:
            client.post(url + "/withdraw")
        return search(query)
    fake.search = slow
    answer = service(store, fake).ask(25, QUESTION)
    assert "shade" not in json.dumps(answer) and not any("shade" in p for p in fake.prompts)


def test_withdrawal_while_the_ai_is_choosing(login, store):
    client, _, url = verified(login)
    fake = Fake()
    choose = fake.choose
    def slow(prompt):
        if not fake.prompts:
            client.post(url + "/withdraw")
        return choose(prompt)
    fake.choose = slow
    assert "shade" not in json.dumps(service(store, fake).ask(25, QUESTION))


def test_constant_changes_do_not_cause_endless_paid_calls(store, monkeypatch):
    changes = iter(range(1000))
    monkeypatch.setattr("app.tekaim.ask.expert_sources", lambda *a: [{"id": str(next(changes)), "kind": "expert"}])
    fake = Fake()
    with pytest.raises(AccountError, match="being changed"):
        service(store, fake).ask(25, QUESTION)
    assert len(fake.queries) == 3 and fake.prompts == []


def test_other_materials_parts_and_places_are_not_mixed_in(login, store):
    verified(login)
    assert sources(store, 6) == [] and sources(store, state="Jharkhand") == [] and sources(store, parts={"Seeds"}) == []
    assert sources(store, state="Odisha") and sources(store, parts={"Flowers", "Leaves"})


@pytest.mark.parametrize("attribution,expected", [
    ("named", "Sample Person"), ("role_place", "A collector or gatherer from Odisha"),
    ("anonymous", "A contributor who chose to stay anonymous"),
])
def test_credit_follows_the_contributor(login, store, attribution, expected):
    verified(login, attribution=attribution)
    source = sources(store)[0]
    assert source["credit"] == expected and (source["state"] is None) == (attribution == "anonymous")


# ── Questions that cannot be answered as asked ──────────────────────────────

@pytest.mark.parametrize("mfp_id,question,reason,suggested", [
    (25, "How do I dry Mahua seeds?", "switch", 6), (6, "How do I dry Mahua flowers?", "switch", 25),
    (25, "What is the railway timetable to Delhi?", "outside", None),
    (25, "What is the price of a train ticket to Mahua?", "outside", None), (25, "Sing something nice for Mahua", "unclear", None),
])
def test_unsuitable_questions_cost_nothing_and_show_nothing(login, store, mfp_id, question, reason, suggested):
    verified(login)
    fake = Fake(None)
    asker = service(store, fake, limit=0)
    answer = asker.ask(mfp_id, question)
    assert (answer["status"], answer["reason"]) == ("clarify", reason)
    assert (answer["suggestion"] or {}).get("mfp_id") == suggested
    assert fake.queries == fake.prompts == [] and "sections" not in answer and "shade" not in json.dumps(answer)


def test_contact_details_in_a_question_are_refused(store):
    fake = Fake()
    with pytest.raises(AccountError, match="remove phone numbers"):
        service(store, fake).ask(25, "How is mahua dried? Call me on 98765 43210")
    assert fake.queries == fake.prompts == []


# ── The AI chooses; the words are always the source's ───────────────────────

@pytest.mark.parametrize("choices,published", [
    ([], False), (None, True), ([{"id": "W1", "topic": "preservation", "text": "Stored for 9 years"}], True),
    ([{"id": "E1", "topic": "drying", "text": "The contributor uses a metal pan for 5 days"}], False),
    ([{"id": "E99", "topic": "drying"}, {"id": ["E1"], "topic": "drying"}, {"id": "E1"}, "E1", None, {}], False),
])
def test_whatever_the_ai_replies_the_original_words_are_shown_complete(login, store, choices, published):
    verified(login)
    answer = service(store, Fake(choices)).ask(25, QUESTION)
    # The negation, the quantity and its unit cannot be cut off or changed.
    assert texts(answer, "drying") == ["Spread them in shade for 3 days. Do not use a metal pan"]
    assert texts(answer, "collection") == ["Pick at dawn; Tools used: Basket"]
    assert texts(answer, "preservation") == ([WEB[0]["text"]] if published else [])
    assert answer["chosen_by_ai"] == (choices is not None) and "9 years" not in json.dumps(answer)
    assert "Hidden family" not in json.dumps(answer) and "uses a metal pan" not in json.dumps(answer)


def test_the_ai_cannot_file_evidence_under_a_wrong_topic(login, store):
    verified(login)
    key = next(s["id"] for s in sources(store, topics=["preservation"]) if s["topic"] == "drying")
    answer = service(store, Fake([{"id": key, "topic": "preservation"}, {"id": "W1", "topic": "market"}])).ask(25, "How is it stored?")
    # A published excerpt under a wrong topic is left out, not moved to another one.
    assert texts(answer, "preservation") == [] and "metal pan" in texts(answer, "drying")[0]


FLOWERS = "Can Mahua flowers be stored?"
SEED_OIL = {**WEB[0], "link": "https://example.org/oil", "title": "Mahua flowers: storage and drying",
            "text": "Mahua seed oil is stored in bottles."}


@pytest.mark.parametrize("web", [[SEED_OIL], [SEED_OIL, *WEB], [*WEB, SEED_OIL]])
@pytest.mark.parametrize("choices", [None, [], [{"id": "W1", "topic": "preservation"}, {"id": "W2", "topic": "preservation"}]])
def test_an_excerpt_about_another_part_never_appears(store, web, choices):
    fake = Fake(choices, web)
    asker = service(store, fake)
    for question in (FLOWERS, "How are Mahua flowers stored?"):  # the second time from the saved search
        answer = asker.ask(25, question)
        assert "bottles" not in json.dumps(answer) + "".join(fake.prompts) and SEED_OIL["link"] not in json.dumps(answer)
        assert texts(answer) == ([WEB[0]["text"]] if len(web) > 1 and choices != [] else [])
    assert len(fake.queries) == 1
    if len(web) == 1:  # nothing suitable: no AI call, and an honest gap
        assert fake.prompts == [] and answer["published_search"] == "none" and not answer["chosen_by_ai"]


def test_what_the_ai_leaves_out_stays_out(store):
    good = {**WEB[0], "text": "Mahua flowers are sun dried, then stored in bags"}
    ask = lambda choices: service(store, Fake(choices, [good])).ask(25, "How are Mahua flowers dried and stored?")
    shown = lambda answer: [(s["topic"], len(s["statements"])) for s in answer["sections"]]
    assert shown(ask([])) == [("drying", 0), ("preservation", 0)] and ask([])["sources"] == []
    assert shown(ask([{"id": "W1", "topic": "drying"}])) == [("drying", 1), ("preservation", 0)]
    assert shown(ask([{"id": "W1", "topic": "drying"}, {"id": "W1", "topic": "preservation"}])) == [("drying", 1), ("preservation", 1)]
    for wrong in ([{"id": "W1", "topic": "market"}], [{"id": "W7", "topic": "drying"}], [{"id": "W1"}]):
        assert ask(wrong)["sources"] == [] and ask(wrong)["chosen_by_ai"]
    assert shown(ask(None)) == [("drying", 1), ("preservation", 1)]


def test_two_local_accounts_stay_when_the_ai_chooses_nothing(login, store):
    verified(login)
    verified(login, "coord2", {**ANSWERS, "drying": "Dry in full sun for 6 days"})
    answer = service(store, Fake([])).ask(25, "How is it dried?")
    assert len(texts(answer, "drying")) == answer["expert_accounts"] == 2


def test_differing_accounts_are_both_shown_even_if_the_ai_drops_one(login, store):
    verified(login)
    verified(login, "coord2", {**ANSWERS, "drying": "Dry in full sun for 6 days"})
    found = [s for s in sources(store, topics=["drying"]) if s["topic"] == "drying"]
    answer = service(store, Fake([{"id": found[0]["id"], "topic": "drying"}])).ask(25, "How is it dried?")
    assert sorted(t[:6] for t in texts(answer, "drying") if "mahua" not in t) == ["Dry in", "Spread"]
    assert answer["expert_accounts"] == 2


def test_published_excerpts_about_something_else_are_dropped(store):
    page = lambda text, n: {**WEB[0], "link": f"https://example.org/{n}", "text": text}
    fake = Fake(None, [page("Mahua seeds are stored for oil", 1), page("Rose flowers are stored cold", 2),
                       page("Mahua railway station", 3), page("Mahua flowers are stored dry", 4)])
    assert texts(service(store, fake).ask(25, "How are Mahua flowers stored?")) == ["Mahua flowers are stored dry"]


def test_an_excerpt_covering_two_topics_leaves_no_false_gap(store):
    fake = Fake(None, [{**WEB[0], "text": "Mahua flowers are sun dried, then stored in bags"}])
    answer = service(store, fake).ask(25, "How are Mahua flowers dried and stored?")
    assert len(texts(answer, "drying")) == len(texts(answer, "preservation")) == 1 == len(answer["sources"])


@pytest.mark.parametrize("web,status", [([], "none"), (None, "unavailable")])
def test_gaps_say_whether_nothing_was_found_or_search_failed(store, web, status):
    fake = Fake(web=web)
    answer = service(store, fake).ask(25, QUESTION)
    assert fake.prompts == [] and answer["sources"] == [] and answer["published_search"] == status
    assert [(s["topic"], s["statements"]) for s in answer["sections"]] == [("collection", []), ("drying", []), ("preservation", [])]


# ── Freshness, cost and access ──────────────────────────────────────────────

def test_an_answer_never_outlives_its_published_sources(login, store):
    verified(login)
    now = [1_000_000.0]
    fake = Fake(STORAGE)
    asker = service(store, fake, clock=lambda: now[0])
    asker.ask(25, "How is it stored?")
    now[0] += 23 * 3600
    asker.ask(25, "How is it stored?")
    assert (len(fake.queries), len(fake.prompts)) == (1, 1)
    # A second question reuses the older excerpts, so it must expire with them, not a day later.
    asker.ask(25, "How should it be stored?")
    now[0] += 3600 + 1
    fake.web = [{**WEB[0], "text": "Newer advice: mahua flowers are stored in tins."}]
    for question in ("How is it stored?", "How should it be stored?"):
        assert "Newer advice" in texts(asker.ask(25, question), "preservation")[0]
    assert len(fake.queries) == 2


def test_a_failed_search_is_tried_again_soon(store):
    now = [1_000_000.0]
    fake = Fake(STORAGE, None)
    asker = service(store, fake, clock=lambda: now[0])
    asker.ask(25, "How is it stored?")
    now[0] += 61
    fake.web = WEB
    assert texts(asker.ask(25, "How is it stored?")) == [WEB[0]["text"]]


def test_repeat_questions_are_free_and_the_daily_limit_holds(login, store):
    verified(login)
    fake = Fake()
    asker = service(store, fake, limit=2)
    assert asker.ask(25, QUESTION) == asker.ask(25, QUESTION.upper())
    assert len(fake.prompts) == 1 and len(fake.queries) == 3
    asker.ask(25, "How is it dried?")
    with pytest.raises(LimitReached):
        asker.ask(25, "How is it stored?")
    asker.clock = lambda now=asker.clock(): now + 86400
    assert asker.ask(25, "How is it stored?")


def test_public_endpoint(login, store):
    verified(login)
    asker = service(store, Fake(), limit=1)
    app.dependency_overrides[get_ask] = lambda: asker
    try:
        visitor = TestClient(app)
        post = lambda **body: visitor.post("/api/tekaim/ask", json={"mfp_id": 25, "question": QUESTION, **body})
        response = post()
        assert response.status_code == 200 and "Sample Person" not in response.text
        assert post(question="hi").status_code == 422
        assert post(mfp_id=999).status_code == 404
        assert post(question="What is the railway timetable?").json()["status"] == "clarify"
        assert post(question="How is it dried?").status_code == 429
    finally:
        app.dependency_overrides.pop(get_ask)


class Reply:
    def __init__(self, body):
        self.body = body
    def raise_for_status(self):
        pass
    def json(self):
        return self.body


def test_search_skips_shops_and_social_sites(monkeypatch):
    link = lambda url, snippet="Text": {"title": "T", "link": url, "snippet": snippet, "date": "2021"}
    monkeypatch.setattr(outside.config, "SERPER_API_KEY", "key")
    monkeypatch.setattr(outside.requests, "post", lambda *a, **k: Reply({"organic": [
        link("https://www.amazon.in/x"), link("https://m.facebook.com/x"), link("javascript:alert(1)"), link(""),
        link("https://journal.example.org/x"), link("https://example.org/empty", ""),
    ]}))
    assert [(r["site"], r["date"]) for r in outside.search("q")] == [("journal.example.org", "2021")]
    monkeypatch.setattr(outside.requests, "post", lambda *a, **k: Reply({}))
    assert outside.search("q") == []


def test_a_search_that_fails_is_not_reported_as_nothing_found(monkeypatch):
    def fail(*a, **k):
        raise outside.requests.ConnectionError("secret address")
    monkeypatch.setattr(outside.requests, "post", fail)
    for key in ("key", ""):
        monkeypatch.setattr(outside.config, "SERPER_API_KEY", key)
        with pytest.raises(outside.Unavailable):
            outside.search("q")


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
            return type("Response", (), {"text": '{"choices": []}'})()
    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(outside.config, "GEMINI_API_KEY", "key")
    monkeypatch.setattr(outside.config, "GEMINI_MODELS", ["broken", "working"])
    assert outside.choose("p") == {"choices": []} and calls == ["broken", "working"]
    monkeypatch.setattr(outside.config, "GEMINI_MODELS", ["broken"])
    assert outside.choose("p") is None
    monkeypatch.setattr(outside.config, "GEMINI_API_KEY", "")
    assert outside.choose("p") is None and len(calls) == 3
