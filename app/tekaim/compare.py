"""Compare two accounts of the same material, like with like, for the reviewer.

This only points things out. Each finding is one of:

  duplicate      they may say the same thing (or two people simply agree)
  conditions     they differ, and so do the circumstances: both may be right
  contradiction  they differ although the stated circumstances are the same
  context        something is missing, so they cannot be compared yet

Original answers are always shown next to a finding. Units are converted only when
that is certain: hours, days and weeks, or grams, kilograms, quintals and tonnes.
A month has no fixed number of days, and a basket no fixed weight.
"""
from __future__ import annotations

import re
import unicodedata
from fractions import Fraction
from typing import Iterator, Optional

from .questions import SECTIONS

SIMILAR, MIN_WORDS, MIN_SECTION_WORDS = 0.7, 8, 4
PRICE_GAP = 3
SPLIT = re.compile(r"[\s.,;:!?()/|।\"“”-]+")

# ── Reading an answer ───────────────────────────────────────────────────────

NUMBERS = {word: number for number, words in enumerate((
    "one एक ek", "two दो do", "three तीन teen", "four चार char", "five पांच पाँच panch", "six छह छः", "seven सात saat",
    "eight आठ aath", "nine नौ", "ten दस das", "eleven", "twelve",
), 1) for word in words.split() if word != "do"}
NUMBER = r"\d+(?:\.\d+)?|" + "|".join(sorted(NUMBERS, key=len, reverse=True))
END = r"(?![^\W_])"  # the word ends here; \b does not work after Hindi vowel signs
TIME_UNITS = {
    "minutes?|mins?|मिनट": ("hours", 1 / 60), "hours?|hrs?|घंटे|घंटा|घंटों|घण्टे": ("hours", 1),
    "days?|दिनों|दिन|din": ("hours", 24), "weeks?|हफ्ते|हफ़्ते|सप्ताह": ("hours", 168),
    "months?|महीने|महीना|माह": ("months", 1), "years?|साल|वर्ष": ("months", 12),
}
AMOUNT_UNITS = {
    "kgs?|kilos?|kilograms?|किलो|किग्रा": ("kg", 1), "grams?|gms?|g|ग्राम": ("kg", 0.001),
    "quintals?|क्विंटल": ("kg", 100), "tonnes?": ("kg", 1000),
    "litres?|liters?|l|लीटर": ("litre", 1), "ml|millilitres?|milliliters?": ("litre", 0.001),
    "pieces?|pcs|नग": ("piece", 1), "dozens?|दर्जन": ("piece", 12),
}
# Known words for amounts that have no fixed size.
LOCAL_UNITS = {
    "basket", "bag", "sack", "bundle", "tin", "pot", "heap", "packet", "bottle", "box", "tokri", "bori", "paili",
    "टोकरी", "बोरी", "बोरा", "गट्ठर", "पैकेट", "डिब्बा",
}
# group: {what it is called here: words that mean it}
FACETS = {
    "setting": {
        "in the sun": "sun sunlight sunshine sunny sundry sundried dhoop धूप",
        "in the shade": "shade shaded shadow indoors indoor chhaya छाया छांव छाँव",
        "with heat or smoke": "fire smoke smoked oven stove dryer drier आग धुआं",
    },
    "surface": {
        "a mat": "mat mats चटाई", "a tray": "tray trays", "a net": "net nets जाल",
        "the ground": "ground floor जमीन ज़मीन", "a cloth or sheet": "cloth sheet tarpaulin कपड़ा कपड़े",
    },
    "container": {
        "a tin": "tin tins", "a bag or sack": "bag bags sack sacks बोरी", "a clay pot": "clay earthen मटका मटके",
        "plastic": "plastic प्लास्टिक", "glass": "glass jar jars", "a basket": "basket baskets टोकरी",
    },
    "material": {"metal": "metal iron steel aluminium लोहा लोहे"},
}
FACET_WORDS = {
    word: (group, name) for group, names in FACETS.items() for name, words in names.items() for word in words.split()
}
NEGATIONS = {"not", "instead", "never", "avoid", "without", "don't", "away", "cannot", "can't"}
HINDI_NEGATIONS = {"नहीं", "न", "मत", "बिना"}
STOP = set(
    "a an and the it its is are be in on of to for at by with then until them they that this we i our or as do "
    "है हैं को में से का की के और पर तक".split()
)
CLAUSE = re.compile(r"[;!?।\n]+|[.,](?!\d)|\bbut\b", re.IGNORECASE)


