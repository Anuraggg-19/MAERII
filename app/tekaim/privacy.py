"""Finds personal details in free text, however they are typed.

A doubtful passage is withheld whole. The AI service is never relied on to remove anything.
"""
from __future__ import annotations

import re
import unicodedata

_DIGIT_WORDS = "zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|शून्य|एक|दो|दोन|तीन|चार|पांच|पाँच|पाच|छह|छः|सहा|सात|आठ|नौ|नऊ"
_CONTACT = [
    # Nine or more digits with any spacing or punctuation. Commas are left out: 1,00,000 is a price.
    re.compile(r"\d(?:[\s\-–—.()/+_*]*\d){8,}"),
    re.compile(rf"(?:(?:{_DIGIT_WORDS})[\s,\-]+){{6,}}(?:{_DIGIT_WORDS})", re.IGNORECASE),
    re.compile(r"\S+\s*(?:@|\(at\)|\[at\]|\sat\s)\s*[\w-]+\s*(?:\.|\(dot\)|\[dot\]|\sdot\s)\s*[a-z]{2,}", re.IGNORECASE),
    re.compile(r"https?://|www\.|(?<!\w)@\w{3,}", re.IGNORECASE),
]
_OTHERS = [
    re.compile(r"\b(?:Shri|Shree|Smt|Mr|Mrs|Ms|Dr|Kumari)\b\.?\s*[A-Z]"),
    re.compile(r"\b(?!(?:The|Our|My|This|That|Every|Each|Any|Some|One|In|A|Their|Your|Nearby|Next|Weekly|Local|Same|Other|Another|Neighbouring|Neighboring)\b)[A-Z]\w+\s+(?:village|gaon|hamlet|tola)\b"),
    re.compile(r"\b[Vv]illage\s+(?:of\s+)?[A-Z]\w+"),
]
_LETTER = r"\w\u0900-\u0dff"  # \w alone misses Indian vowel signs


def _normal(text: str) -> str:
    """Plain digits, ordinary letters and no invisible characters."""
    out = []
    for char in unicodedata.normalize("NFKC", text):
        if unicodedata.category(char) == "Cf":
            continue
        digit = unicodedata.digit(char, None)
        out.append(char if digit is None else str(digit))
    decomposed = unicodedata.normalize("NFD", "".join(out))
    return unicodedata.normalize("NFC", re.sub("[\u0300-\u036f]", "", decomposed))


def has_contact(text: str) -> bool:
    text = _normal(text)
    return any(pattern.search(text) for pattern in _CONTACT)


def _appears(value: str, text: str) -> bool:
    """Find a value whatever spaces or punctuation are put between its letters."""
    letters = [re.escape(c) for c in _normal(value).casefold() if re.match(f"[{_LETTER}]", c) and c != "_"]
    if len(letters) < 3:
        return False
    return bool(re.search(rf"(?<![{_LETTER}])" + r"[\W_]*".join(letters) + rf"(?![{_LETTER}])", text))


def is_personal(text: str, profile: dict, anonymous: bool) -> bool:
    """True when the text may identify the contributor or someone else."""
    if has_contact(text) or any(pattern.search(_normal(text)) for pattern in _OTHERS):
        return True
    plain = _normal(text).casefold()
    contact = profile.get("contact") or ""
    number = re.sub(r"\D", "", _normal(contact))
    if len(number) >= 6 and number[-6:] in re.sub(r"\D", "", plain):
        return True
    name = profile.get("name") or ""
    values = [contact, name, *re.split(r"\s+", name), profile.get("village"), profile.get("block")]
    if anonymous:
        values.append(profile.get("district"))
    return any(value and _appears(value, plain) for value in values)
