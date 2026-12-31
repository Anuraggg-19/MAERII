"""Draft contributions: a contributor's answers about one material."""
from __future__ import annotations

import json
import uuid

from . import questions
from .profiles import NotFound, ProfileError, ProfileService, _now, current_consent

MAX_OPEN_DRAFTS = 20


class Conflict(Exception):
    """The draft was changed somewhere else since this copy was opened."""


class ContributionService:
    def __init__(self, store):
        self.store = store
        self.profiles = ProfileService(store)

    def _view(self, contribution: dict, full: bool = True) -> dict:
        names = self.store.material_names([contribution["mfp_id"]])
        view = {key: contribution[key] for key in (
            "contribution_id", "profile_id", "mfp_id", "roles", "status", "revision", "created_at", "updated_at",
        )}
        view["material"] = names.get(contribution["mfp_id"], f"Material {contribution['mfp_id']}")
        if full:
            view.update(
                answers=json.loads(contribution["answers_json"]),
                restricted_sections=contribution["restricted_sections"],
                sections=questions.build(contribution["roles"], contribution["mfp_id"]),
            )
        return view

    def _consenting_profile(self, user: dict, profile_id: str) -> dict:
        profile = self.profiles._managed(user, profile_id)
        if current_consent(profile)["status"] == "withdrawn":
            raise ProfileError("Consent was withdrawn. Record consent again before adding knowledge")
        return profile

    def _owned(self, user: dict, contribution_id: str) -> dict:
        contribution = self.store.get_contribution(contribution_id)
        if not contribution:
            raise NotFound()
        self.profiles._managed(user, contribution["profile_id"])
        return contribution

    def create(self, user: dict, profile_id: str, mfp_id: int, roles: list[str]) -> dict:
        profile = self._consenting_profile(user, profile_id)
        if mfp_id not in profile["mfp_ids"]:
            raise ProfileError("Add this material to the profile first")
        roles = [role for role in profile["contributor_types"] if role in roles]
        if not roles:
            raise ProfileError("Choose at least one kind of work from the profile")
        if len(self.store.list_contributions(profile_id)) >= MAX_OPEN_DRAFTS:
            raise ProfileError(f"This contributor already has {MAX_OPEN_DRAFTS} drafts. Finish or delete one first")
        now = _now()
        return self._view(self.store.create_contribution({
            "contribution_id": str(uuid.uuid4()), "profile_id": profile_id, "mfp_id": mfp_id, "roles": roles,
            "status": "draft", "revision": 1, "answers_json": "{}", "restricted_sections": [],
            "questionnaire_version": questions.QUESTIONNAIRE_VERSION,
            "created_by": user["user_id"], "created_at": now, "updated_at": now,
        }))

    def list(self, user: dict, profile_id: str) -> list[dict]:
        self.profiles._managed(user, profile_id)
        return [self._view(item, full=False) for item in self.store.list_contributions(profile_id)]

    def get(self, user: dict, contribution_id: str) -> dict:
        return self._view(self._owned(user, contribution_id))

    def save(self, user: dict, contribution_id: str, revision: int, answers: dict, restricted: list[str]) -> dict:
        contribution = self._owned(user, contribution_id)
        self._consenting_profile(user, contribution["profile_id"])
        sections = questions.build(contribution["roles"], contribution["mfp_id"])
        try:
            cleaned = questions.clean_answers(questions.questions_in(sections), answers)
        except questions.AnswerError as exc:
            raise ProfileError(str(exc)) from None
        section_ids = [section["id"] for section in sections]
        if set(restricted) - set(section_ids):
            raise ProfileError("Unknown section marked as private")
        saved = self.store.save_draft(contribution_id, revision, {
            "answers_json": json.dumps(cleaned, ensure_ascii=False),
            "restricted_sections": [key for key in section_ids if key in restricted],
            "updated_at": _now(),
        })
        if not saved:
            raise Conflict()
        return self._view(saved, full=False)

    def delete(self, user: dict, contribution_id: str) -> None:
        """Only drafts can be deleted; this stays possible after consent is withdrawn."""
        self._owned(user, contribution_id)
        if not self.store.delete_draft(contribution_id):
            raise Conflict()
