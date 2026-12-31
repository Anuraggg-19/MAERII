"""Questions are understood, redirected or declined before anything is spent or sent."""
import re
from pathlib import Path

import pytest

from app.tekaim.scope import fits, resolve
from tests.tekaim.memory_store import MATERIALS

CYPHER = Path(__file__).resolve().parents[2] / "scripts" / "neo4j_import.cypher"
CATALOGUE = {int(i): name for i, name in re.findall(
    r"CREATE \(:Material \{mfp_id: (\d+), name: '((?:[^'\\]|\\.)+)'", CYPHER.read_text(encoding="utf-8"))}
MENTORS = "What are the traditional methods used by tribal communities for collecting, drying and preserving Mahua flowers?"


@pytest.mark.parametrize("question,topics", [
    (MENTORS, ["collection", "drying", "preservation"]),
    ("What price do buyers pay for it?", ["market"]),
    ("Where are Mahua flowers sold and stored?", ["preservation", "market"]),
    ("How is moisture kept out after drying?", ["drying", "preservation"]),  # no material named, nothing unknown
    ("Tell me about it", ["about"]), ("What is Mahua?", ["about"]),
    ("महुआ के फूल कैसे सुखाते हैं?", ["drying"]), ("मोहाची फुले कशी वाळवतात?", ["drying"]),
])
def test_questions_about_the_selected_material(question, topics):
    scope = resolve(question, 25, CATALOGUE)
    assert (scope.reason, scope.topics) == ("", topics)


@pytest.mark.parametrize("selected,question,other", [
    (25, "How do I dry Mahua seeds?", 6), (25, "How do I dry the seeds?", 6), (6, "How are Mahua flowers dried?", 25),
    (25, "महुआ के बीज कैसे सुखाते हैं?", 6), (25, "How is Rangeeni Lac sold?", 10), (10, "How is Kusumi lac sold?", 11),
    (5, "How are Sal leaves stored?", 7),
])
def test_another_part_or_material_is_offered_not_answered(selected, question, other):
    scope = resolve(question, selected, CATALOGUE)
    assert scope.reason == "switch" and scope.suggestion == {"mfp_id": other, "name": CATALOGUE[other]}


@pytest.mark.parametrize("question,reason", [
    ("What is the railway timetable to Delhi?", "outside"), ("Who won the cricket match?", "outside"),
    ("रेल का समय क्या है?", "outside"),
    ("What time does the train to Mahua leave?", "unclear"), ("Write me a poem about Mahua flowers", "unclear"),
    ("What is the price of a railway ticket?", "unclear"), ("How do I dry my hair?", "unclear"), ("What is the time?", "unclear"),
    ("How are the leaves dried?", "part"),
])
def test_other_questions_are_not_answered(question, reason):
    scope = resolve(question, 25, CATALOGUE)
    assert scope.reason == reason and scope.message and scope.suggestion is None


def test_every_material_in_the_catalogue_can_be_asked_about():
    assert len(CATALOGUE) > 80
    for mfp_id, name in CATALOGUE.items():
        assert resolve(f"How is {name} dried and stored?", mfp_id, CATALOGUE).reason == "", name
        if mfp_id not in (6, 25):
            assert resolve(f"How is {name} dried and stored?", 25, CATALOGUE).reason == "switch", name


def test_a_question_about_two_parts_says_what_is_covered():
    scope = resolve("How do I dry Mahua flowers and seeds?", 25, MATERIALS)
    assert scope.reason == "" and "Mahua seed" in scope.notice


@pytest.mark.parametrize("text,expected", [
    ("Dried mahua flowers keep well", True), ("Madhuca longifolia corollas are dried", True), ("Mahua is a tree", True),
    ("Mahua seeds yield oil", False), ("Dried flowers keep well", False), ("Rose flowers are dried", False),
])
def test_published_excerpts_must_be_about_the_material_and_part(text, expected):
    assert fits(text, MATERIALS[25], "Madhuca longifolia") is expected
