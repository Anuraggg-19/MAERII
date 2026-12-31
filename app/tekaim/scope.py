"""Works out what a question is about before anything is searched, sent or shown.

It uses the material catalogue, so it needs no AI and costs nothing. When unsure
it asks the visitor, rather than guessing or showing unrelated knowledge.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import options

TOPIC_WORDS = {
    "collection": r"\b(?:collect|harvest|gather|pluck|pick(?!l)|season)|इकट्ठ|संग्रह|तोड़|गोळा|तोडणी",
    "drying": r"\b(?:dry|dried(?!\s+(?:\w+\s+){0,2}(?:flower|seed|lea[fv]|fruit|bark|root|pod|pulp))|sun\b|sunlight|shade)|सुखा|सूख|वाळव|सुकव",
    "preservation": r"\b(?:preserv|stor(?:e|ing|age)|shelf|ke(?:ep|pt)|moist|damp|spoil|rot(?:s|ten|ting)?\b|mou?ld|fung|insect|pests?\b|how long)|रख|भंडार|साठव|टिक",
    "processing": r"\b(?:process|clean|sort(?:s|ed|ing)?\b|wash|grind|pound|roast)|प्रसंस्करण|साफ|प्रक्रिया|स्वच्छ",
    "products": r"\b(?:products?\b|ma[dk]e from|recipe|uses\b|used (?:for|as)\b|pickle)|उत्पाद|उत्पादन",
    "market": r"\b(?:pric|cost|sell|sold|sale|buy|market|demand|income|earn|profit)|कीमत|बाज़ार|बाजार|भाव|किंमत|बेच|विक",
    "about": r"\b(?:about|what (?:is|are)|describe|explain|information|scientific|local names?|where)\b|क्या है|काय आहे|जानकारी|माहिती",
}
PART_WORDS = {
    "Flowers": r"(?:flowers?|blossoms?|petals?|phool|phul)$|फूल|फुल",
    "Seeds": r"(?:seeds?|kernels?|beej)$|बीज|बिया|बी$",
    "Fruit": r"(?:fruits?)$|फल$|फलों|फळ",
    "Leaves": r"(?:leaf|leaves)$|पत्त|पाने",
    "Bark": r"barks?$|छाल|साल$",
    "Roots": r"(?:roots?|tubers?)$|जड़|मुळ",
}
# Spellings the English catalogue does not contain.
ALIASES = {"mahua": ("mahuwa", "mohua", "महुआ", "महुवा", "मोहा")}
_GENERIC = set("""dry dried raw wild with without plant tree hill grade class de deseeded seeded exudate pulp pod berry un
reeling i ii shoot""".split())
_REFERENCE = {"it", "its", "this", "these", "they", "them", "material", "यह", "ये", "इसे", "इसके", "इसका", "हे", "ते", "याची", "याचे"}
_ORDINARY = set("""a an and are as at be been being best better between but by can could day days did different do does done
each every find for from full get give good had has have hour hours how i if in india indian into is just kg know known like local
long many me method methods month months more most much must my need no not of often on one or our out over people per place
practice practices properly quality quantity rupee rupees safe should show so some step steps take taken technique techniques
tell than that the their then there thing time times to together tool tools traditional traditionally tribal tribe tribes
type under use used using usually very village villages was way ways we week weeks well were what when where which while who why
will without work would year years you your after before during against also about reported report reports paid pay
forest produce community communities collector collectors artisan artisans expert experts contributor contributors household
explain describe information please
के का की को में से कैसे क्या है हैं कब कहाँ कहां कितना कितने कितनी कौन कौनसा और या पर लिए करते करें करना करे जाता जाते जाती होता होती
लोग आदिवासी समुदाय पारंपरिक तरीका तरीके विधि समय दिन महीने महीना बताओ बताइए मुझे हम इन इस उस
चे चा ची ला मध्ये कसे कसा कशी काय आहे आहेत केव्हा कुठे किती आणि व ही करतात करावे करायचे पद्धत पद्धती पारंपारिक दिवस सांगा""".split())


def tokens(text: str) -> list[str]:
    # \w alone would split Indian words at their vowel signs.
    return re.findall(r"[^\W_]+(?:[\u0900-\u0dff]+[^\W_]*)*|[\u0900-\u0dff]+", text.casefold())


def _stem(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def topics_in(text: str) -> list[str]:
    return [topic for topic, words in TOPIC_WORDS.items() if re.search(words, text, re.IGNORECASE)]


def state_in(text: str) -> Optional[str]:
    text = text.casefold()
    return next((s for s in options.STATES if re.search(rf"\b{re.escape(s.casefold())}\b", text)), None)


def _part(word: str) -> Optional[str]:
    return next((part for part, words in PART_WORDS.items() if re.match(words, word)), None)


def parts_in(text: str) -> set[str]:
    text = re.sub(r"with seeds|de-?\s?seeded", " ", text, flags=re.IGNORECASE)
    return {part for part in map(_part, tokens(text)) if part}


def identities(name: str) -> list[set[str]]:
    """The words that identify a material: "Mahua Flowers (dried)" gives [{"mahua"}]."""
    outer = re.sub(r"\(.*?\)", " ", name)
    found = []
    for choice in [*outer.split("/"), *re.findall(r"\((\w+)\)", name)]:
        words = {_stem(w) for w in tokens(choice) if not _part(w)} - _GENERIC
        if words and words not in found:
            found.append(words)
    return found or [{_stem(w) for w in tokens(outer)}]


def _named(name: str, text: str) -> str:
    """How clearly the text names a material: "full", "partly" or ""."""
    words = {_stem(w) for w in tokens(text)}
    for word, spellings in ALIASES.items():
        if any(w.startswith(spellings) for w in words):
            words.add(word)
    choices = identities(name)
    joined = "".join(tokens(re.sub(r"\(.*?\)", " ", name)))
    if any(choice <= words for choice in choices) or (len(joined) > 5 and joined in "".join(tokens(text))):
        return "full"
    return "partly" if any(choice & words for choice in choices) else ""


def fits(text: str, name: str, scientific_name: str) -> bool:
    """Whether a published excerpt is about this material and not another part of the same plant."""
    genus = (tokens(scientific_name) or [""])[0]
    if _named(name, text) != "full" and not (len(genus) > 4 and genus in tokens(text)):
        return False
    own, mentioned = parts_in(name), parts_in(text)
    return not own or not mentioned or bool(own & mentioned)


@dataclass
class Scope:
    topics: list[str] = field(default_factory=list)
    state: Optional[str] = None
    parts: set[str] = field(default_factory=set)
    notice: str = ""
    # Set when the question cannot be answered as asked: switch, part, outside or unclear.
    reason: str = ""
    message: str = ""
    suggestion: Optional[dict] = None


def _stop(reason: str, message: str, names: dict[int, str], mfp_id: Optional[int] = None) -> Scope:
    suggestion = {"mfp_id": mfp_id, "name": names[mfp_id]} if mfp_id is not None else None
    return Scope(reason=reason, message=message, suggestion=suggestion)


def resolve(question: str, mfp_id: int, names: dict[int, str]) -> Scope:
    name = names[mfp_id]
    named = _named(name, question)
    own_choices, own_parts, asked_parts = identities(name), parts_in(name), parts_in(question)

    if named != "full":
        others = [
            (i, max(len(c) for c in identities(other))) for i, other in names.items()
            if i != mfp_id and _named(other, question) == "full"
            and not any(c <= own for c in identities(other) for own in own_choices)
        ]
        if others:
            most = max(size for _, size in others)
            best = [i for i, size in others if size == most]
            match = next((i for i in best if parts_in(names[i]) & asked_parts), best[0])
            return _stop("switch", f"This question is about {names[match]}, but {name} is selected.", names, match)

    siblings = [
        i for i, other in names.items()
        if i != mfp_id and any(c in own_choices for c in identities(other)) and parts_in(other) & (asked_parts - own_parts)
    ]
    if own_parts and asked_parts and not own_parts & asked_parts:
        asked = " and ".join(sorted(asked_parts)).lower()
        if siblings:
            return _stop("switch", f"This question is about {asked}, but {name} is selected.", names, siblings[0])
        return _stop("part", f"This question is about {asked}, but this page covers only {name}. "
                             f"If you mean the {' or '.join(sorted(own_parts)).lower()}, say so in your question.", names)

    found = topics_in(question)
    clear = [t for t in found if t != "about"]
    words = {_stem(w) for w in tokens(question)}
    known = {_stem(w) for w in _ORDINARY | _REFERENCE} | {_stem(w) for s in options.STATES for w in tokens(s)}
    unknown = {
        w for w in words - known
        if not w.isdigit() and not _part(w) and not topics_in(w) and w not in set().union(*own_choices)
    }
    refers = bool(named) or bool(asked_parts & own_parts) or bool(set(tokens(question)) & _REFERENCE)
    if named or asked_parts & own_parts:
        understood = bool(clear) or ("about" in found and not unknown)
    else:
        understood = not unknown and (bool(clear) or ("about" in found and refers))
    if not understood:
        if not named and not clear and unknown:
            return _stop("outside", f"This does not seem to be about {name}. MAERII answers only questions about forest produce.", names)
        return _stop("unclear", f"Please name {name} in your question and say what you want to know: collecting, drying, "
                                "storing, processing, products or prices.", names)
    notice = f"This answer covers only {name}. For the other part you mentioned, open {names[siblings[0]]}." if siblings else ""
    return Scope(topics=clear or ["about"], state=state_in(question), parts=asked_parts, notice=notice)
