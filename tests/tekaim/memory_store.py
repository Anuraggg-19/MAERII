"""In-memory stand-in for Neo4jStore, for tests only."""
import copy

from app.tekaim.store import DuplicateProfile, DuplicateUser

MATERIALS = {6: "Mahua seed", 10: "Rangeeni Lac", 25: "Mahua Flowers (dried)"}
FACTS = {"scientific_name": "Madhuca longifolia", "states": ["Odisha", "Jharkhand"]}


class MemoryStore:
    """Same contract as Neo4jStore, so rules can be tested without a database."""

    def __init__(self):
        self.users, self.sessions, self.profiles, self.contributions = {}, {}, {}, {}
        self.media, self.events = {}, {}
        self.feedback = {}
        self.comparisons = {}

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

    def material_names(self, mfp_ids):
        return {i: MATERIALS[i] for i in mfp_ids if i in MATERIALS}

    def all_material_names(self):
        return dict(MATERIALS)

    def create_profile(self, profile, consent):
        owner = profile.get("owner_user_id")
        if owner and any(p.get("owner_user_id") == owner for p in self.profiles.values()):
            raise DuplicateProfile()
        if profile["profile_id"] in self.profiles:
            raise DuplicateProfile()
        self.profiles[profile["profile_id"]] = {**profile, "consents": [dict(consent)]}
        return self.get_profile(profile["profile_id"])

    def get_profile(self, profile_id):
        return copy.deepcopy(self.profiles.get(profile_id))

    def list_profiles(self, created_by=None):
        return [copy.deepcopy(p) for p in self.profiles.values() if created_by in (None, p["created_by"])]

    def delete_samples(self):
        gone = {key for key, p in self.profiles.items() if p.get("sample")}
        contributions = {key for key, c in self.contributions.items() if c["profile_id"] in gone}
        entries = {self.contributions[key].get("entry_id") or key for key in contributions}
        self.comparisons = {k: v for k, v in self.comparisons.items() if not entries & set(v["entry_ids"])}
        media_ids = [m["media_id"] for m in self.media.values() if m["contribution_id"] in contributions]
        self.profiles = {k: v for k, v in self.profiles.items() if k not in gone}
        self.contributions = {k: v for k, v in self.contributions.items() if k not in contributions}
        self.media = {k: v for k, v in self.media.items() if k not in media_ids}
        self.events = {k: v for k, v in self.events.items() if k not in contributions}
        self.feedback = {k: v for k, v in self.feedback.items() if v.get("contribution_id") not in contributions}
        return len(gone), media_ids

    def update_profile(self, profile_id, changes):
        self.profiles[profile_id].update(changes)
        return self.get_profile(profile_id)

    def add_consent(self, profile_id, consent, now):
        profile = self.profiles[profile_id]
        version = max(c["version"] for c in profile["consents"]) + 1
        profile["consents"].append({**consent, "version": version})
        profile["updated_at"] = now
        return self.get_profile(profile_id)

    def create_contribution(self, contribution):
        self.contributions[contribution["contribution_id"]] = copy.deepcopy(contribution)
        return self.get_contribution(contribution["contribution_id"])

    def get_contribution(self, contribution_id):
        return copy.deepcopy(self.contributions.get(contribution_id))

    def list_contributions(self, profile_id):
        found = [copy.deepcopy(c) for c in self.contributions.values() if c["profile_id"] == profile_id]
        return sorted(found, key=lambda c: c["updated_at"], reverse=True)

    def save_draft(self, contribution_id, revision, changes):
        current = self.contributions.get(contribution_id)
        if not current or current["revision"] != revision or current["status"] != "draft":
            return None
        current.update(copy.deepcopy(changes), revision=revision + 1)
        return self.get_contribution(contribution_id)

    def delete_draft(self, contribution_id):
        if self.contributions.get(contribution_id, {}).get("status") != "draft":
            return None
        del self.contributions[contribution_id]
        media_ids = [m["media_id"] for m in self.list_media(contribution_id)]
        for media_id in media_ids:
            del self.media[media_id]
        self.events.pop(contribution_id, None)
        return media_ids

    def _draft_media(self, media_id):
        media = self.media.get(media_id)
        return media if media and self.contributions[media["contribution_id"]]["status"] == "draft" else None

    def add_media(self, media, group, max_count):
        existing = self.list_media(media["contribution_id"])
        if sum(m["kind"] in group for m in existing) >= max_count or media["sha256"] in {m["sha256"] for m in existing}:
            return None
        self.media[media["media_id"]] = dict(media)
        return dict(media)

    def list_media(self, contribution_id):
        return [dict(m) for m in self.media.values() if m["contribution_id"] == contribution_id]

    def get_media(self, media_id):
        return copy.copy(self.media.get(media_id))

    def set_media_private(self, media_id, private):
        media = self._draft_media(media_id)
        if media:
            media["private"] = private
        return copy.copy(media)

    def delete_media(self, media_id):
        return bool(self._draft_media(media_id) and self.media.pop(media_id))

    def material_facts(self, mfp_id):
        return copy.deepcopy(FACTS)

    def transition(self, contribution_id, allowed, revision, changes, event):
        current = self.contributions.get(contribution_id)
        if not current or current["status"] not in allowed or current["revision"] != revision:
            return None
        current.update(changes)
        events = self.events.setdefault(contribution_id, [])
        events.append({**event, "number": len(events) + 1, "revision": revision})
        return self.get_contribution(contribution_id)

    def create_correction(self, contribution, media, event):
        parent = contribution["parent_id"]
        if self.contributions[parent]["status"] not in ("verified", "on_hold") or any(
            c.get("parent_id") == parent and c["status"] in ("draft", "submitted", "under_review")
            for c in self.contributions.values()
        ):
            return False
        self.create_contribution(contribution)
        self.media.update({m["media_id"]: dict(m) for m in media})
        self.events[contribution["contribution_id"]] = [{**event, "number": 1, "revision": contribution["revision"]}]
        return True

    def list_versions(self, entry_id):
        found = [copy.deepcopy(c) for c in self.contributions.values() if entry_id in (c["contribution_id"], c.get("entry_id"))]
        return sorted(found, key=lambda c: (c.get("version") or 1, c["created_at"]))

    def promote(self, contribution_id, parent_id, revision, changes, event, parent_event):
        parent = self.contributions[parent_id]
        if parent["status"] not in ("verified", "on_hold"):
            return None
        saved = self.transition(contribution_id, ["under_review"], revision, changes, event)
        if saved:
            self.transition(parent_id, [parent["status"]], parent["revision"], {
                "status": "superseded", "superseded_by": contribution_id, "updated_at": changes["updated_at"]}, parent_event)
        return saved

    def save_comparison(self, comparison, revision, event):
        old = self.comparisons.get(comparison["pair_id"], {"revision": 0, "events": []})
        if old["revision"] != revision:
            return False
        self.comparisons[comparison["pair_id"]] = {
            **old, **comparison, "revision": revision + 1, "events": [*old["events"], {**event, "number": revision + 1}]}
        return True

    def list_comparisons(self, mfp_id):
        return [copy.deepcopy(c) for c in self.comparisons.values() if c["mfp_id"] == mfp_id]

    def create_feedback(self, feedback, event):
        self.feedback[feedback["feedback_id"]] = dict(feedback)
        self.events[feedback["feedback_id"]] = [{**event, "number": 1}]
        return dict(feedback)

    def get_feedback(self, feedback_id):
        return copy.copy(self.feedback.get(feedback_id))

    def list_feedback(self, by_user_id=None):
        return [dict(f) for f in reversed(self.feedback.values()) if by_user_id in (None, f["by_user_id"])]

    def update_feedback(self, feedback_id, allowed, changes, event):
        current = self.feedback.get(feedback_id)
        if not current or current["status"] not in allowed:
            return None
        current.update(changes)
        self.events[feedback_id].append({**event, "number": len(self.events[feedback_id]) + 1})
        return dict(current)

    def feedback_events(self, feedback_id):
        return copy.deepcopy(self.events[feedback_id])

    def list_exclusions(self, mfp_id):
        return [dict(f) for f in self.feedback.values() if f["mfp_id"] == mfp_id and (
            (f["status"] == "resolved" and f["outcome"] == "excluded")
            or (f["kind"] == "privacy" and f.get("target_kind") == "published" and f["status"] in ("open", "in_review")))]

    def list_events(self, contribution_id):
        return copy.deepcopy(self.events.get(contribution_id, []))

    def list_submitted(self, mfp_id=None):
        return [copy.deepcopy(c) for c in self.contributions.values()
                if c["status"] != "draft" and mfp_id in (None, c["mfp_id"])]

    def contributions_sharing_files(self, contribution_id):
        mine = {m["sha256"] for m in self.list_media(contribution_id)}
        return list({m["contribution_id"] for m in self.media.values()
                     if m["sha256"] in mine and m["contribution_id"] != contribution_id})
