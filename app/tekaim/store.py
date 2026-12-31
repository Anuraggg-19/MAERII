"""Neo4j persistence for TEKAIM accounts, sessions, profiles, consent and contributions.

Uses only Tekaim* labels; existing Material and IntelligenceRun data is untouched.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from neo4j.exceptions import ConstraintError

from app.neo4j_client import session as default_session


CONSTRAINTS = {
    "tekaim_username": ("TekaimUser", "username"),
    "tekaim_session": ("TekaimSession", "token_hash"),
    "tekaim_profile": ("TekaimProfile", "profile_id"),
    "tekaim_profile_owner": ("TekaimProfile", "owner_user_id"),
    "tekaim_consent": ("TekaimConsent", "consent_id"),
    "tekaim_contribution": ("TekaimContribution", "contribution_id"),
    "tekaim_media": ("TekaimMedia", "media_id"),
    "tekaim_event": ("TekaimEvent", "event_id"),
}


class DuplicateUser(Exception):
    pass


class DuplicateProfile(Exception):
    pass


class Neo4jStore:
    def __init__(self, session_factory: Callable = default_session):
        self._session = session_factory
        self._ready = False

    def _run(self, query: str, **params: Any) -> list[dict]:
        if not self._ready:
            with self._session() as db:
                for name, (label, key) in CONSTRAINTS.items():
                    db.run(
                        f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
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

    # ── Profiles and consent ────────────────────────────────────────────────

    def material_names(self, mfp_ids: list[int]) -> dict[int, str]:
        rows = self._run(
            "MATCH (m:Material) WHERE m.mfp_id IN $ids RETURN m.mfp_id AS id, m.name AS name", ids=mfp_ids
        )
        return {row["id"]: row["name"] for row in rows}

    def all_material_names(self) -> dict[int, str]:
        rows = self._run("MATCH (m:Material) WHERE m.name IS NOT NULL RETURN m.mfp_id AS id, m.name AS name ORDER BY id")
        return {row["id"]: row["name"] for row in rows}

    def _profiles(self, query: str, **params: Any) -> list[dict]:
        returned = " RETURN p {.*, consents: [(p)-[:HAS_CONSENT]->(c) | c {.*}]} AS profile"
        return [row["profile"] for row in self._run(query + returned + " ORDER BY p.created_at DESC", **params)]

    def create_profile(self, profile: dict, consent: dict) -> dict:
        try:
            self._run(
                """
                CREATE (p:TekaimProfile)-[:HAS_CONSENT]->(c:TekaimConsent)
                SET p = $profile, c = $consent
                """,
                profile=profile, consent=consent,
            )
        except ConstraintError:
            raise DuplicateProfile() from None
        return self.get_profile(profile["profile_id"])

    def get_profile(self, profile_id: str) -> Optional[dict]:
        rows = self._profiles("MATCH (p:TekaimProfile {profile_id: $profile_id})", profile_id=profile_id)
        return rows[0] if rows else None

    def list_profiles(self, created_by: Optional[str] = None) -> list[dict]:
        return self._profiles(
            "MATCH (p:TekaimProfile) WHERE $created_by IS NULL OR p.created_by = $created_by", created_by=created_by
        )

    def delete_samples(self) -> tuple[int, list[str]]:
        """Delete only profiles marked as samples, with everything under them. Returns their count and media IDs."""
        row = self._run(
            """
            OPTIONAL MATCH (p:TekaimProfile {sample: true})
            OPTIONAL MATCH (p)-[:HAS_CONSENT]->(s:TekaimConsent)
            OPTIONAL MATCH (p)-[:HAS_CONTRIBUTION]->(c:TekaimContribution)
            OPTIONAL MATCH (c)-[:HAS_MEDIA]->(m:TekaimMedia)
            OPTIONAL MATCH (c)-[:HAS_EVENT]->(e:TekaimEvent)
            WITH collect(DISTINCT p) AS profiles, collect(DISTINCT s) AS consents, collect(DISTINCT c) AS contributions,
                 collect(DISTINCT m) AS media, collect(DISTINCT m.media_id) AS media_ids, collect(DISTINCT e) AS events
            WITH size(profiles) AS count, media_ids, profiles + consents + contributions + media + events AS nodes
            FOREACH (n IN nodes | DETACH DELETE n)
            RETURN count, media_ids
            """
        )[0]
        return row["count"], row["media_ids"]

    def update_profile(self, profile_id: str, changes: dict) -> dict:
        self._run(
            "MATCH (p:TekaimProfile {profile_id: $profile_id}) SET p += $changes",
            profile_id=profile_id, changes=changes,
        )
        return self.get_profile(profile_id)

    def add_consent(self, profile_id: str, consent: dict, now: str) -> dict:
        """Append a new version. The first SET locks the profile, so versions never repeat."""
        self._run(
            """
            MATCH (p:TekaimProfile {profile_id: $profile_id})
            SET p.updated_at = $now
            WITH p
            OPTIONAL MATCH (p)-[:HAS_CONSENT]->(old:TekaimConsent)
            WITH p, coalesce(max(old.version), 0) + 1 AS version
            CREATE (p)-[:HAS_CONSENT]->(c:TekaimConsent)
            SET c = $consent, c.version = version
            """,
            profile_id=profile_id, consent=consent, now=now,
        )
        return self.get_profile(profile_id)

    # ── Contributions ───────────────────────────────────────────────────────

    def _contributions(self, query: str, **params: Any) -> list[dict]:
        rows = self._run(query + " RETURN c {.*} AS contribution ORDER BY c.updated_at DESC", **params)
        return [row["contribution"] for row in rows]

    def create_contribution(self, contribution: dict) -> dict:
        """ABOUT points to the material, so the website's material graph does not show it."""
        return self._contributions(
            """
            MATCH (p:TekaimProfile {profile_id: $contribution.profile_id})
            MATCH (m:Material {mfp_id: $contribution.mfp_id})
            CREATE (p)-[:HAS_CONTRIBUTION]->(c:TekaimContribution)-[:ABOUT]->(m)
            SET c = $contribution
            """,
            contribution=contribution,
        )[0]

    def get_contribution(self, contribution_id: str) -> Optional[dict]:
        rows = self._contributions("MATCH (c:TekaimContribution {contribution_id: $id})", id=contribution_id)
        return rows[0] if rows else None

    def list_contributions(self, profile_id: str) -> list[dict]:
        return self._contributions(
            "MATCH (:TekaimProfile {profile_id: $id})-[:HAS_CONTRIBUTION]->(c:TekaimContribution)", id=profile_id
        )

    def save_draft(self, contribution_id: str, revision: int, changes: dict) -> Optional[dict]:
        """Save only if nobody saved since `revision`.

        The first SET takes the write lock. It must not mention any property that is
        compared afterwards, or that value could be read before the lock is held.
        """
        rows = self._contributions(
            """
            MATCH (c:TekaimContribution {contribution_id: $id})
            SET c.write_lock = randomUUID()
            WITH c WHERE c.revision = $revision AND c.status = 'draft'
            SET c += $changes, c.revision = c.revision + 1
            """,
            id=contribution_id, revision=revision, changes=changes,
        )
        return rows[0] if rows else None

    def delete_draft(self, contribution_id: str) -> Optional[list[str]]:
        """Delete a draft with its media records and history. Returns the media IDs, or None if it is not a draft."""
        rows = self._run(
            """
            MATCH (c:TekaimContribution {contribution_id: $id})
            SET c.write_lock = randomUUID()
            WITH c WHERE c.status = 'draft'
            OPTIONAL MATCH (c)-[:HAS_MEDIA]->(m:TekaimMedia)
            WITH c, collect(m) AS media, collect(m.media_id) AS media_ids
            OPTIONAL MATCH (c)-[:HAS_EVENT]->(e:TekaimEvent)
            WITH c, media, media_ids, collect(e) AS events
            FOREACH (n IN media + events | DETACH DELETE n)
            DETACH DELETE c
            RETURN media_ids
            """,
            id=contribution_id,
        )
        return rows[0]["media_ids"] if rows else None

    # ── Media records (the files themselves are kept outside the database) ──

    def _media(self, query: str, **params: Any) -> list[dict]:
        rows = self._run(query + " RETURN m {.*} AS media ORDER BY m.created_at, m.media_id", **params)
        return [row["media"] for row in rows]

    def add_media(self, media: dict, group: list[str], max_count: int) -> Optional[dict]:
        """Add a record unless the draft is full or already has this file. The first SET locks the draft."""
        rows = self._media(
            """
            MATCH (c:TekaimContribution {contribution_id: $media.contribution_id})
            SET c.write_lock = randomUUID()
            WITH c
            WHERE c.status = 'draft'
              AND COUNT { (c)-[:HAS_MEDIA]->(x) WHERE x.kind IN $group } < $max_count
              AND NOT EXISTS { (c)-[:HAS_MEDIA]->(x) WHERE x.sha256 = $media.sha256 }
            CREATE (c)-[:HAS_MEDIA]->(m:TekaimMedia)
            SET m = $media
            """,
            media=media, group=group, max_count=max_count,
        )
        return rows[0] if rows else None

    def list_media(self, contribution_id: str) -> list[dict]:
        return self._media(
            "MATCH (:TekaimContribution {contribution_id: $id})-[:HAS_MEDIA]->(m:TekaimMedia)", id=contribution_id
        )

    def get_media(self, media_id: str) -> Optional[dict]:
        rows = self._media("MATCH (m:TekaimMedia {media_id: $id})", id=media_id)
        return rows[0] if rows else None

    def set_media_private(self, media_id: str, private: bool) -> Optional[dict]:
        rows = self._media(
            """
            MATCH (c:TekaimContribution)-[:HAS_MEDIA]->(m:TekaimMedia {media_id: $id})
            SET c.write_lock = randomUUID()
            WITH c, m WHERE c.status = 'draft'
            SET m.private = $private
            """,
            id=media_id, private=private,
        )
        return rows[0] if rows else None

    def delete_media(self, media_id: str) -> bool:
        return bool(self._run(
            """
            MATCH (c:TekaimContribution)-[:HAS_MEDIA]->(m:TekaimMedia {media_id: $id})
            SET c.write_lock = randomUUID()
            WITH c, m WHERE c.status = 'draft'
            DETACH DELETE m
            RETURN true AS deleted
            """,
            id=media_id,
        ))

    # ── Review ──────────────────────────────────────────────────────────────

    def material_facts(self, mfp_id: int) -> dict:
        rows = self._run(
            """
            MATCH (m:Material {mfp_id: $id})
            RETURN m.scientific_name AS scientific_name, [(m)-[:AVAILABLE_IN]->(s:State) | s.name] AS states
            """,
            id=mfp_id,
        )
        return rows[0] if rows else {"scientific_name": None, "states": []}

    def transition(
        self, contribution_id: str, allowed: list[str], revision: int, changes: dict, event: dict,
    ) -> Optional[dict]:
        """Change status and write the history entry together, or do neither."""
        rows = self._contributions(
            """
            MATCH (c:TekaimContribution {contribution_id: $id})
            SET c.write_lock = randomUUID()
            WITH c WHERE c.status IN $allowed AND c.revision = $revision
            OPTIONAL MATCH (c)-[:HAS_EVENT]->(old:TekaimEvent)
            WITH c, count(old) + 1 AS number
            CREATE (c)-[:HAS_EVENT]->(e:TekaimEvent)
            SET e = $event, e.number = number, e.revision = $revision, c += $changes
            """,
            id=contribution_id, allowed=allowed, revision=revision, changes=changes, event=event,
        )
        return rows[0] if rows else None

    def list_events(self, contribution_id: str) -> list[dict]:
        rows = self._run(
            """
            MATCH (:TekaimContribution {contribution_id: $id})-[:HAS_EVENT]->(e:TekaimEvent)
            RETURN e {.*} AS event ORDER BY e.number
            """,
            id=contribution_id,
        )
        return [row["event"] for row in rows]

    def list_submitted(self, mfp_id: Optional[int] = None) -> list[dict]:
        return self._contributions(
            """
            MATCH (c:TekaimContribution)
            WHERE c.status <> 'draft' AND ($mfp_id IS NULL OR c.mfp_id = $mfp_id)
            """,
            mfp_id=mfp_id,
        )

    def contributions_sharing_files(self, contribution_id: str) -> list[str]:
        rows = self._run(
            """
            MATCH (:TekaimContribution {contribution_id: $id})-[:HAS_MEDIA]->(m:TekaimMedia)
            MATCH (other:TekaimMedia {sha256: m.sha256}) WHERE other.contribution_id <> $id
            RETURN DISTINCT other.contribution_id AS id
            """,
            id=contribution_id,
        )
        return [row["id"] for row in rows]
