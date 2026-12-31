"""Decides which expert knowledge may be used in an answer, and how it is credited.

Permissions are read from the database for every question, so withdrawing consent
takes effect immediately. Nothing that fails these rules reaches the AI service.
"""
from __future__ import annotations

import json
import re
from typing import Iterator, Optional

from . import options, questions
from .profiles import current_consent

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
TOPIC_WORDS = {
    "collection": r"collect|harvest|gather|pluck|pick|इकट्ठा|संग्रह|तोड़",
    "drying": r"\bdry|\bdried(?! flower)|सुखा|वाळव",
    "preservation": r"preserv|stor(e|ing|age)|shelf|keep|रख|भंडार|साठव",
    "processing": r"process|clean|sort|प्रसंस्करण",
    "products": r"product|make from|made from|recipe|उत्पाद",
    "market": r"price|cost|sell|buyer|market|demand|income|कीमत|बाज़ार|बाजार|भाव",
}


def asked_topics(question: str) -> list[str]:
    return [topic for topic, words in TOPIC_WORDS.items() if re.search(words, question, re.IGNORECASE)]


def asked_state(question: str) -> Optional[str]:
    text = question.casefold()
    return next((s for s in options.STATES if re.search(rf"\b{re.escape(s.casefold())}\b", text)), None)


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


def _scrub(text: str, profile: dict) -> str:
    """Remove the contributor's own name, contact and exact place if they appear in an answer."""
    for field in ("name", "contact", "village", "block"):
        value = (profile.get(field) or "").strip()
        if len(value) >= 3:
            text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", "[removed]", text, flags=re.IGNORECASE)
    return text


def _plain(question: dict, value) -> str:
    if isinstance(value, list):
        return ", ".join(value)
    return f"{value:g}" if isinstance(value, float) else str(value)


def _passages(contribution: dict) -> Iterator[tuple[str, str]]:
    """Yield (topic, text) for each answer outside the private sections."""
    answers = json.loads(contribution["answers_json"])
    for section in questions.build(contribution["roles"], contribution["mfp_id"]):
        if section["id"] in contribution["restricted_sections"]:
            continue
        for question in section["questions"]:
            value = answers.get(question["id"])
            topic = QUESTION_TOPICS.get(question["id"], SECTION_TOPICS[section["id"]])
            if value is None or question["id"] == "plant_part":
                continue
            if question["kind"] != "group":
                yield topic, f"{question['label']} {_plain(question, value)}"
                continue
            for row in value:
                parts = [f"{f['label']}: {_plain(f, row[f['id']])}" for f in question["fields"] if f["id"] in row]
                yield topic, f"{question['item']}. " + "; ".join(parts)


def expert_sources(store, mfp_id: int, topics: list[str], state: Optional[str]) -> list[dict]:
    """Permitted passages, the asked topics first."""
    found = []
    for contribution in store.list_submitted(mfp_id):
        profile = store.get_profile(contribution["profile_id"])
        if not may_use(contribution, profile) or (state and contribution["state"] != state):
            continue
        anonymous = current_consent(profile)["attribution"] == "anonymous"
        for topic, text in _passages(contribution):
            found.append({
                "kind": "expert", "topic": topic, "text": _scrub(text, profile),
                "credit": credit(contribution, profile),
                "plant_part": json.loads(contribution["answers_json"])["plant_part"],
                "state": None if anonymous else contribution["state"],
                "contribution_id": contribution["contribution_id"], "revision": contribution["revision"],
                "sample": bool(profile.get("sample")),
            })
    found.sort(key=lambda item: item["topic"] not in topics)
    kept, size = [], 0
    for item in found[:MAX_PASSAGES]:
        size += len(item["text"])
        if size > MAX_CHARACTERS:
            break
        kept.append({"id": f"E{len(kept) + 1}", **item})
    return kept
