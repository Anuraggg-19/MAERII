"""What changed between two versions of one account.

Every version is a separate record that is locked once submitted. Records made
before corrections existed have no version fields; they are simply version 1.
"""
from __future__ import annotations

import json

from . import questions
from .media import STAGES

# A version that may be corrected, and the only ones that can be the current one.
CURRENT = ("verified", "on_hold")
OPEN = ("draft", "submitted", "under_review")


def entry_id(contribution: dict) -> str:
    """The identity shared by all versions of one account."""
    return contribution.get("entry_id") or contribution["contribution_id"]


def number(contribution: dict) -> int:
    return contribution.get("version") or 1


def pair(a: dict, b: dict) -> tuple[list[str], str]:
    """The two accounts, and exactly which text of each. Both are the same in either order."""
    first, second = sorted((a, b), key=entry_id)
    basis = "|".join(f"{c['contribution_id']}:{c['revision']}" for c in (first, second))
    return [entry_id(first), entry_id(second)], basis


def _text(question: dict, value) -> str:
    if value is None:
        return ""
    if question["kind"] == "group":
        return "\n".join(
            f"{i}. " + "; ".join(f"{f['label']}: {_text(f, row[f['id']])}" for f in question["fields"] if f["id"] in row)
            for i, row in enumerate(value, 1)
        )
    return ", ".join(value) if isinstance(value, list) else str(value)


def _private(value: bool) -> str:
    return "MAERII team only" if value else "As the consent allows"


def changes(old: dict, new: dict, old_media: list[dict], new_media: list[dict], place: dict) -> list[dict]:
    """Every difference a reviewer must see: answers, privacy, files and place."""
    found = []

    def note(section: str, label: str, before: str, after: str) -> None:
        if before != after:
            found.append({"section": section, "label": label, "before": before, "after": after})

    before, after = json.loads(old["answers_json"]), json.loads(new["answers_json"])
    for section in questions.build(new["roles"], new["mfp_id"]):
        for question in section["questions"]:
            key = question["id"]
            note(section["title"], question["label"], _text(question, before.get(key)), _text(question, after.get(key)))
        note(section["title"], "Who may see this section",
             *(_private(section["id"] in item["restricted_sections"]) for item in (old, new)))
    for field in ("state", "district"):
        note("Place", field.capitalize(), old.get(field) or "", place.get(field) or "")

    was, now = ({item["sha256"]: item for item in media} for media in (old_media, new_media))
    for key in [*was, *(k for k in now if k not in was)]:
        described = [
            f"{STAGES[m['stage']]} ({m['kind']}). {m['caption']} Seen by: {_private(m['private'])}" if m else ""
            for m in (was.get(key), now.get(key))
        ]
        note("Photos and files", "File", *described)
    return found
