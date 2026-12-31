"""Shared fixtures. Every storage test runs on memory and, if configured, real Neo4j."""
import os
from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.server import app
from app.tekaim import security
from app.tekaim.accounts import AccountService
from app.tekaim.config import Settings
from app.tekaim.router import get_service
from app.tekaim.store import Neo4jStore
from tests.tekaim.memory_store import FACTS, MATERIALS, MemoryStore

LOGIN_PASSWORD = "forest-honey-1"
TEST_URI = os.getenv("TEKAIM_TEST_NEO4J_URI", "")


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Same algorithm at a low cost; production strength only slows the tests."""
    monkeypatch.setattr(security, "_N", 2**4)


@pytest.fixture(autouse=True)
def media_dir(monkeypatch, tmp_path):
    """Uploads in tests never reach the project's data folder."""
    monkeypatch.setenv("TEKAIM_MEDIA_DIR", str(tmp_path / "media"))
    return tmp_path / "media"


@pytest.fixture(scope="session")
def test_driver():
    # Safety: these tests erase data, so a remote address such as Aura is refused.
    if urlsplit(TEST_URI).hostname not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("TEKAIM_TEST_NEO4J_URI must point to a disposable database on this computer")
    from neo4j import GraphDatabase

    password = os.getenv("TEKAIM_TEST_NEO4J_PASSWORD", "test-only-pass")
    with GraphDatabase.driver(TEST_URI, auth=("neo4j", password)) as driver:
        driver.verify_connectivity()
        # A real catalogue has 87 or more materials; the tests create three.
        if driver.execute_query("MATCH (m:Material) RETURN count(m) AS n").records[0]["n"] > 10:
            pytest.fail("This database holds real materials. Use an empty, disposable one")
        yield driver


@pytest.fixture(params=["memory", "neo4j"])
def store(request):
    if request.param == "memory":
        return MemoryStore()
    if not TEST_URI:
        pytest.skip("TEKAIM_TEST_NEO4J_URI not set")
    driver = request.getfixturevalue("test_driver")
    with driver.session() as db:
        db.run("MATCH (n) DETACH DELETE n").consume()
        db.run(
            "UNWIND $rows AS row CREATE (:Material {mfp_id: row[0], name: row[1]})",
            rows=[list(row) for row in MATERIALS.items()],
        ).consume()
        db.run(
            "MATCH (m:Material) SET m.scientific_name = $name WITH m UNWIND $states AS state "
            "MERGE (s:State {name: state}) MERGE (m)-[:AVAILABLE_IN]->(s)",
            name=FACTS["scientific_name"], states=FACTS["states"],
        ).consume()

    @contextmanager
    def session():
        with driver.session() as db:
            yield db

    return Neo4jStore(session)


@pytest.fixture
def login(store):
    """Return a function that gives a logged-in browser for a username."""
    service = AccountService(store, Settings(enabled=True))
    app.dependency_overrides[get_service] = lambda: service
    for username, role in (
        ("expert", "expert"), ("expert2", "expert"), ("coord", "coordinator"),
        ("coord2", "coordinator"), ("reviewer", "reviewer"), ("reviewer2", "reviewer"), ("admin", "admin"),
    ):
        service.create_user(username, username, role, LOGIN_PASSWORD)

    def make(username):
        client = TestClient(app)
        assert client.post("/api/tekaim/login", json={"username": username, "password": LOGIN_PASSWORD}).status_code == 200
        return client

    yield make
    app.dependency_overrides.pop(get_service)


@pytest.fixture
def test_driver_if_real(store, request):
    if isinstance(store, MemoryStore):
        pytest.skip("Checks the real database")
    return request.getfixturevalue("test_driver")
