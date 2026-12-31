"""The questionnaire: one template that adapts to the contributor's work and the material."""
from __future__ import annotations

import math
from typing import Any, Optional

QUESTIONNAIRE_VERSION = "1"
SHORT, LONG = 300, 4000
MAX_NUMBER = 1_000_000_000

MAHUA_SEED, MAHUA_FLOWERS = 6, 25
PLANT_PARTS = [
    "Flowers", "Fruit", "Seeds", "Leaves", "Bark", "Roots", "Stem or wood", "Grass or fibre",
    "Gum or resin", "Whole plant", "Insect or animal product", "Other",
]
# Seeds and flowers of one tree need different methods, so these materials allow one part only.
MATERIAL_PARTS = {MAHUA_SEED: ["Seeds"], MAHUA_FLOWERS: ["Flowers"]}
MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

GATHERERS = ("collector", "knowledge_holder", "specialist")
HANDLERS = ("collector", "processor", "artisan", "manufacturer", "knowledge_holder", "specialist")
MAKERS = ("artisan", "processor", "manufacturer", "specialist")


def _q(key: str, label: str, kind: str = "long", **extra: Any) -> dict:
    """kind: short, long, number, choice, multi or group. roles/mfp_ids limit who is asked."""
    return {"id": key, "label": label, "kind": kind, **extra}


SECTIONS = [
    {"id": "identification", "title": "The material", "questions": [
        _q("local_names", "What do people call it locally?", "short", hint="Give every name you know."),
        _q("scientific_name", "Scientific name, if known", "short"),
        _q("plant_part", "Which part is this about?", "choice", options=PLANT_PARTS),
        _q("availability", "Where is it found in your area?"),
        _q("season", "In which months is it collected?", "multi", options=MONTHS),
    ]},
    {"id": "collection", "title": "Collecting", "roles": GATHERERS, "questions": [
        _q("suitable_material", "How do you know the material is good enough to collect?"),
        _q("techniques", "How do you collect it?", "group", item="Method", max=6, fields=[
            _q("method", "Describe the method, step by step"),
            _q("circumstances", "When or where do you use this method?"),
            _q("tools", "Tools used", "short"),
        ]),
        _q("flower_collection_time", "At what time of day do you collect the flowers, and why?", mfp_ids=[MAHUA_FLOWERS]),
        _q("precautions", "What do you take care about while collecting?"),
        _q("sustainability", "What do you do so that it keeps growing and is there next year?"),
        _q("collection_challenges", "What makes collecting difficult?"),
    ]},
    {"id": "processing", "title": "Cleaning, drying and storing", "roles": HANDLERS, "questions": [
        _q("cleaning", "How do you clean and sort it?"),
        _q("drying", "How do you dry it?", hint="Place, how long it takes, and what you do if the weather is bad."),
        _q("flower_dry_test", "How can you tell the flowers are dry enough?", mfp_ids=[MAHUA_FLOWERS]),
        _q("storage", "How do you store it, and how long does it keep?"),
        _q("procedures", "Other processing steps", "group", item="Step", max=10, fields=[
            _q("step", "What is done?"),
            _q("equipment", "Equipment used", "short"),
            _q("duration", "How long does it take?", "short"),
            _q("conditions", "Conditions that matter", "short", hint="For example weather, temperature or water."),
        ]),
        _q("defects", "Problems and how you solve them", "group", item="Problem", max=6, fields=[
            _q("problem", "What goes wrong, and at which step?"),
            _q("solution", "How do you deal with it?"),
        ]),
    ]},
    {"id": "products", "title": "Products made from it", "roles": MAKERS, "questions": [
        _q("products", "Products you make", "group", item="Product", max=6, fields=[
            _q("name", "Product name", "short"),
            _q("batch", "Amount these answers are for", "short", hint="For example one batch of 5 kg. Use the same amount below."),
            _q("method", "How is it made, step by step?"),
            _q("raw_materials", "Raw materials and amounts"),
            _q("tools", "Tools and machines", "short"),
            _q("time", "Time taken", "short"),
            _q("output", "Usable amount produced", "short"),
            _q("wastage", "Amount wasted", "short"),
            _q("quality", "How do you judge good quality?"),
            _q("packaging", "Packaging", "short"),
            _q("shelf_life", "How long does it keep?", "short"),
        ]),
    ]},
    {"id": "economics", "title": "Costs and selling", "questions": [
        _q("costs", "What does it cost you?", "group", item="Cost", max=10, fields=[
            _q("type", "Kind of cost", "choice", options=["Buying material", "Processing", "Production", "Transport", "Packaging", "Other"]),
            _q("amount", "Amount in rupees", "number"),
            _q("basis", "For how much?", "short", hint="For example per kg or per trip."),
        ]),
        _q("prices", "What price do you get?", "group", item="Price", max=10, fields=[
            _q("sold", "What is sold?", "short"),
            _q("amount", "Price in rupees", "number"),
            _q("basis", "For how much?", "short", hint="For example per kg."),
            _q("place", "Where is it sold?", "short"),
            _q("period", "In which month or season?", "short"),
        ]),
        _q("buyers", "Who buys it, or might buy it?"),
        _q("demand", "What have you noticed about demand?"),
        _q("selling_difficulties", "What makes selling difficult?"),
    ]},
    {"id": "traditional", "title": "Traditional knowledge", "questions": [
        _q("inherited", "What did you learn from your elders about this?"),
        _q("undocumented", "What do you know that is not written in books?"),
        _q("innovations", "Have you or your community found new ways of doing something?"),
        _q("recommendations", "What advice would you give others?"),
    ]},
]


