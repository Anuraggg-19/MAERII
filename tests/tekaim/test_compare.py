"""Accounts are compared like with like, and nothing is guessed."""
import pytest

from app.tekaim.compare import compare, has_local_unit

ODISHA, KERALA = {"state": "Odisha"}, {"state": "Kerala"}


def kinds(a, b, same_file=False, where=(ODISHA, ODISHA)):
    return [f["kind"] for f in compare({"plant_part": "Flowers", **a}, {"plant_part": "Flowers", **b}, same_file, where)]


def drying(a, b, **options):
    return kinds({"drying": a}, {"drying": b}, **options)


SUN4 = "Spread on a mat in sunlight for four days"


@pytest.mark.parametrize("other,expected", [
    ("Sun-dry on a mat for 96 hours", ["duplicate"]),                       # a paraphrase in other units
    ("चटाई पर धूप में 4 दिन सुखाएं", ["duplicate"]),
    ("Dry on a mat in the sun for 3 to 5 days", ["duplicate"]),             # a range that includes it
    ("Six days on a tray under a roof", ["conditions"]),                    # two valid practices
    ("Dry on a tray in the sun for 6 days", ["conditions"]),
    ("Dry on a mat in the sun for 6 days", ["contradiction"]),
    ("Keep it drying for 6 days", ["context"]),                             # sun or shade is not said
    ("Dry on a mat in the sun for 1 month", ["context"]),                   # a month has no fixed length
    ("In the sun for 2 days, then on a mat for 3 days", ["context"]),       # which time belongs to what?
    ("Do not dry in the sun", ["contradiction"]),
    ("Keep away from sunlight, dry in the shade for 4 days", ["contradiction"]),
    ("In the sun on a mat for 4 days, and turn every 2 hours", ["duplicate"]),
    ("Dry in the shade", ["conditions"]),
    ("Turn them by hand", []),
])
def test_drying(other, expected):
    assert drying(SUN4, other) == expected
    assert drying(other, SUN4) == expected  # the order does not matter


def test_a_different_place_can_explain_a_difference():
    assert drying(SUN4, "Dry on a mat in the sun for 6 days", where=(ODISHA, KERALA)) == ["conditions"]
    assert kinds({"season": ["March"]}, {"season": ["May"]}) == ["contradiction"]
    assert kinds({"season": ["March"]}, {"season": ["May"]}, where=(ODISHA, KERALA)) == ["conditions"]
    assert kinds({"season": ["March", "April"]}, {"season": ["April"]}) == []


def test_original_words_and_the_reason_are_shown():
    found = compare({"drying": SUN4}, {"drying": "Six days on a tray under a roof"})[0]
    assert (found["here"], found["there"]) == (SUN4, "Six days on a tray under a roof")
    assert found["section"] == "processing" and found["label"] == "How do you dry it?"
    for part in ("four days", "six days", "in the sun", "in the shade", "a mat", "a tray"):
        assert part in found["text"]


def test_different_plant_parts_are_not_compared():
    flowers, seeds = {"plant_part": "Flowers", "drying": SUN4}, {"plant_part": "Seeds", "drying": SUN4}
    assert compare(flowers, seeds) == []
    assert [f["label"] for f in compare(flowers, seeds, same_file=True)] == ["Photos and files"]


LONG = "one two three four five six seven eight nine ten"


def test_repeats():
    assert kinds({"cleaning": LONG}, {"defects": [{"problem": LONG.upper() + "."}]}) == ["duplicate"]
    assert kinds({"cleaning": "Remove leaves and small stones"}, {"cleaning": "Removing leaves, small stones"}) == ["duplicate"]
    assert kinds({"cleaning": "By hand"}, {"cleaning": "By hand"}) == []  # too short to judge
    assert kinds({}, {}, same_file=True) == ["duplicate"]
    method = lambda text: {"techniques": [{"method": text}]}
    assert kinds(method("Pick fallen flowers from swept ground"), method("Picked fallen flowers from the swept ground")) == ["duplicate"]
    assert kinds(method("Pick fallen flowers from swept ground"), method("Tie a net below every tree")) == []


def price(amount, basis="per kg", **more):
    return {"prices": [{"sold": "Dried flowers", "amount": amount, "basis": basis, **more}]}


@pytest.mark.parametrize("a,b,expected", [
    (price(30), price(3000, "per quintal"), []),                     # the same price
    (price(30), price(60), []),
    (price(0), price(90), []),
    (price(30), price(90), ["context"]),                             # when and where?
    (price(30), price(200, "per basket"), ["context"]),
    (price(30), price(30, "per basket"), ["context"]),
    (price(30, "per basket"), price(40, "per basket"), []),
    (price(30, "per basket"), price(120, "per basket"), ["context"]),
    (price(30), price(150, "one basket of 5 kg"), []),               # the weight is stated
    (price(30), price(90, "per litre"), ["context"]),
    (price(30, place="Local market", period="April"), price(90, place="Local market", period="April"), ["contradiction"]),
    (price(30, place="Local market", period="April"), price(90, place="Local market", period="August"), ["conditions"]),
    (price(30), {"prices": [{"sold": "Oil", "amount": 900, "basis": "per kg"}]}, []),
])
def test_prices(a, b, expected):
    assert kinds(a, b) == expected and kinds(b, a) == expected


def test_costs_are_never_called_a_contradiction():
    cost = lambda amount: {"costs": [{"type": "Transport", "amount": amount, "basis": "per trip"}]}
    assert kinds(cost(10), cost(100)) == ["context"]
    assert kinds(cost(10), cost(20)) == []


def product(**fields):
    return {"products": [{"name": "Mahua laddu", **fields}]}


@pytest.mark.parametrize("a,b,expected", [
    (product(batch="5 kg", output="4 kg"), product(batch="5 kg", output="4000 g"), []),
    (product(batch="5 kg", output="4 kg"), product(batch="5 kg", output="20 packets"), ["context"]),
    (product(batch="5 kg", output="4 kg"), product(batch="5 kg", output="2 kg"), ["contradiction"]),
    (product(batch="5 kg", output="4 kg"), product(batch="10 kg", output="8 kg"), ["context"]),
    (product(output="4 kg"), product(output="8 kg"), ["context"]),
    (product(batch="5 kg", time="2 hours"), product(batch="5 kg", time="120 minutes"), []),
    (product(batch="5 kg", output="4 kg"), {"products": [{"name": "Mahua oil", "batch": "5 kg", "output": "1 litre"}]}, []),
])
def test_products(a, b, expected):
    assert kinds(a, b) == expected and kinds(b, a) == expected


def test_units_without_a_fixed_size():
    assert has_local_unit("per basket") and has_local_unit("2 bags") and has_local_unit("एक टोकरी")
    assert not has_local_unit("per kg") and not has_local_unit("per basket of 5 kg")
