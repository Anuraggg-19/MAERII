"""Neo4j persistence for TEKAIM accounts and sessions.

Uses only Tekaim* labels; existing Material and IntelligenceRun data is untouched.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from neo4j.exceptions import ConstraintError

from app.neo4j_client import session as default_session


class DuplicateUser(Exception):
    pass


class Neo4jStore:
    def __init__(self, session_factory: Callable = default_session):
        self._session = session_factory
        self._ready = False

    def _run(self, query: str, **params: Any) -> list[dict]:
        if not self._ready:
            with self._session() as db:
                db.run(
                    "CREATE CONSTRAINT tekaim_username IF NOT EXISTS "
                    "FOR (u:TekaimUser) REQUIRE u.username IS UNIQUE"
                ).consume()
                db.run(
                    "CREATE CONSTRAINT tekaim_session IF NOT EXISTS "
                    "FOR (s:TekaimSession) REQUIRE s.token_hash IS UNIQUE"
                ).consume()
            self._ready = True
        with self._session() as db:
            return [dict(record) for record in db.run(query, **params)]

    def _one_user(self, query: str, **params: Any) -> Optional[dict]:
        rows = self._run(query, **params)
        return rows[0]["user"] if rows else None

    # ── Accounts ────────────────────────────────────────────────────────────

    def create_user(self, user: dict) -> dict:
        try:
            return self._one_user("CREATE (u:TekaimUser) SET u = $user RETURN u {.*} AS user", user=user)
        except ConstraintError:
            raise DuplicateUser(user["username"]) from None

    def get_user(self, username: str) -> Optional[dict]:
        return self._one_user(
            "MATCH (u:TekaimUser {username: $username}) RETURN u {.*} AS user", username=username
        )

    def list_users(self) -> list[dict]:
        rows = self._run("MATCH (u:TekaimUser) RETURN u {.*} AS user ORDER BY u.username")
        return [row["user"] for row in rows]

    def update_user(self, username: str, changes: dict) -> Optional[dict]:
        """Apply changes and end every session, so old access stops immediately."""
        return self._one_user(
            """
            MATCH (u:TekaimUser {username: $username})
            SET u += $changes
            WITH u
            OPTIONAL MATCH (u)-[:HAS_SESSION]->(s:TekaimSession)
            DETACH DELETE s
            WITH DISTINCT u
            RETURN u {.*} AS user
            """,
            username=username, changes=changes,
        )

    # ── Login attempts ──────────────────────────────────────────────────────

    def begin_login(self, username: str, now: float, lock_seconds: int) -> Optional[dict]:
        """Count the attempt before checking the password.

        The first SET takes the node's write lock, so parallel guesses cannot
        slip past the limit. Returns the user including the new attempt count.
        """
        return self._one_user(
            """
            MATCH (u:TekaimUser {username: $username})
            SET u.login_lock = $now
            WITH u, CASE WHEN coalesce(u.first_failed_at, 0) <= $now - $window
                         THEN 0 ELSE coalesce(u.failed_logins, 0) END AS failed
            SET u.failed_logins = failed + 1,
                u.first_failed_at = CASE WHEN failed = 0 THEN $now ELSE u.first_failed_at END
            RETURN u {.*} AS user
            """,
            username=username, now=now, window=lock_seconds,
        )

    # ── Sessions ────────────────────────────────────────────────────────────

    def create_session(self, username: str, token_hash: str, now: float, expires: float) -> None:
        """Start a session, clear failed attempts and drop this user's expired sessions."""
        self._run(
            """
            MATCH (u:TekaimUser {username: $username})
            SET u.failed_logins = 0
            CREATE (u)-[:HAS_SESSION]->(:TekaimSession {token_hash: $token_hash, expires: $expires})
            WITH u
            MATCH (u)-[:HAS_SESSION]->(old:TekaimSession) WHERE old.expires <= $now
            DETACH DELETE old
            """,
            username=username, token_hash=token_hash, now=now, expires=expires,
        )

    def session_user(self, token_hash: str, now: float) -> Optional[dict]:
        return self._one_user(
            """
            MATCH (u:TekaimUser {active: true})-[:HAS_SESSION]->(s:TekaimSession {token_hash: $token_hash})
            WHERE s.expires > $now
            RETURN u {.*} AS user
            """,
            token_hash=token_hash, now=now,
        )

    def delete_session(self, token_hash: str) -> None:
        self._run("MATCH (s:TekaimSession {token_hash: $token_hash}) DETACH DELETE s", token_hash=token_hash)
