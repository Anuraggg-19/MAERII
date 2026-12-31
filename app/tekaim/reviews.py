"""Submitting knowledge and the human decision about it."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import checks, questions
from .contributions import Conflict, ContributionService
from .evidence import personal_passages
from .profiles import NotFound, ProfileError, _now, current_consent

MAX_NOTE = 2000
# action: (allowed from, new status, note required)
DECISIONS = {
    "start": (("submitted",), "under_review", False),
    "verify": (("under_review",), "verified", False),
    "return": (("under_review",), "draft", True),
    "reject": (("under_review",), "rejected", True),
}


class ReviewService(ContributionService):
    # ── Contributor side ────────────────────────────────────────────────────

    def _own_checks(self, contribution: dict, state: str, profile: dict) -> list[dict]:
        return checks.own_checks(
            json.loads(contribution["answers_json"]),
            questions.build(contribution["roles"], contribution["mfp_id"]),
            contribution["mfp_id"], state, self.store.material_facts(contribution["mfp_id"]),
        ) + [
            {"level": "note", "section": passage["section"], "text":
                f"“{passage['label']}” may contain a name, contact detail or exact place. MAERII will not use it in answers."}
            for passage in personal_passages(contribution, profile)
        ]

    def check(self, user: dict, contribution_id: str) -> list[dict]:
        contribution = self._owned(user, contribution_id)
        profile = self.store.get_profile(contribution["profile_id"])
        return self._own_checks(contribution, profile["state"], profile)

    def _event(self, user: dict, action: str, note: str = "") -> dict:
        return {
            "event_id": str(uuid.uuid4()), "action": action, "note": note,
            "by_user_id": user["user_id"], "by": user["username"], "by_role": user["role"], "at": _now(),
        }

    def submit(self, user: dict, contribution_id: str, revision: int, confirmed: bool) -> dict:
        contribution = self._owned(user, contribution_id)
        profile = self._consenting_profile(user, contribution["profile_id"])
        if contribution["status"] != "draft" or contribution["revision"] != revision:
            raise Conflict()
        if not confirmed:
            raise ProfileError("Confirm that the contributor has checked and agrees with these answers")
        problems = [i["text"] for i in self._own_checks(contribution, profile["state"], profile) if i["level"] == "problem"]
        if problems:
            raise ProfileError(" ".join(problems))
        now = _now()
        # The place is copied, so later profile edits cannot change what was reviewed.
        saved = self.store.transition(contribution_id, ["draft"], revision, {
            "status": "submitted", "submitted_at": now, "updated_at": now,
            "state": profile["state"], "district": profile["district"],
        }, self._event(user, "submit"))
        if not saved:
            raise Conflict()
        return self.get(user, contribution_id)

    def get(self, user: dict, contribution_id: str) -> dict:
        view = super().get(user, contribution_id)
        # Contributors see what was decided and why, but not which reviewer did it.
        view["events"] = [
            {"action": e["action"], "note": e["note"], "at": e["at"],
             "by": "Reviewer" if e["by_role"] == "reviewer" else e["by"]}
            for e in self.store.list_events(contribution_id)
        ]
        return view

    # ── Reviewer side ───────────────────────────────────────────────────────

    def _consenting(self) -> dict[str, dict]:
        """Profiles whose consent is in force; everything else stays out of review."""
        return {
            profile["profile_id"]: profile for profile in self.store.list_profiles()
            if current_consent(profile)["status"] == "given"
        }

    def _may_decide(self, user: dict, contribution: dict, profile: dict) -> bool:
        return user["user_id"] not in (contribution["created_by"], profile["created_by"])

    def _summary(self, user: dict, contribution: dict, profile: dict, names: dict) -> dict:
        shown = self.profiles._view(user, profile)
        return {
            **{key: contribution[key] for key in (
                "contribution_id", "mfp_id", "roles", "status", "revision", "submitted_at", "updated_at", "state", "district",
            )},
            "material": names.get(contribution["mfp_id"], f"Material {contribution['mfp_id']}"),
            "contributor": shown["name"], "sample": shown["sample"],
            "can_decide": self._may_decide(user, contribution, profile),
        }

    def queue(self, user: dict) -> list[dict]:
        profiles = self._consenting()
        items = [c for c in self.store.list_submitted() if c["profile_id"] in profiles]
        names = self.store.material_names(sorted({c["mfp_id"] for c in items}))
        return [self._summary(user, c, profiles[c["profile_id"]], names) for c in items]

    def _reviewable(self, contribution_id: str) -> tuple[dict, dict]:
        contribution = self.store.get_contribution(contribution_id)
        if not contribution or contribution["status"] == "draft":
            raise NotFound()
        profile = self.store.get_profile(contribution["profile_id"])
        if current_consent(profile)["status"] == "withdrawn":
            raise NotFound()
        return contribution, profile

    def review(self, user: dict, contribution_id: str) -> dict:
        contribution, profile = self._reviewable(contribution_id)
        answers = json.loads(contribution["answers_json"])
        profiles, related = self._consenting(), []
        same_file = set(self.store.contributions_sharing_files(contribution_id))
        for other in self.store.list_submitted(contribution["mfp_id"]):
            if other["contribution_id"] == contribution_id or other["profile_id"] not in profiles:
                continue
            related.append({
                **{key: other[key] for key in ("contribution_id", "status", "state", "district", "submitted_at")},
                "same_contributor": other["profile_id"] == contribution["profile_id"],
                "flags": checks.compare(
                    answers, json.loads(other["answers_json"]), other["contribution_id"] in same_file
                ),
            })
        related.sort(key=lambda item: not item["flags"])
        view = self._view(contribution)
        view.update(self._summary(user, contribution, profile, {contribution["mfp_id"]: view["material"]}))
        view.update(
            profile=self.profiles._view(user, profile), related=related,
            checks=self._own_checks(contribution, contribution["state"], profile),
            events=[
                {"action": e["action"], "note": e["note"], "at": e["at"],
                 "by": "The contributor" if e["by_role"] == "expert" else e["by"]}
                for e in self.store.list_events(contribution_id)
            ],
        )
        return view

    def decide(self, user: dict, contribution_id: str, action: str, revision: int, note: str) -> dict:
        allowed, status, needs_note = DECISIONS[action]
        contribution, profile = self._reviewable(contribution_id)
        if not self._may_decide(user, contribution, profile):
            raise ProfileError("You recorded this yourself, so another reviewer must decide")
        note = note.strip()
        if needs_note and not note:
            raise ProfileError("Write a reason, so the contributor knows what to do")
        if len(note) > MAX_NOTE:
            raise ProfileError(f"The note must be {MAX_NOTE} characters or fewer")
        now = _now()
        changes = {"status": status, "updated_at": now}
        if action == "verify":
            changes["verified_at"] = now
        if not self.store.transition(contribution_id, list(allowed), revision, changes, self._event(user, action, note)):
            raise Conflict()
        return {"status": status}

    def open_media(self, user: dict, media_id: str) -> tuple[dict, Path]:
        if user["role"] != "reviewer":
            return super().open_media(user, media_id)
        media = self.store.get_media(media_id)
        if not media:
            raise NotFound()
        self._reviewable(media["contribution_id"])
        path = self.files.path(media_id)
        if not path:
            raise NotFound()
        return media, path