def _tidy(text: str) -> str:
    return text.casefold().replace("’", "'")


def _tokens(text: str) -> list[str]:
    return [word for word in SPLIT.split(_tidy(text)) if word]


def _texts(value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def words(value) -> set[str]:
    return {word for text in _texts(value) for word in _tokens(text)}


def _number(text: str) -> float:
    return float(NUMBERS.get(text) or text)


def _measures(text: str, units: dict) -> dict[tuple, str]:
    """Every (kind of unit, lowest, highest) stated in the text, with the words used."""
    found = {}
    for names, (family, factor) in units.items():
        pattern = rf"(?<![\w.])(?:({NUMBER})\s*(?:to|or|-|–|से)\s*)?({NUMBER})\s*(?:full\s+|whole\s+)?(?:{names}){END}"
        for match in re.finditer(pattern, text):
            if re.search(r"(?:every|each|per|after|हर)\s*$", text[:match.start()]):
                continue  # "turn every 2 hours" is not how long it takes
            high = _number(match[2])
            low = _number(match[1]) if match[1] else high
            found[family, round(min(low, high) * factor, 6), round(max(low, high) * factor, 6)] = match[0].strip()
    return found


class Practice:
    """What one free-text answer says: how long, under which conditions, and what it advises against."""

    def __init__(self, text: str):
        self.text, self.used, self.avoided, positive = text, {}, {}, []
        for clause in CLAUSE.split(_tidy(text)):
            tokens = _tokens(clause)
            cut = next((i for i, t in enumerate(tokens) if t in NEGATIONS and tokens[i + 1:i + 2] != ["longer"]), len(tokens))
            if HINDI_NEGATIONS & set(tokens):
                cut = 0
            for index, token in enumerate(tokens):
                group, name = FACET_WORDS.get(token, (None, None))
                if token in ("roof", "छत") and "under" in tokens[max(0, index - 3):index]:
                    group, name = "setting", "in the shade"
                if group:
                    (self.used if index < cut else self.avoided).setdefault(group, set()).add(name)
            if cut == len(tokens):
                positive.append(clause)
            elif cut:
                positive.append(clause[:clause.find(tokens[cut])])
        self.times = _measures(" ; ".join(positive), TIME_UNITS)
        self.words = {self._stem(t) for t in _tokens(text)} - STOP

    @staticmethod
    def _stem(word: str) -> str:
        if word in FACET_WORDS:
            return FACET_WORDS[word][1]
        for ending in ("ing", "ed", "s"):
            if word.endswith(ending) and len(word) > len(ending) + 2:
                word = word[:-len(ending)]
                break
        return word.rstrip("e")


def stems(text: str) -> set[str]:
    """The words of a name in a form that ignores endings: "Flowers" and "flower"."""
    return {Practice._stem(word) for word in words(text)}


# ── Comparing ───────────────────────────────────────────────────────────────

LABELS = {q["id"]: (section["id"], q["label"]) for section in SECTIONS for q in section["questions"]}


def _finding(kind: str, question: str, text: str, here="", there="", label: str = "") -> dict:
    section, title = LABELS.get(question, ("", ""))
    return {"kind": kind, "section": section, "label": label or title, "text": text, "here": str(here), "there": str(there)}


def _similar(a: set, b: set, least: int) -> bool:
    return min(len(a), len(b)) >= least and len(a & b) / len(a | b) >= SIMILAR


def _same_measures(a: dict, b: dict) -> Optional[bool]:
    """True or False when that is certain, otherwise None."""
    if set(a) == set(b):
        return True
    if len(a) != 1 or len(b) != 1:
        return None  # several amounts: which belong together is for a person to read
    (family, low, high), (other_family, other_low, other_high) = *a, *b
    if family != other_family:
        return None
    return low <= other_high and other_low <= high


def _names(values: set) -> str:
    return " and ".join(sorted(values))


def _place(here: dict, there: dict) -> str:
    a, b = here.get("state"), there.get("state")
    return f"{a} here, {b} there" if a and b and a != b else ""


def _practices(question: str, key: str, need: str, here: str, there: str, place: str) -> list[dict]:
    """Drying or storing. `key` is the condition without which times cannot be compared."""
    a, b = Practice(here), Practice(there)

    def result(kind: str, text: str) -> list[dict]:
        return [_finding(kind, question, text, here, there)]

    for one, two in ((a, b), (b, a)):
        for group, names in one.used.items():
            clash = names & two.avoided.get(group, set())
            if clash:
                return result("contradiction", f"One account uses {_names(clash)}; the other advises against it.")
    differing = [
        f"{_names(a.used[group])} here, {_names(b.used[group])} there"
        for group in FACETS if a.used.get(group) and b.used.get(group) and not a.used[group] & b.used[group]
    ]
    if a.times and b.times:
        same = _same_measures(a.times, b.times)
        times = f"{', '.join(a.times.values())} here, {', '.join(b.times.values())} there"
        if same is None:
            return result("context", f"The times cannot be compared with certainty: {times}. Please read both.")
        if not same:
            reasons = differing + ([place] if place else [])
            if reasons:
                return result("conditions", f"Different times: {times}. The circumstances differ too: {'; '.join(reasons)}.")
            if not a.used.get(key) or not b.used.get(key):
                return result("context", f"Different times: {times}. Ask {need} before comparing them.")
            return result("contradiction", f"Different times: {times}, under the same stated conditions.")
        if not differing and a.used.get(key) and b.used.get(key):
            return result("duplicate", "The same time and the same conditions. These may describe one practice, or two people who agree.")
    if differing:
        return result("conditions", f"Different ways: {'; '.join(differing)}.")
    if _similar(a.words, b.words, MIN_SECTION_WORDS):
        return result("duplicate", "Almost the same words.")
    return []


def _seasons(here: list, there: list, place: str) -> list[dict]:
    if not here or not there or set(here) & set(there):
        return []
    text = "They collect in different months."
    if place:
        return [_finding("conditions", "season", f"{text} The place differs too: {place}.", ", ".join(here), ", ".join(there))]
    return [_finding("contradiction", "season", f"{text} Both are from the same state.", ", ".join(here), ", ".join(there))]


# The quantity a price is for. The whole text must match, so nothing in it is ever skipped or guessed.
_WHOLE = r"\d{1,3}(?:,\d{2,3})*,\d{3}|\d+"
_SIZE = (
    rf"(?:(?P<whole>\d+)\s+)?(?P<over>\d+)\s*/\s*(?P<under>\d+)|(?P<half>half|आधा|आधे|quarter)(?:\s+an?)?"
    rf"|(?P<plain>(?:{_WHOLE})(?:\.\d+)?|{'|'.join(sorted(NUMBERS, key=len, reverse=True))}|an?)"
)
_CONTAINER = "(?:" + "|".join(sorted({re.escape(u) for u in LOCAL_UNITS} | {"pack"}, key=len, reverse=True)) + ")(?:e?s)?"
_BASIS = re.compile(
    r"(?:(?:₹|rs\.?|rupees)\s*(?=/|per\b))?(?:(?:for|per|each|every|/|प्रति|हर)\s*)*(?P<pack>"
    rf"(?P<count>\d+)\s*x\s*|(?:(?P<sets>\d+|{'|'.join(NUMBERS)}|an?)\s+)?{_CONTAINER}(?P<of>\s+of\s+|\s*[(:=]\s*|\s+))?"
    rf"(?:{_SIZE})?\s*(?P<unit>{'|'.join(AMOUNT_UNITS)}){END}"
    rf"(?:\s+(?:{_CONTAINER}|each|of|dried|dry|fresh|raw|wet|clean|cleaned|loose|mahua|flowers?|seeds?))*\s*\)?"
)
_UNIT = {names: re.compile(names) for names in AMOUNT_UNITS}


def _read_basis(text: str) -> Optional[tuple[str, Fraction]]:
    match = _BASIS.fullmatch(text)
    if not match or text.count("(") != text.count(")"):
        return None
    size, count = Fraction(1), Fraction(1)
    if match["under"]:
        if not int(match["under"]) or (match["whole"] and int(match["over"]) >= int(match["under"])):
            return None
        size = int(match["whole"] or 0) + Fraction(int(match["over"]), int(match["under"]))
    elif match["half"]:
        size = Fraction(1, 4 if match["half"] == "quarter" else 2)
    elif match["plain"]:
        plain = match["plain"].replace(",", "")
        size = Fraction(1 if plain in ("a", "an") else NUMBERS.get(plain) or plain)
    if match["pack"]:
        # "2 x kg" is incomplete, and "2 packets 500 g" may mean each packet or both together.
        sets = match["count"] or match["sets"] or "1"
        count = Fraction(1 if sets in ("a", "an") else NUMBERS.get(sets) or int(sets))
        if not (match["plain"] or match["half"] or match["under"]) or (match["sets"] and count != 1 and match["of"].strip() != "of"):
            return None
    family, factor = next(value for names, value in AMOUNT_UNITS.items() if _UNIT[names].fullmatch(match["unit"]))
    return family, count * size * Fraction(str(factor))


def _basis(text: str) -> Optional[tuple[str, float]]:
    """("kg", 0.5) for "1/2 kg" and ("kg", 1) for "2 x 500 g"; None when the size is not certain."""
    if len(text) > 200:
        return None
    text = re.sub("[¼½¾⅓⅔]", lambda m: " " + unicodedata.normalize("NFKC", m[0]), text)
    text = " ".join(_tidy(text).replace("\u2044", "/").replace("×", " x ").split()).rstrip(". ")
    found = _read_basis(text)
    extra = re.fullmatch(r"(.+?)\s*\((.+)\)", text)
    if not found and extra:  # "per quintal (100 kg)" says the same thing twice
        outer, inner = _read_basis(extra[1]), _read_basis(extra[2])
        found = outer if outer == inner else None
    return (found[0], float(found[1])) if found and Fraction(1, 10**6) <= found[1] <= 10**9 else None


def has_local_unit(text: str) -> bool:
    """A basket or bag whose size is not given."""
    return bool({w.rstrip("s") for w in words(text)} & {w.rstrip("s") for w in LOCAL_UNITS}) and not _basis(text)


def needs_size(text: str) -> bool:
    """A quantity was given, but not clearly enough to calculate with. "Per trip" is not a quantity."""
    mentions = has_local_unit(text) or re.search(r"\d", text) or any(
        re.search(rf"(?<![\w.])(?:{names}){END}", _tidy(text)) for names in AMOUNT_UNITS)
    return bool(mentions) and not _basis(text)


def _money(question: str, subject: str, here: list[dict], there: list[dict], place: str) -> list[dict]:
    """Prices or costs of the same thing. A small gap is normal and not mentioned."""
    found = []
    for a in here:
        for b in there:
            name = stems(a.get(subject) or "")
            if not name or name != stems(b.get(subject) or "") or name == {"other"}:
                continue
            low, high = sorted((a.get("amount") or 0, b.get("amount") or 0))
            if not low or not a.get("basis") or not b.get("basis"):
                continue
            shown = [
                f"₹{row['amount']:g}, {row['basis']}" + "".join(f", {row[k]}" for k in ("place", "period") if row.get(k))
                for row in (a, b)
            ]
            units = [_basis(row["basis"]) for row in (a, b)]
            label = f"{LABELS[question][1]} {a[subject]}"

            def add(kind: str, text: str) -> None:
                found.append(_finding(kind, question, text, *shown, label=label))

            if not all(units) or units[0][0] != units[1][0]:
                if _tidy(a["basis"]).strip() != _tidy(b["basis"]).strip():
                    add("context", "They use different units, and the size of one is not certain. Ask for the weight or size.")
                elif high >= PRICE_GAP * low:
                    add("context", "Very different amounts, but this unit has no fixed size. Ask for the weight or size.")
                continue
            low, high = sorted(row["amount"] / unit[1] for row, unit in zip((a, b), units))
            if high < PRICE_GAP * low * (1 - 1e-9):
                continue
            per = f"₹{a['amount'] / units[0][1]:g} per {units[0][0]} here, ₹{b['amount'] / units[1][1]:g} there"
            differing = [
                f"{word} differs" for key, word in (("place", "the market"), ("period", "the time of year"))
                if a.get(key) and b.get(key) and words(a[key]) != words(b[key])
            ] + ([f"the state differs ({place})"] if place else [])
            if differing:
                add("conditions", f"Very different amounts: {per}. The circumstances differ too: {'; '.join(differing)}.")
            elif question == "prices" and all(row.get(k) for row in (a, b) for k in ("place", "period")):
                add("contradiction", f"Very different amounts: {per}, for the same market and time of year.")
            else:
                add("context", f"Very different amounts: {per}. Ask where and when each applied.")
    return found


def _by_batch(field: str, name: str, units: dict, a: dict, b: dict, same_batch: Optional[bool]) -> Optional[tuple[str, str]]:
    if not a.get(field) or not b.get(field) or words(a[field]) == words(b[field]):
        return None
    first, second = (_measures(_tidy(row[field]), units) for row in (a, b))
    if first and second:
        same = _same_measures(first, second)
        if same:
            return None
        if same is False:
            if same_batch:
                return "contradiction", f"Different {name} for the same amount of material."
            return "context", f"Different {name}, but the amounts of material differ or are not stated."
    return "context", f"The {name} cannot be compared: the units differ or are not certain."


def _products(here: list[dict], there: list[dict]) -> list[dict]:
    found = []
    for a in here:
        for b in there:
            name = stems(a.get("name") or "")
            if not name or name != stems(b.get("name") or ""):
                continue
            label = f"Product: {a['name']}"
            batches = [_measures(_tidy(row.get("batch") or ""), AMOUNT_UNITS) for row in (a, b)]
            same_batch = _same_measures(*batches) if all(batches) else None
            for field, title, units in (
                ("output", "usable amounts", AMOUNT_UNITS), ("wastage", "wasted amounts", AMOUNT_UNITS),
                ("time", "times", TIME_UNITS),
            ):
                result = _by_batch(field, title, units, a, b, same_batch)
                if result:
                    shown = [f"{row[field]} (for {row.get('batch') or 'an amount not stated'})" for row in (a, b)]
                    found.append(_finding(result[0], "products", result[1], *shown, label=label))
            if _similar(Practice(a.get("method") or "").words, Practice(b.get("method") or "").words, MIN_SECTION_WORDS):
                found.append(_finding("duplicate", "products", "Almost the same method.", a["method"], b["method"], label=label))
    return found


def _repeats(here: dict, there: dict) -> list[dict]:
    """The same words in the same question."""
    found = []
    for question, value in here.items():
        if question in ("drying", "storage") or question not in LABELS or question not in there:
            continue
        pairs = []
        if isinstance(value, str) and isinstance(there[question], str):
            pairs = [(value, there[question])]
        elif question == "techniques":
            pairs = [(a["method"], b["method"]) for a in value for b in there[question] if a.get("method") and b.get("method")]
        for a, b in pairs:
            if _similar(Practice(a).words, Practice(b).words, MIN_SECTION_WORDS):
                found.append(_finding("duplicate", question, "Almost the same words.", a, b))
    return found


ORDER = ("contradiction", "duplicate", "context", "conditions")


def compare(here: dict, there: dict, same_file: bool = False, where: tuple[dict, dict] = ({}, {})) -> list[dict]:
    """Findings about two accounts. `where` holds the state each one is from."""
    found = [_finding("duplicate", "", "The same file is attached to both.", label="Photos and files")] if same_file else []
    if here.get("plant_part") != there.get("plant_part"):
        return found  # flowers and seeds are different things, even when the words agree
    place = _place(*where)
    mine, theirs = words(here), words(there)
    if _similar(mine, theirs, MIN_WORDS):
        found.append(_finding("duplicate", "", "The answers are almost the same. This may be a repeat.", label="Whole account"))
    for question, key, need in (
        ("drying", "setting", "whether it is dried in the sun or in the shade"),
        ("storage", "container", "what it is stored in"),
    ):
        if here.get(question) and there.get(question):
            found += _practices(question, key, need, here[question], there[question], place)
    found += _seasons(here.get("season", []), there.get("season", []), place)
    for question, subject in (("prices", "sold"), ("costs", "type")):
        found += _money(question, subject, here.get(question, []), there.get(question, []), place)
    found += _products(here.get("products", []), there.get("products", [])) + _repeats(here, there)
    return sorted(found, key=lambda item: ORDER.index(item["kind"]))
