"""Automatic checks. They point things out; only a person can verify knowledge.

Differences between contributors may be valid local variations, so they are
flagged for the reviewer and never merged or corrected.
"""
from __future__ import annotations

import re
from typing import Iterator, Optional

from .questions import MATERIAL_PARTS

SIMILAR, MIN_WORDS = 0.7, 8
PRICE_GAP = 3
PART_WORDS = {
    "Flowers": {"flower", "flowers", "phool", "फूल"},
    "Seeds": {"seed", "seeds", "beej", "बीज"},
}


def _texts(value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _words(value) -> set[str]:
    return {word for text in _texts(value) for word in re.split(r"[\s.,;:!?()/|।-]+", text.casefold()) if word}


def _issue(level: str, section: str, text: str) -> dict:
    return {"level": level, "section": section, "text": text}


def own_checks(answers: dict, sections: list[dict], mfp_id: int, state: str, facts: dict) -> list[dict]:
    """Checks on one account. A "problem" blocks submission; a "note" does not."""
    issues = []
    if not answers.get("plant_part"):
        issues.append(_issue("problem", "identification", "Choose which part of the plant this is about."))
    answered = {section["id"] for section in sections if any(q["id"] in answers for q in section["questions"])}
    if not answered - {"identification"}:
        issues.append(_issue("problem", sections[0]["id"], "Answer at least one question beyond “The material”."))
    for number, row in enumerate(answers.get("products", []), 1):
        if not row.get("name"):
            issues.append(_issue("problem", "products", f"Give product {number} a name."))
    for key, name, subject in (("costs", "cost", "type"), ("prices", "price", "sold")):
        for number, row in enumerate(answers.get(key, []), 1):
            if row.get("amount") is None or not row.get("basis") or not row.get(subject):
                issues.append(_issue(
                    "problem", "economics", f"Complete {name} {number}: what it is for, the amount, and for how much."
                ))

    for section in sections:
        if section["id"] not in answered:
            issues.append(_issue("note", section["id"], f"“{section['title']}” has no answers."))
    expected = MATERIAL_PARTS.get(mfp_id, [])
    if len(expected) == 1:
        used = _words({key: value for key, value in answers.items() if key != "plant_part"})
        for part, words in PART_WORDS.items():
            if part not in expected and used & words and not used & PART_WORDS[expected[0]]:
                issues.append(_issue(
                    "note", "identification",
                    f"The answers mention {part.lower()} but not {expected[0].lower()}. Check they are about the right part.",
                ))
    if facts["states"] and state not in facts["states"]:
        issues.append(_issue(
            "note", "identification", f"MAERII does not list this material in {state} yet. Check the material and the place.",
        ))
    given, known = ("".join((text or "").casefold().split()) for text in (answers.get("scientific_name"), facts["scientific_name"]))
    if given and known and given != known:
        issues.append(_issue(
            "note", "identification", f"The scientific name differs from MAERII's record, {facts['scientific_name']}.",
        ))
    return issues


def _price_gap(mine: list[dict], theirs: list[dict]) -> Optional[str]:
    def key(row: dict) -> tuple:
        return tuple((row.get(field) or "").strip().casefold() for field in ("sold", "basis"))
    for a in mine:
        for b in theirs:
            low, high = sorted((a.get("amount") or 0, b.get("amount") or 0))
            if key(a) == key(b) and all(key(a)) and low and high >= PRICE_GAP * low:
                return f"Very different price for {a['sold']}: ₹{a['amount']:g} here, ₹{b['amount']:g} there ({a['basis']})."
    return None


def compare(answers: dict, other: dict, same_file: bool) -> list[dict]:
    """Flag a possible duplicate of, or a difference from, another account of the same material."""
    flags = []
    mine, theirs = _words(answers), _words(other)
    if min(len(mine), len(theirs)) >= MIN_WORDS and len(mine & theirs) / len(mine | theirs) >= SIMILAR:
        flags.append({"kind": "duplicate", "text": "The answers are almost the same. This may be a duplicate."})
    if same_file:
        flags.append({"kind": "duplicate", "text": "The same file is attached to both."})
    months, other_months = answers.get("season", []), other.get("season", [])
    if months and other_months and not set(months) & set(other_months):
        flags.append({
            "kind": "difference",
            "text": f"Different collection months: {', '.join(months)} here, {', '.join(other_months)} there.",
        })
    gap = _price_gap(answers.get("prices", []), other.get("prices", []))
    if gap:
        flags.append({"kind": "difference", "text": gap})
    return flags
