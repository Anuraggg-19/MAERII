"""Automatic checks on one account. They point things out; only a person can verify knowledge."""
from __future__ import annotations

from .compare import has_local_unit, words as _words
from .questions import MATERIAL_PARTS

PART_WORDS = {
    "Flowers": {"flower", "flowers", "phool", "फूल"},
    "Seeds": {"seed", "seeds", "beej", "बीज"},
}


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
            elif has_local_unit(row["basis"]):
                issues.append(_issue(
                    "note", "economics", f"{name.capitalize()} {number} is for “{row['basis']}”. If you can, add the weight or size.",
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
