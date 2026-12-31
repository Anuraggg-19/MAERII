"""Reports about answers, and what was done about them.

A report never changes or publishes knowledge by itself. It can stop a use, ask a
contributor for a correction, or show that new knowledge is needed.
"""
from __future__ import annotations

import uuid
from typing import Optional
from urllib.parse import urlsplit

from . import versions
from .accounts import AccountError
from .contributions import Conflict
from .evidence import TOPICS, may_use, usable_passages
from .privacy import has_contact
from .profiles import NotFound, _now, current_consent

STATEMENT_KINDS = ("interpretation", "attribution", "outdated", "privacy")
GENERAL_KINDS = ("missing", "experience")
MAX_COMMENT, MAX_OPEN = 1000, 50
# What a reviewer may do, by what the report is about.
OUTCOMES = {"expert": ("excluded", "correction", "held"), "published": ("excluded",), None: ("new_account",)}
ACTIONS = {  # action: (allowed from, new status)
    "start": (("open",), "in_review"),
    "resolve": (("in_review",), "resolved"),
    "dismiss": (("in_review",), "dismissed"),
    "reopen": (("resolved", "dismissed"), "in_review"),
}
HOLD_NOTE = "A privacy concern was reported. This account is not used until a reviewer has checked it."


def _event(user: dict, action: str, note: str = "", role: Optional[str] = None) -> dict:
    return {
        "event_id": str(uuid.uuid4()), "action": action, "note": note, "by_user_id": user["user_id"],
        "by": user["username"], "by_role": role or user["role"], "at": _now(),
    }


