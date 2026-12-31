"""The live check reports problems correctly and cannot write."""
import json

import pytest
from neo4j import READ_ACCESS
from neo4j.exceptions import Neo4jError

from scripts.check_live import check_data_file, check_database
from tests.tekaim.conftest import TEST_URI


def test_data_file_is_compared_with_the_database(tmp_path):
    path = tmp_path / "enriched_mfp_data.json"
    assert check_data_file(path, {25: "Mahua"})[0][0] == "FAIL"
    path.write_text("not json")
    assert check_data_file(path, {25: "Mahua"})[0][0] == "FAIL"
    path.write_text(json.dumps([{"mfp_id": 25, "name": "Mahua"}]))
    assert [level for level, _ in check_data_file(path, {25: "Mahua"})] == ["OK", "OK"]
    assert [level for level, _ in check_data_file(path, {25: "Lac", 6: "Seed"})] == ["FAIL", "WARN"]


@pytest.mark.skipif(not TEST_URI, reason="TEKAIM_TEST_NEO4J_URI not set")
def test_database_check_is_read_only_and_finds_problems(test_driver):
    with test_driver.session() as db:
        db.run("MATCH (n) DETACH DELETE n").consume()
        db.run("""
            CREATE (:Material {mfp_id: 6, name: 'Mahua seed', strength: 'High'}),
                   (:Material {mfp_id: 25, name: 'Mahua Flowers (dried)'}),
                   (:IntelligenceRun {task: 'marketing', payload_json: '{"enhancement": {"a": 1}}'}),
                   (:IntelligenceRun {task: 'marketing', payload_json: '{"product_name": "x"}'}),
                   (:IntelligenceRun {task: 'market', payload_json: 'broken'})
        """).consume()
    with test_driver.session(default_access_mode=READ_ACCESS) as db:
        lines = check_database(db)
        with pytest.raises(Neo4jError):
            db.run("CREATE (:ShouldNotExist)").consume()
    assert ("OK", "2 materials found") in lines
    assert ("WARN", "strength is filled for 1 of 2 materials") in lines
    assert ("FAIL", "1 saved results cannot be read") in lines
    assert any(level == "WARN" and message.startswith("1 empty blueprints") for level, message in lines)
    assert not any(level == "FAIL" and "Mahua" in message for level, message in lines)
