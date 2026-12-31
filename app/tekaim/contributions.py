"""Draft contributions: a contributor's answers about one material."""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Optional

from . import questions
from .media import LIMITS, STAGES, Incoming, LocalFiles, MediaError, prepare
from .profiles import NotFound, ProfileError, ProfileService, _now, current_consent, device_id
from .versions import number

MAX_OPEN_DRAFTS = 20
MAX_CAPTION = 300
MEDIA_FIELDS = ("media_id", "kind", "mime", "size", "stage", "caption", "private", "created_at", "upload_id")
log = logging.getLogger(__name__)


class Conflict(Exception):
    """The draft was changed somewhere else since this copy was opened."""


class ContributionService:
    def __init__(self, store, files: LocalFiles):
        self.store, self.files = store, files
        self.profiles = ProfileService(store)

    def _view(self, contribution: dict, full: bool = True) -> dict:
        names = self.store.material_names([contribution["mfp_id"]])
        view = {key: contribution[key] for key in (
            "contribution_id", "profile_id", "mfp_id", "roles", "status", "revision", "created_at", "updated_at",
        )}
        view.update({key: contribution.get(key) for key in ("entry_id", "parent_id", "correction_reason", "operation_id")})
        view.update(version=number(contribution), change_requested=bool(contribution.get("change_requested")))
        view["material"] = names.get(contribution["mfp_id"], f"Material {contribution['mfp_id']}")
        if full:
            view.update(
                answers=json.loads(contribution["answers_json"]),
                restricted_sections=contribution["restricted_sections"],
                sections=questions.build(contribution["roles"], contribution["mfp_id"]),
                media=[self._media_view(item) for item in self.store.list_media(contribution["contribution_id"])],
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

    def create(self, user: dict, profile_id: str, mfp_id: int, roles: list[str], contribution_id: Optional[str] = None) -> dict:
        if device_id(contribution_id) and self.store.get_contribution(contribution_id):
            return self._sent_before(user, contribution_id, profile_id, mfp_id)
        profile = self._consenting_profile(user, profile_id)
        if mfp_id not in profile["mfp_ids"]:
            raise ProfileError("Add this material to the profile first")
        roles = [role for role in profile["contributor_types"] if role in roles]
        if not roles:
            raise ProfileError("Choose at least one kind of work from the profile")
        drafts = [c for c in self.store.list_contributions(profile_id) if c["status"] == "draft"]
        if len(drafts) >= MAX_OPEN_DRAFTS:
            raise ProfileError(f"This contributor already has {MAX_OPEN_DRAFTS} drafts. Finish or delete one first")
        now = _now()
        saved = self.store.create_contribution({
            "contribution_id": contribution_id or str(uuid.uuid4()), "profile_id": profile_id, "mfp_id": mfp_id, "roles": roles,
            "status": "draft", "revision": 1, "answers_json": "{}", "restricted_sections": [],
            "questionnaire_version": questions.QUESTIONNAIRE_VERSION,
            "created_by": user["user_id"], "created_at": now, "updated_at": now,
        })
        return self._sent_before(user, saved["contribution_id"], profile_id, mfp_id) if contribution_id else self._view(saved)

    def _sent_before(self, user: dict, contribution_id: str, profile_id: str, mfp_id: int) -> dict:
        contribution = self._owned(user, contribution_id)
        if (contribution["profile_id"], contribution["mfp_id"]) != (profile_id, mfp_id):
            raise Conflict()
        return self._view(contribution)

    def list(self, user: dict, profile_id: str) -> list[dict]:
        self.profiles._managed(user, profile_id)
        return [self._view(item, full=False) for item in self.store.list_contributions(profile_id)]

    def get(self, user: dict, contribution_id: str) -> dict:
        return self._view(self._owned(user, contribution_id))

    def save(
        self, user: dict, contribution_id: str, revision: int, answers: dict, restricted: list[str],
        operation_id: Optional[str] = None,
    ) -> dict:
        contribution = self._owned(user, contribution_id)
        self._consenting_profile(user, contribution["profile_id"])
        if device_id(operation_id) and contribution.get("operation_id") == operation_id:
            return self._view(contribution, full=False)  # these exact answers already arrived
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
            "updated_at": _now(), "operation_id": operation_id,
        })
        if not saved:
            latest = self.store.get_contribution(contribution_id)
            if operation_id and latest and latest.get("operation_id") == operation_id:
                return self._view(latest, full=False)  # the same request won the race
            raise Conflict()
        return self._view(saved, full=False)

    def delete(self, user: dict, contribution_id: str) -> None:
        """Only drafts can be deleted; this stays possible after consent is withdrawn."""
        self._owned(user, contribution_id)
        media_ids = self.store.delete_draft(contribution_id)
        if media_ids is None:
            raise Conflict()
        for media_id in media_ids:
            self._delete_file(media_id)

    # ── Media ───────────────────────────────────────────────────────────────

    @staticmethod
    def _media_view(media: dict) -> dict:
        return {key: media.get(key) for key in MEDIA_FIELDS}

    def _delete_file(self, media_id: str) -> None:
        try:
            self.files.delete(media_id)
        except OSError as exc:
            # The record is gone, so nobody can open it; an operator must remove the file.
            log.error("Could not delete media file %s: %s", media_id, type(exc).__name__)

    def _check_room(self, contribution_id: str, kind: str) -> None:
        limit = LIMITS[kind]
        used = sum(item["kind"] in limit["group"] for item in self.store.list_media(contribution_id))
        if used >= limit["max_count"]:
            raise MediaError(f"The limit is {limit['max_count']} {limit['label']}. Remove one first")

    def check_upload(self, user: dict, contribution_id: str, stage: str, caption: str, people_agreed: bool) -> None:
        """Refuse early, before receiving a large file."""
        contribution = self._owned(user, contribution_id)
        self._consenting_profile(user, contribution["profile_id"])
        if contribution["status"] != "draft":
            raise Conflict()
        if not people_agreed:
            raise MediaError("Confirm that everyone who can be recognised has agreed")
        if stage not in STAGES:
            raise MediaError("Choose what the file shows")
        if len(caption) > MAX_CAPTION:
            raise MediaError(f"The description must be {MAX_CAPTION} characters or fewer")

    def add_media(
        self, user: dict, contribution_id: str, temporary: Path, incoming: Incoming,
        stage: str, caption: str, private: bool, upload_id: Optional[str] = None,
    ) -> dict:
        incoming.finish()
        sent = self._uploaded(contribution_id, device_id(upload_id))
        if sent:
            return sent
        self._check_room(contribution_id, incoming.kind)
        details = prepare(temporary, incoming)
        self._check_room(contribution_id, details["kind"])
        media_id = str(uuid.uuid4())
        self.files.keep(temporary, media_id)
        saved = None
        try:
            saved = self.store.add_media(
                {
                    "media_id": media_id, "contribution_id": contribution_id, **details, "stage": stage,
                    "caption": caption.strip(), "private": private, "people_agreed": True,
                    "created_by": user["user_id"], "created_at": _now(), "upload_id": upload_id,
                },
                LIMITS[details["kind"]]["group"], LIMITS[details["kind"]]["max_count"],
            )
        finally:
            if not saved:
                self._delete_file(media_id)
        if not saved:
            sent = self._uploaded(contribution_id, upload_id)
            if sent:
                return sent
            raise MediaError("This file was already added, or the limit was reached")
        return self._media_view(saved)

    def _uploaded(self, contribution_id: str, upload_id: Optional[str]) -> Optional[dict]:
        found = (m for m in self.store.list_media(contribution_id) if upload_id and m.get("upload_id") == upload_id)
        return next(map(self._media_view, found), None)

    def _owned_media(self, user: dict, media_id: str) -> dict:
        media = self.store.get_media(media_id)
        if not media:
            raise NotFound()
        self._owned(user, media["contribution_id"])
        return media

    def open_media(self, user: dict, media_id: str) -> tuple[dict, Path]:
        media = self._owned_media(user, media_id)
        path = self.files.path(media_id)
        if not path:
            raise NotFound()
        return media, path

    def set_media_private(self, user: dict, media_id: str, private: bool) -> dict:
        self._owned_media(user, media_id)
        media = self.store.set_media_private(media_id, private)
        if not media:
            raise Conflict()
        return self._media_view(media)

    def delete_media(self, user: dict, media_id: str) -> None:
        self._owned_media(user, media_id)
        if not self.store.delete_media(media_id):
            raise Conflict()
        self._delete_file(media_id)