class FeedbackService:
    def __init__(self, store):
        self.store = store

    # ── Reporting ───────────────────────────────────────────────────────────

    def _target(self, mfp_id: int, topic: str, target: dict) -> dict:
        """Keep only a reference to the evidence, never a copy of the contributor's words."""
        if target.get("kind") == "published":
            link, title = str(target.get("link") or ""), str(target.get("title") or "")
            if urlsplit(link).scheme not in ("http", "https") or len(link) > 2000:
                raise AccountError("This source cannot be reported")
            return {"target_kind": "published", "link": link, "title": title[:300]}
        contribution = self.store.get_contribution(str(target.get("contribution_id") or ""))
        profile = contribution and self.store.get_profile(contribution["profile_id"])
        if not contribution or contribution["mfp_id"] != mfp_id or not may_use(contribution, profile) or not any(
            p["label"] == target.get("label") and p["topic"] == topic for p in usable_passages(contribution, profile)
        ):
            raise AccountError("This account is no longer used in answers. Ask again to see the latest answer")
        return {
            "target_kind": "expert", "contribution_id": contribution["contribution_id"],
            "version": versions.number(contribution), "label": target["label"],
        }

    def report(self, user: dict, data: dict) -> dict:
        kind, topic, comment = data["kind"], data["topic"], data["comment"].strip()
        if data["mfp_id"] not in self.store.material_names([data["mfp_id"]]):
            raise NotFound()
        if topic not in TOPICS:
            raise AccountError("Choose a valid topic")
        if (kind in STATEMENT_KINDS) != bool(data.get("target")):
            raise AccountError("Choose what is wrong with this statement")
        if not 5 <= len(comment) <= MAX_COMMENT:
            raise AccountError(f"Describe the issue in 5 to {MAX_COMMENT} characters")
        if has_contact(comment):
            raise AccountError("Please leave out phone numbers, email addresses and links")
        mine = [f for f in self.store.list_feedback(user["user_id"]) if f["status"] in ("open", "in_review")]
        if len(mine) >= MAX_OPEN:
            raise AccountError("You have many open reports. Please wait until some are answered")
        target = self._target(data["mfp_id"], topic, data["target"]) if data.get("target") else {}
        now = _now()
        event = _event(user, "report")
        feedback = self.store.create_feedback({
            "feedback_id": str(uuid.uuid4()), "kind": kind, "comment": comment, "mfp_id": data["mfp_id"], "topic": topic,
            **target, "chosen_by_ai": bool(data.get("chosen_by_ai")), "status": "open",
            "by_user_id": user["user_id"], "by_role": user["role"], "created_at": now, "updated_at": now,
        }, event)
        if kind == "privacy" and target["target_kind"] == "expert":
            # Stop the use first; a reviewer decides afterwards.
            self._hold(user, feedback, HOLD_NOTE, "reporter")
        return self._view(user, feedback)

    def _hold(self, user: dict, feedback: dict, note: str, role: Optional[str] = None) -> None:
        contribution = self.store.get_contribution(feedback["contribution_id"])
        if contribution["status"] == "verified":
            self.store.transition(
                contribution["contribution_id"], ["verified"], contribution["revision"],
                {"status": "on_hold", "updated_at": _now()}, _event(user, "hold", note, role),
            )

    # ── Reading ─────────────────────────────────────────────────────────────

    def _source_state(self, feedback: dict) -> Optional[str]:
        if feedback.get("target_kind") != "expert":
            return None
        contribution = self.store.get_contribution(feedback["contribution_id"])
        if not contribution or current_consent(self.store.get_profile(contribution["profile_id"]))["status"] != "given":
            return "unavailable"
        return {"verified": "current", "superseded": "updated", "on_hold": "on_hold"}.get(contribution["status"], "unavailable")

    def _view(self, user: dict, feedback: dict) -> dict:
        reviewer = user["role"] == "reviewer"
        state = self._source_state(feedback)
        view = {key: feedback.get(key) for key in (
            "feedback_id", "kind", "comment", "mfp_id", "topic", "target_kind", "label", "version", "link", "title",
            "status", "outcome", "created_at", "updated_at",
        )}
        names = self.store.material_names([feedback["mfp_id"]])
        view.update(
            material=names.get(feedback["mfp_id"], f"Material {feedback['mfp_id']}"),
            topic_title=TOPICS[feedback["topic"]], source_state=state,
            # A username could reveal an unnamed contributor, so only the role is shown.
            reported_by="You" if feedback["by_user_id"] == user["user_id"] else feedback["by_role"],
            events=[
                {"action": e["action"], "note": e["note"], "at": e["at"],
                 "by": ("Reviewer" if not reviewer else e["by"]) if e["by_role"] == "reviewer" else "The reporter"}
                for e in self.store.feedback_events(feedback["feedback_id"])
            ],
        )
        if reviewer:
            view["outcomes"] = list(OUTCOMES[feedback.get("target_kind")])
            view["contribution_id"] = feedback.get("contribution_id") if state not in (None, "unavailable") else None
        return view

    def list(self, user: dict) -> list[dict]:
        only = None if user["role"] == "reviewer" else user["user_id"]
        return [self._view(user, item) for item in self.store.list_feedback(only)]

    # ── Deciding ────────────────────────────────────────────────────────────

    def decide(self, user: dict, feedback_id: str, action: str, outcome: Optional[str], note: str) -> dict:
        feedback, note = self.store.get_feedback(feedback_id), note.strip()
        if not feedback:
            raise NotFound()
        allowed, status = ACTIONS[action]
        if feedback["status"] not in allowed:
            raise Conflict()
        if action != "start" and not note:
            raise AccountError("Write a short explanation for the reporter")
        if len(note) > MAX_COMMENT:
            raise AccountError(f"The explanation must be {MAX_COMMENT} characters or fewer")
        if action == "resolve":
            if outcome not in OUTCOMES[feedback.get("target_kind")]:
                raise AccountError("Choose what was done about this report")
            if outcome == "correction":
                self.request_correction(user, feedback["contribution_id"], note)
            elif outcome == "held":
                self._hold(user, feedback, note)
        saved = self.store.update_feedback(
            feedback_id, list(allowed),
            {"status": status, "outcome": outcome if action == "resolve" else None, "updated_at": _now()},
            _event(user, action, note),
        )
        if not saved:
            raise Conflict()
        return self._view(user, saved)

    def request_correction(self, user: dict, contribution_id: str, note: str) -> None:
        contribution = self.store.get_contribution(contribution_id)
        if not contribution or not self.store.transition(
            contribution_id, list(versions.CURRENT), contribution["revision"],
            {"change_requested": True, "updated_at": _now()}, _event(user, "request", note),
        ):
            raise AccountError("This account was already updated or is no longer in use. Dismiss the report and explain why")
