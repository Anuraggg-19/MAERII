"""Automatic checks point out gaps, duplicates and differences."""
import pytest

from app.tekaim import checks, questions

FACTS = {"scientific_name": "Madhuca longifolia", "states": ["Odisha"]}
GOOD = {"plant_part": "Flowers", "drying": "Sample text about flowers"}


def run(answers, roles=("collector",), state="Odisha", level="problem", facts=FACTS):
    found = checks.own_checks(answers, questions.build(list(roles), 25), 25, state, facts)
    return [issue["text"] for issue in found if issue["level"] == level]


def test_good_account_has_no_problems():
    assert run(GOOD) == []


@pytest.mark.parametrize("change,word", [
    ({"plant_part": None}, "part of the plant"),
    ({"drying": None}, "at least one question"),
    ({"costs": [{"type": "Transport", "amount": 5}]}, "Complete cost 1"),
    ({"prices": [{"sold": "Flowers", "amount": 0, "basis": "per kg"}, {"amount": 5}]}, "Complete price 2"),
    ({"products": [{"method": "x"}]}, "product 1 a name"),
])
def test_problems_block(change, word):
    answers = {key: value for key, value in {**GOOD, **change}.items() if value is not None}
    problems = run(answers, roles=("collector", "artisan"))
    assert len(problems) == 1 and word in problems[0]


def test_notes_do_not_block():
    notes = " ".join(run({**GOOD, "drying": "Dry the seeds", "scientific_name": "Other name"}, state="Goa", level="note"))
    for expected in ("Collecting", "mention seeds", "does not list this material in Goa", "scientific name differs"):
        assert expected in notes
    clean = " ".join(run({**GOOD, "scientific_name": "madhuca LONGIFOLIA"}, level="note"))
    assert "scientific" not in clean and "seeds" not in clean
    assert "does not list" not in " ".join(run(GOOD, state="Goa", level="note", facts={**FACTS, "states": []}))


LONG = "one two three four five six seven eight nine ten"


def kinds(a, b, same_file=False):
    return [flag["kind"] for flag in checks.compare(a, b, same_file)]


def test_duplicates():
    assert kinds({"drying": LONG}, {"storage": LONG.upper() + "."}) == ["duplicate"]
    assert kinds({"drying": LONG}, {"drying": "completely other words for this sample answer right here now"}) == []
    assert kinds({"drying": "in shade"}, {"drying": "in shade"}) == []  # too short to judge
    assert kinds({}, {}, same_file=True) == ["duplicate"]


def test_differences():
    assert kinds({"season": ["March"]}, {"season": ["May"]}) == ["difference"]
    assert kinds({"season": ["March", "April"]}, {"season": ["April"]}) == []
    price = lambda amount, basis="per kg": {"prices": [{"sold": "Flowers", "amount": amount, "basis": basis}]}
    assert kinds(price(30), price(90)) == ["difference"]
    assert kinds(price(30), price(60)) == kinds(price(30), price(90, "per bag")) == kinds(price(0), price(90)) == []
