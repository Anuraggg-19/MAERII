"""Shared fixtures. Every storage test runs on memory and, if configured, real Neo4j."""
import copy
import os
from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest

from app.tekaim import security
from app.tekaim.store import DuplicateUser, Neo4jStore

TEST_URI = os.getenv("TEKAIM_TEST_NEO4J_URI", "")


class MemoryStore:
    """Same contract as Neo4jStore, so rules can be tested without a database."""

    def __init__(self):
        self.users, self.sessions = {}, {}

    def create_user(self, user):
        if user["username"] in self.users:
            raise DuplicateUser(user["username"])
        self.users[user["username"]] = dict(user)
        return dict(user)

    def get_user(self, username):
        return copy.copy(self.users.get(username))

    def list_users(self):
        return [dict(self.users[name]) for name in sorted(self.users)]

    def update_user(self, username, changes):
        if username not in self.users:
            return None
        self.users[username].update(changes)
        self.sessions = {k: v for k, v in self.sessions.items() if v[0] != username}
        return dict(self.users[username])

    def begin_login(self, username, now, lock_seconds):
        user = self.users.get(username)
        if not user:
            return None
        failed = 0 if user.get("first_failed_at", 0) <= now - lock_seconds else user.get("failed_logins", 0)
        if failed == 0:
            user["first_failed_at"] = now
        user["failed_logins"] = failed + 1
        return dict(user)

    def create_session(self, username, token_hash, now, expires):
        self.users[username]["failed_logins"] = 0
        self.sessions = {k: v for k, v in self.sessions.items() if v[0] != username or v[1] > now}
        self.sessions[token_hash] = (username, expires)

    def session_user(self, token_hash, now):
        username, expires = self.sessions.get(token_hash, (None, 0))
        user = self.users.get(username)
        return dict(user) if user and user["active"] and expires > now else None

    def delete_session(self, token_hash):
        self.sessions.pop(token_hash, None)


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Same algorithm at a low cost; production strength only slows the tests."""
    monkeypatch.setattr(security, "_N", 2**4)


@pytest.fixture(scope="session")
def test_driver():
    # Safety: these tests erase data, so a remote address such as Aura is refused.
    if urlsplit(TEST_URI).hostname not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("TEKAIM_TEST_NEO4J_URI must point to a disposable database on this computer")
    from neo4j import GraphDatabase

    password = os.getenv("TEKAIM_TEST_NEO4J_PASSWORD", "test-only-pass")
    with GraphDatabase.driver(TEST_URI, auth=("neo4j", password)) as driver:
        driver.verify_connectivity()
        yield driver


@pytest.fixture(params=["memory", "neo4j"])
def store(request):
    if request.param == "memory":
        return MemoryStore()
    if not TEST_URI:
        pytest.skip("TEKAIM_TEST_NEO4J_URI not set")
    driver = request.getfixturevalue("test_driver")
    with driver.session() as db:
        db.run("MATCH (n) WHERE n:TekaimUser OR n:TekaimSession DETACH DELETE n").consume()

    @contextmanager
    def session():
        with driver.session() as db:
            yield db

    return Neo4jStore(session)
