"""Submitting knowledge and the human decision about it."""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Optional

from . import checks, questions, versions
from .compare import compare
from .contributions import Conflict, ContributionService
from .evidence import personal_passages
from .profiles import NotFound, ProfileError, _now, current_consent

MAX_NOTE, MAX_REASON = 2000, 500
# action: (allowed from, new status, note required)
DECISIONS = {
    "start": (("submitted",), "under_review", False),
    "verify": (("under_review",), "verified", False),
    "return": (("under_review",), "draft", True),
    "reject": (("under_review",), "rejected", True),
    # A safety stop for approved knowledge, for example while a concern is checked.
    "hold": (("verified",), "on_hold", True),
    "release": (("on_hold",), "verified", True),
}

# What a reviewer can record about two accounts. None of these changes or deletes either one.
COMPARISONS = ("distinct", "duplicate", "unresolved")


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

    # ── Corrections ─────────────────────────────────────────────────────────

    def correct(self, user: dict, contribution_id: str, reason: str) -> dict:
        """Start a new version as a draft. The approved version stays in use until the new one is approved."""
        old = self._owned(user, contribution_id)
        self._consenting_profile(user, old["profile_id"])
        reason = reason.strip()
        if not 5 <= len(reason) <= MAX_REASON:
            raise ProfileError(f"Say what should be corrected, in 5 to {MAX_REASON} characters")
        entry = versions.entry_id(old)
        known = self.store.list_versions(entry)
        if old["status"] not in versions.CURRENT:
            raise ProfileError("Only the current approved version can be corrected")
        if any(c["status"] in versions.OPEN for c in known):
            raise ProfileError("A correction of this account is already in progress")
        now, new_id = _now(), str(uuid.uuid4())
        media = []
        try:
            for item in self.store.list_media(contribution_id):
                # Each version keeps its own files, so changing one never affects another.
                path = self.files.path(item["media_id"])
                if not path:
                    raise ProfileError("A file of this account is missing, so it cannot be corrected here")
                copy, media_id = self.files.temporary(), str(uuid.uuid4())
                try:
                    shutil.copyfile(path, copy)
                    self.files.keep(copy, media_id)
                finally:
                    copy.unlink(missing_ok=True)
                media.append({**item, "media_id": media_id, "contribution_id": new_id})
            created = self.store.create_correction({
                **{key: old[key] for key in ("profile_id", "mfp_id", "roles", "answers_json", "restricted_sections")},
                "contribution_id": new_id, "entry_id": entry, "parent_id": contribution_id,
                "version": max(map(versions.number, known)) + 1, "correction_reason": reason,
                "status": "draft", "revision": 1, "questionnaire_version": questions.QUESTIONNAIRE_VERSION,
                "created_by": user["user_id"], "created_at": now, "updated_at": now,
            }, media, self._event(user, "correct", reason))
            if not created:
                raise Conflict()
        except BaseException:
            for item in media:
                self._delete_file(item["media_id"])
            raise
        return self.get(user, new_id)

    def _changes(self, contribution: dict, place: dict) -> Optional[list[dict]]:
        """Before and after, or None for a first version."""
        if not contribution.get("parent_id"):
            return None
        old = self.store.get_contribution(contribution["parent_id"])
        return versions.changes(
            old, contribution, self.store.list_media(old["contribution_id"]),
            self.store.list_media(contribution["contribution_id"]), place,
        )

    def _versions(self, contribution: dict) -> list[dict]:
        return [
            {**{key: c.get(key) for key in ("contribution_id", "status", "correction_reason", "submitted_at", "verified_at")},
             "version": versions.number(c)}
            for c in self.store.list_versions(versions.entry_id(contribution))
        ]

    def check(self, user: dict, contribution_id: str) -> list[dict]:
        contribution = self._owned(user, contribution_id)
        profile = self.store.get_profile(contribution["profile_id"])
        return self._own_checks(contribution, profile["state"], profile)

    def draft_changes(self, user: dict, contribution_id: str) -> Optional[list[dict]]:
        contribution = self._owned(user, contribution_id)
        return self._changes(contribution, self.store.get_profile(contribution["profile_id"]))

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
        if self._changes(contribution, profile) == []:
            raise ProfileError("Nothing has been changed yet, so there is nothing to review")
        now = _now()
        # The place is copied, so later profile edits cannot change what was reviewed.
        saved = self.store.transition(contribution_id, ["draft"], revision, {
            "status": "submitted", "submitted_at": now, "updated_at": now,
            "state": profile["state"], "district": profile["district"],
            "consent_id": current_consent(profile)["consent_id"],
        }, {
            **self._event(user, "submit"),
            # Exactly what was submitted, kept even if it is returned and edited again.
            "snapshot_json": json.dumps({
                **{key: contribution[key] for key in ("answers_json", "restricted_sections", "roles", "questionnaire_version")},
                "media_ids": [item["media_id"] for item in self.store.list_media(contribution_id)],
            }, ensure_ascii=False),
        })
        if not saved:
            raise Conflict()
        return self.get(user, contribution_id)

    def get(self, user: dict, contribution_id: str) -> dict:
        view = super().get(user, contribution_id)
        # Contributors see what was decided and why, but not which reviewer did it.
        view["events"] = [
            {"action": e["action"], "note": e["note"], "at": e["at"],
             "by": {"reviewer": "Reviewer", "reporter": "MAERII team"}.get(e["by_role"], e["by"])}
            for e in self.store.list_events(contribution_id)
        ]
        view["versions"] = self._versions(view)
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
            "version": versions.number(contribution),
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
        decided = {tuple(c["entry_ids"]): c for c in self.store.list_comparisons(contribution["mfp_id"])}
        for other in self.store.list_submitted(contribution["mfp_id"]):
            if other["profile_id"] not in profiles or other["status"] == "superseded" \
                    or versions.entry_id(other) == versions.entry_id(contribution):
                continue
            related.append({
                **{key: other[key] for key in ("contribution_id", "status", "state", "district", "submitted_at")},
                "same_contributor": other["profile_id"] == contribution["profile_id"],
                "version": versions.number(other),
                "can_compare": self._may_decide(user, contribution, profile)
                    and self._may_decide(user, other, profiles[other["profile_id"]]),
                "flags": compare(
                    answers, json.loads(other["answers_json"]), other["contribution_id"] in same_file, (contribution, other),
                ),
                **self._comparison(contribution, other, decided),
            })
        # Accounts that still need a decision come first.
        related.sort(key=lambda item: (not item["flags"], bool(item["decision"] and item["decision"]["current"])))
        view = self._view(contribution)
        view.update(self._summary(user, contribution, profile, {contribution["mfp_id"]: view["material"]}))
        view.update(
            profile=self.profiles._view(user, profile), related=related,
            checks=self._own_checks(contribution, contribution["state"], profile),
            events=[
                {"action": e["action"], "note": e["note"], "at": e["at"],
                 "by": {"expert": "The contributor", "reporter": "Someone who reported it"}.get(e["by_role"], e["by"])}
                for e in self.store.list_events(contribution_id)
            ],
            changes=self._changes(contribution, contribution), versions=self._versions(contribution),
        )
        return view

    @staticmethod
    def _comparison(contribution: dict, other: dict, decided: dict) -> dict:
        entries, basis = versions.pair(contribution, other)
        saved = decided.get(tuple(entries))
        return {
            "basis": basis, "comparison_revision": saved["revision"] if saved else 0,
            "decision": saved and {
                "decision": saved["decision"],
                # A decision about earlier text is kept, but has to be made again.
                "current": saved["basis"] == basis,
                "events": [{key: e[key] for key in ("action", "note", "at", "by")} for e in saved["events"]],
            },
        }

    def compare_with(self, user: dict, contribution_id: str, other_id: str, decision: str, note: str, basis: str, revision: int) -> None:
        """Record how two accounts relate. Both stay exactly as they are."""
        note = note.strip()
        (one, profile), (two, other_profile) = self._reviewable(contribution_id), self._reviewable(other_id)
        entries, current = versions.pair(one, two)
        if one["mfp_id"] != two["mfp_id"] or entries[0] == entries[1]:
            raise NotFound()
        if not (self._may_decide(user, one, profile) and self._may_decide(user, two, other_profile)):
            raise ProfileError("You recorded one of these yourself, so another reviewer must decide")
        if decision not in COMPARISONS:
            raise ProfileError("Choose how the two accounts relate")
        if not note or len(note) > MAX_NOTE:
            raise ProfileError(f"Write a short reason, up to {MAX_NOTE} characters")
        if basis != current or "superseded" in (one["status"], two["status"]):
            raise Conflict()
        event = {**self._event(user, decision, note), "basis": basis}
        if not self.store.save_comparison({
            "pair_id": "|".join(entries), "entry_ids": entries, "mfp_id": one["mfp_id"],
            "decision": decision, "basis": basis, "updated_at": event["at"],
        }, revision, event):
            raise Conflict()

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
        event = self._event(user, action, note)
        if action == "verify" and contribution.get("parent_id"):
            saved = self.store.promote(
                contribution_id, contribution["parent_id"], revision, changes, event,
                self._event(user, "supersede", f"Replaced by version {versions.number(contribution)}"),
            )
        else:
            saved = self.store.transition(contribution_id, list(allowed), revision, changes, event)
        if not saved:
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
