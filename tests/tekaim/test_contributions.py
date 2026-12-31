"""Questionnaire adapts to work and material; drafts are private and never overwritten."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.tekaim import contributions, questions
from tests.tekaim.test_profiles import create

URL = "/api/tekaim/contributions"


def ids(roles, mfp_id=25):
    return [section["id"] for section in questions.build(roles, mfp_id)]


def ask(roles, mfp_id):
    return {q["id"]: q for q in questions.questions_in(questions.build(roles, mfp_id))}


# ── Questionnaire ───────────────────────────────────────────────────────────

def test_sections_follow_the_kind_of_work():
    assert ids(["collector"]) == ["identification", "collection", "processing", "economics", "traditional"]
    assert ids(["artisan"]) == ["identification", "processing", "products", "economics", "traditional"]
    assert ids(["collector", "artisan"]) == [section["id"] for section in questions.SECTIONS]


def test_questions_follow_the_material():
    flowers, seeds, lac = (ask(["collector"], i) for i in (25, 6, 10))
    assert flowers["plant_part"]["options"] == ["Flowers"] and seeds["plant_part"]["options"] == ["Seeds"]
    assert len(lac["plant_part"]["options"]) > 2
    assert "flower_dry_test" in flowers and "flower_dry_test" not in seeds


def test_question_ids_are_unique_and_kinds_known():
    every = questions.questions_in(questions.SECTIONS)
    assert len({q["id"] for q in every}) == len(every)
    for question in every + [f for q in every for f in q.get("fields", [])]:
        assert question["kind"] in {"short", "long", "number", "choice", "multi", "group"}


def test_blanks_are_dropped_but_zero_is_kept():
    cleaned = questions.clean_answers(questions.questions_in(questions.SECTIONS), {
        "local_names": "  ", "drying": " In shade ", "season": ["May", "April", "May"], "buyers": None,
        "costs": [{"type": "Transport", "amount": 0, "basis": ""}, {"amount": None}, {}],
        "prices": [{}],
    })
    assert cleaned == {"drying": "In shade", "season": ["April", "May"], "costs": [{"type": "Transport", "amount": 0}]}


@pytest.mark.parametrize("answers", [
    {"made_up": "x"}, {"drying": 5}, {"drying": "x" * 4001}, {"plant_part": "Moon"}, {"season": "May"},
    {"season": ["Monsoon"]}, {"season": [{}]}, {"plant_part": {}}, {"costs": [{"amount": -1}]},
    {"costs": [{"amount": "5"}]}, {"costs": [{"amount": float("nan")}]}, {"costs": [{"amount": True}]},
    {"costs": [{"extra": 1}]}, {"costs": ["x"]}, {"costs": [{}] * 11}, [],
])
def test_wrong_answers_are_refused(answers):
    with pytest.raises(questions.AnswerError):
        questions.clean_answers(questions.questions_in(questions.SECTIONS), answers)


# ── Drafts ──────────────────────────────────────────────────────────────────

def start(client, roles=("collector",), mfp_id=25):
    profile = create(client)
    response = client.post(URL, json={"profile_id": profile["profile_id"], "mfp_id": mfp_id, "roles": list(roles)})
    assert response.status_code == 201, response.text
    return response.json()["contribution"]


def save(client, draft, revision=None, **body):
    body = {"revision": revision or draft["revision"], "answers": {}, "restricted_sections": [], **body}
    return client.put(f"{URL}/{draft['contribution_id']}", json=body)


def test_draft_is_saved_and_resumed(login):
    draft = start(login("expert"))
    assert draft["status"] == "draft" and draft["material"] == "Mahua Flowers (dried)"
    answers = {"plant_part": "Flowers", "drying": "नमूना उत्तर", "techniques": [{"method": "Sample"}]}
    saved = save(login("expert"), draft, answers=answers, restricted_sections=["traditional"])
    assert saved.status_code == 200 and saved.json()["contribution"]["revision"] == 2
    # A new login, as if on another day.
    again = login("expert")
    resumed = again.get(f"{URL}/{draft['contribution_id']}").json()["contribution"]
    assert resumed["answers"] == answers and resumed["restricted_sections"] == ["traditional"]
    listed = again.get(f"/api/tekaim/profiles/{draft['profile_id']}/contributions").json()["contributions"]
    assert [c["contribution_id"] for c in listed] == [draft["contribution_id"]] and "answers" not in listed[0]


def test_older_copy_cannot_overwrite_newer_answers(login):
    client = login("coord")
    draft = start(client)
    assert save(client, draft, answers={"drying": "new"}).status_code == 200
    assert save(client, draft, answers={"drying": "old"}).status_code == 409
    assert client.get(f"{URL}/{draft['contribution_id']}").json()["contribution"]["answers"] == {"drying": "new"}


def test_only_one_of_several_parallel_saves_wins(login, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    draft = start(login("coord"))
    # Many rounds, because a faulty lock only fails now and then.
    with ThreadPoolExecutor(8) as pool:
        for revision in range(1, 41):
            save_once = lambda i: store.save_draft(draft["contribution_id"], revision, {"answers_json": str(i)})
            assert sum(bool(r) for r in pool.map(save_once, range(8))) == 1


@pytest.mark.parametrize("body", [
    {"answers": {"products": [{"name": "x"}]}},  # not asked of a collector
    {"answers": {"plant_part": "Seeds"}},  # wrong part for Mahua flowers
    {"answers": {"drying": 1}},
    {"restricted_sections": ["products"]},
])
def test_invalid_saves_change_nothing(login, body):
    client = login("coord")
    draft = start(client)
    assert save(client, draft, **body).status_code == 422
    assert client.get(f"{URL}/{draft['contribution_id']}").json()["contribution"]["revision"] == 1


def test_draft_must_match_the_profile(login):
    client = login("coord")
    profile_id = create(client)["profile_id"]
    for change in ({"mfp_id": 6}, {"roles": ["artisan"]}, {"roles": []}, {"profile_id": "missing"}):
        body = {"profile_id": profile_id, "mfp_id": 25, "roles": ["collector"], **change}
        assert client.post(URL, json=body).status_code == (404 if "profile_id" in change else 422)


@pytest.mark.parametrize("username,status", [("coord2", 404), ("expert2", 404), ("reviewer", 403), ("admin", 403)])
def test_drafts_are_private(login, username, status):
    draft = start(login("coord"))
    other, url = login(username), f"{URL}/{draft['contribution_id']}"
    assert other.get(url).status_code == status
    assert other.delete(url).status_code == status
    assert save(other, draft).status_code == status
    assert other.get(f"/api/tekaim/profiles/{draft['profile_id']}/contributions").status_code == status
    body = {"profile_id": draft["profile_id"], "mfp_id": 25, "roles": ["collector"]}
    assert other.post(URL, json=body).status_code == status


def test_withdrawn_consent_stops_changes_but_allows_deleting(login):
    client = login("expert")
    draft = start(client)
    profile_url = f"/api/tekaim/profiles/{draft['profile_id']}"
    assert client.post(profile_url + "/withdraw").status_code == 200
    assert save(client, draft).status_code == 422
    body = {"profile_id": draft["profile_id"], "mfp_id": 25, "roles": ["collector"]}
    assert client.post(URL, json=body).status_code == 422
    assert client.delete(f"{URL}/{draft['contribution_id']}").json() == {"deleted": True}
    assert client.get(f"{URL}/{draft['contribution_id']}").status_code == 404


def test_draft_limit(login, monkeypatch):
    monkeypatch.setattr(contributions, "MAX_OPEN_DRAFTS", 1)
    client = login("coord")
    draft = start(client)
    body = {"profile_id": draft["profile_id"], "mfp_id": 25, "roles": ["collector"]}
    assert client.post(URL, json=body).status_code == 422


def test_contributions_stay_out_of_the_public_material_graph(login, test_driver_if_real):
    start(login("coord"))
    outgoing = test_driver_if_real.execute_query("MATCH (:Material)-[r]->(n) WHERE NOT n:State RETURN count(r) AS n").records[0]["n"]
    assert outgoing == 0