class AnswerError(ValueError):
    """An answer has the wrong form; safe to show to the user."""


def _applies(entry: dict, roles: list[str], mfp_id: int) -> bool:
    return (
        ("roles" not in entry or bool(set(entry["roles"]) & set(roles)))
        and ("mfp_ids" not in entry or mfp_id in entry["mfp_ids"])
    )


def build(roles: list[str], mfp_id: int) -> list[dict]:
    """Return only the sections and questions this person should be asked."""
    sections = []
    for section in SECTIONS:
        if not _applies(section, roles, mfp_id):
            continue
        questions = []
        for question in section["questions"]:
            if _applies(question, roles, mfp_id):
                question = {key: value for key, value in question.items() if key not in ("roles", "mfp_ids")}
                if question["id"] == "plant_part":
                    question["options"] = MATERIAL_PARTS.get(mfp_id, PLANT_PARTS)
                questions.append(question)
        sections.append({"id": section["id"], "title": section["title"], "questions": questions})
    return sections


def _clean(question: dict, value: Any) -> Optional[Any]:
    """Return the tidy value, or None when it was left unanswered."""
    kind, label = question["kind"], question["label"]
    if value is None or value == "" or value == []:
        return None
    if kind in ("short", "long"):
        limit = SHORT if kind == "short" else LONG
        if not isinstance(value, str):
            raise AnswerError(f"“{label}” must be text")
        value = value.strip()
        if len(value) > limit:
            raise AnswerError(f"“{label}” must be {limit} characters or fewer")
        return value or None
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not 0 <= value <= MAX_NUMBER:
            raise AnswerError(f"“{label}” must be a number, zero or more")
        return value
    if kind == "choice":
        if value not in question["options"]:
            raise AnswerError(f"Choose one of the listed answers for “{label}”")
        return value
    if not isinstance(value, list):
        raise AnswerError(f"“{label}” must be a list")
    if kind == "multi":
        if any(item not in question["options"] for item in value):
            raise AnswerError(f"Choose from the listed answers for “{label}”")
        return [option for option in question["options"] if option in value]
    if len(value) > question["max"]:
        raise AnswerError(f"“{label}” allows up to {question['max']} entries")
    rows = [clean_answers(question["fields"], row) for row in value]
    return [row for row in rows if row] or None


def clean_answers(questions: list[dict], answers: Any) -> dict:
    """Validate answers and drop blanks. A blank means "not answered", never zero."""
    if not isinstance(answers, dict):
        raise AnswerError("Answers are not in the expected form")
    known = {question["id"]: question for question in questions}
    if set(answers) - set(known):
        raise AnswerError("These answers do not belong to this questionnaire. Reload the page")
    cleaned = {key: _clean(known[key], value) for key, value in answers.items()}
    return {key: value for key, value in cleaned.items() if value is not None}


def template() -> dict:
    """The whole questionnaire with its rules, for choosing the questions on a device without internet."""
    return {
        "version": QUESTIONNAIRE_VERSION, "sections": SECTIONS,
        "parts": PLANT_PARTS, "material_parts": MATERIAL_PARTS,
    }


def questions_in(sections: list[dict]) -> list[dict]:
    return [question for section in sections for question in section["questions"]]
