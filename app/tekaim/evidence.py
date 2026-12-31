"""Decides which expert knowledge may be used in an answer, and how it is credited.

Permissions are read from the database for every question, so withdrawing consent
takes effect immediately. Nothing that fails these rules reaches the AI service.
"""
from __future__ import annotations

import json
from typing import Iterator, Optional

from . import options, questions
from .privacy import is_personal
from .profiles import current_consent
from .scope import PART_WORDS
from .versions import number

MAX_PASSAGES, MAX_CHARACTERS = 60, 20_000

TOPICS = {
    "about": "The material", "collection": "Collecting", "drying": "Drying", "preservation": "Storing and preserving",
    "processing": "Processing", "products": "Products", "market": "Costs and selling", "other": "Other knowledge",
}
SECTION_TOPICS = {
    "identification": "about", "collection": "collection", "processing": "processing",
    "products": "products", "economics": "market", "traditional": "other",
}
QUESTION_TOPICS = {"drying": "drying", "flower_dry_test": "drying", "storage": "preservation"}

def may_use(contribution: dict, profile: dict) -> bool:
    """Verified AND public AND the contributor knowingly allowed an outside AI service."""
    consent = current_consent(profile)
    return (
        contribution["status"] == "verified"
        and consent["status"] == "given"
        and consent["audience"] == "public"
        and consent["use_in_answers"] is True
        and consent["statement_version"] in options.AI_CONSENT_VERSIONS
    )


def credit(contribution: dict, profile: dict) -> str:
    """How the contributor asked to be described."""
    if profile.get("sample"):
        return "Made-up sample entry, not a real person"
    attribution = current_consent(profile)["attribution"]
    if attribution == "named" and profile.get("name"):
        return profile["name"]
    if attribution == "role_place":
        work = options.CONTRIBUTOR_TYPES[contribution["roles"][0]].lower()
        return f"{'An' if work[0] in 'aeiou' else 'A'} {work} from {contribution['state']}"
    return "A contributor who chose to stay anonymous"


def _plain(question: dict, value) -> str:
    if isinstance(value, list):
        return ", ".join(value)
    return f"{value:g}" if isinstance(value, float) else str(value)


def passages(contribution: dict) -> Iterator[dict]:
    """Yield each complete answer, in the contributor's own words, whether or not it may be shown.

    `passage_id` is the question and the row in the stored answer. A submitted version is
    locked, so within one version it always means the same statement.
    """
    answers = json.loads(contribution["answers_json"])
    for section in questions.build(contribution["roles"], contribution["mfp_id"]):
        for question in section["questions"]:
            value = answers.get(question["id"])
            if value is None or question["id"] == "plant_part":
                continue
            passage = {"section": section["id"], "question": question["id"], "row": None, "topic": QUESTION_TOPICS.get(question["id"], SECTION_TOPICS[section["id"]])}
            if question["kind"] != "group":
                yield {**passage, "passage_id": f"{question['id']}:single", "label": question["label"], "text": _plain(question, value)}
                continue
            for index, row in enumerate(value):
                fields = [(i, f) for i, f in enumerate(question["fields"]) if f["id"] in row]
                parts = [("" if i == 0 else f["label"] + ": ") + _plain(f, row[f["id"]]) for i, f in fields]
                yield {**passage, "passage_id": f"{question['id']}:{index}", "label": question["item"], "text": "; ".join(parts), "row": row}


def personal_passages(contribution: dict, profile: dict) -> list[dict]:
    """Answers that are withheld because they may contain a name, contact or exact place."""
    anonymous = current_consent(profile).get("attribution") == "anonymous"
    return [p for p in passages(contribution) if is_personal(p["text"], profile, anonymous)]


def _linked(store, mfp_id: int, contributions: list[dict]) -> dict[str, str]:
    """Accounts a reviewer linked as repeats share one name, so they are not counted as independent."""
    group = {c["contribution_id"]: c["contribution_id"] for c in contributions}
    # A decision only holds for the exact text it was made about.
    known = {f"{c['contribution_id']}:{c['revision']}": c["contribution_id"] for c in contributions}
    for item in store.list_comparisons(mfp_id):
        ids = [known.get(part) for part in item["basis"].split("|")]
        if item["decision"] == "duplicate" and all(ids):
            old, new = group[ids[1]], group[ids[0]]
            group = {key: new if value == old else value for key, value in group.items()}
    return group


def usable_passages(contribution: dict, profile: dict) -> list[dict]:
    """Everything in one account that may be shown, once the account itself may be used."""
    withheld = personal_passages(contribution, profile)
    return [p for p in passages(contribution) if p["section"] not in contribution["restricted_sections"] and p not in withheld]


def matching(contribution: dict, reference: dict) -> list[dict]:
    """The statements a report is about: one, or every candidate when an old report gives only a label."""
    if (reference.get("version") or 1) != number(contribution):
        return []
    if reference.get("passage_id"):
        return [p for p in passages(contribution) if p["passage_id"] == reference["passage_id"]]
    return [p for p in passages(contribution) if p["label"] == reference["label"] and p["topic"] == reference["topic"]]


def expert_sources(
    store, mfp_id: int, topics: list[str], state: Optional[str] = None, parts=frozenset(), exclusions=(),
    limited: bool = True,
) -> list[dict]:
    """Permitted passages, the asked topics first. `limited` keeps the text sent to the AI service short."""
    reported: dict[str, list[dict]] = {}
    for item in exclusions:
        if item.get("target_kind") == "expert":
            reported.setdefault(item["contribution_id"], []).append(item)
    found, submitted = [], store.list_submitted(mfp_id)
    linked = _linked(store, mfp_id, submitted)
    for contribution in submitted:
        profile = store.get_profile(contribution["profile_id"])
        if not may_use(contribution, profile) or (state and contribution["state"] != state):
            continue
        part = json.loads(contribution["answers_json"])["plant_part"]
        if parts and part in PART_WORDS and part not in parts:
            continue
        anonymous = current_consent(profile)["attribution"] == "anonymous"
        excluded = {p["passage_id"] for e in reported.get(contribution["contribution_id"], ()) for p in matching(contribution, e)}
        for passage in usable_passages(contribution, profile):
            if passage["passage_id"] in excluded:
                continue
            found.append({
                "kind": "expert", "topic": passage["topic"], "label": passage["label"], "text": passage["text"],
                "credit": credit(contribution, profile), "plant_part": part,
                "state": None if anonymous else contribution["state"],
                "contribution_id": contribution["contribution_id"], "version": number(contribution),
                "passage_id": passage["passage_id"],
                "account": linked[contribution["contribution_id"]],
                "sample": bool(profile.get("sample")),
                "question": passage["question"], "row": passage["row"], "recorded": contribution["created_at"][:7],
            })
    found.sort(key=lambda item: item["topic"] not in topics)
    kept, size = [], 0
    for item in found[:MAX_PASSAGES] if limited else found:
        size += len(item["text"])
        if limited and size > MAX_CHARACTERS:
            break
        kept.append({"id": f"E{len(kept) + 1}", **item})
    return kept
