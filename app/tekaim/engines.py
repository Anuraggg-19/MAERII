"""Verified local knowledge for Overview, What to Make and Market Prices.

It is read at the moment a page is opened and is never mixed into MAERII's own results:

- saved and new results both show it, and neither is changed by it
- withdrawn, held or corrected knowledge disappears at once, with everything worked out from it
- no AI and no search service is involved, so nothing leaves MAERII

The permissions are exactly those of Ask, because both use `expert_sources`.
"""
from __future__ import annotations

from typing import Optional

from .compare import _basis, _tidy, needs_size, stems, words
from .evidence import TOPICS, expert_sources
from .profiles import NotFound

VIEWS = {
    "overview": ["about", "collection", "drying", "preservation", "other"],
    "making": ["products", "processing", "drying", "preservation"],
    "market": ["market", "about"],
}
# Market Prices separates what each observation is about: a price is not a cost, and neither is demand.
MARKET_GROUPS = {
    "prices": "Prices contributors get", "costs": "What it costs contributors", "buyers": "Who buys it",
    "demand": "What they notice about demand", "selling_difficulties": "What makes selling difficult",
    "season": "When it is collected",
}
PUBLIC = (
    "topic", "label", "text", "credit", "plant_part", "state", "contribution_id", "version", "passage_id", "sample",
    "recorded",
)


def _rupees(amount: float) -> str:
    return f"₹{round(amount, 2):,.2f}".removesuffix(".00")


def _money(source: dict) -> dict:
    """What is needed to read an amount correctly, and what is missing. Nothing is guessed."""
    row, basis = source["row"], source["row"].get("basis") or ""
    unit = _basis(basis)
    wanted = {"basis": "how much it is for"}
    if source["question"] == "prices":
        wanted.update(place="where it was sold", period="when")
    missing = [text for key, text in wanted.items() if not row.get(key)]
    if row.get("amount") is None:
        missing.insert(0, "the amount")
    unclear = needs_size(basis) or (source["question"] == "prices" and basis and not unit)
    # "per kg" needs no repeating, but "2 x 500 g" does, although it is 1 kg too.
    useful = unit and (unit[1] != 1 or any(c.isdigit() for c in basis))
    per = f"{_rupees(row['amount'] / unit[1])} per {unit[0]}" if useful and row.get("amount") is not None else None
    thing = row.get("sold") or row.get("type")
    price = _rupees(row["amount"]) if row.get("amount") is not None else "amount not stated"
    details = [thing + ": " + price if thing else price, basis, row.get("place"), row.get("period")]
    return {"text": ", ".join(filter(None, details)), "per_unit": per, "missing": missing,
            "clarify": "Please confirm the weight or pack size." if unclear else None}


def _findings(prices: list[dict]) -> list[dict]:
    """Compare prices only when the thing, unit, state, market, season and year are all stated and the same."""
    things: dict[tuple, list[dict]] = {}
    for source in prices:
        name = frozenset(stems(source["row"].get("sold") or ""))
        if name and source["row"].get("amount"):
            things.setdefault((name, source["plant_part"], source["sample"]), []).append(source)
    found = []
    for (_, _, sample), sources in things.items():
        if len({s["account"] for s in sources}) < 2:
            continue
        what = _tidy(sources[0]["row"]["sold"]).strip()
        same: dict[Optional[tuple], list[dict]] = {}
        for s in sources:
            row, unit = s["row"], _basis(s["row"].get("basis") or "")
            stated = unit and s["state"] and row.get("place") and row.get("period")
            key = (unit[0], s["state"], frozenset(words(row["place"])), frozenset(words(row["period"])), s["recorded"][:4]) if stated else None
            same.setdefault(key, []).append(s)
        compared = 0
        for key, group in same.items():
            count = len({s["account"] for s in group})
            if key is None or count < 2:
                continue
            compared += len(group)
            amounts = sorted(s["row"]["amount"] / _basis(s["row"]["basis"])[1] for s in group)
            low, high = _rupees(amounts[0]), _rupees(amounts[-1])
            found.append({"sample": sample, "text": (
                f"{count} accounts report {low if low == high else f'{low} to {high}'} per {key[0]} for {what}, "
                "for the same state, market and season."
            )})
        if compared < len(sources):
            found.append({"sample": sample, "text": (
                f"{'Some' if compared else 'The'} prices for {what} are not compared, because the state, market, season, "
                "year or unit differs or is not stated."
            )})
    return found


def local_evidence(store, mfp_id: int, view: str) -> dict:
    name = store.material_names([mfp_id]).get(mfp_id)
    if name is None:
        raise NotFound()
    topics = VIEWS[view]
    sources = expert_sources(store, mfp_id, topics, exclusions=store.list_exclusions(mfp_id), limited=False)
    if view == "market":
        titles, field = MARKET_GROUPS, "question"
    else:
        titles, field = {topic: TOPICS[topic] for topic in topics}, "topic"
    sources = [s for s in sources if s[field] in titles]

    groups = []
    for key, title in titles.items():
        items = [
            {**{f: s[f] for f in PUBLIC}, **(_money(s) if s["question"] in ("prices", "costs") else {}),
             **({"product": s["row"].get("name")} if s["question"] == "products" else {})}
            for s in sources if s[field] == key
        ]
        if items:
            accounts = {s["account"] for s in sources if s[field] == key}
            groups.append({"id": key, "title": title, "accounts": len(accounts), "items": items})
    accounts = {(s["account"], s["sample"]) for s in sources}
    samples = sum(sample for _, sample in accounts)
    present = {group["id"] for group in groups}
    return {
        "mfp_id": mfp_id, "material": name, "view": view, "groups": groups,
        "accounts": len(accounts) - samples, "sample_accounts": samples,
        "gaps": [title for key, title in titles.items() if key not in present],
        "findings": _findings([s for s in sources if s["question"] == "prices"]) if view == "market" else [],
    }
