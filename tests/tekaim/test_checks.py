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


def test_a_unit_without_a_fixed_size_is_questioned():
    basis = lambda text: " ".join(run({**GOOD, "prices": [{"sold": "Flowers", "amount": 5, "basis": text}]}, level="note"))
    assert "add the weight" in basis("per basket") and "add the weight" not in basis("per basket of 5 kg")
