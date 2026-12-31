"""Expert profiles, their consent history, and who may see what."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from . import options
from .accounts import AccountError
from .store import DuplicateProfile

TEXT_LIMITS = {"name": 100, "district": 100, "block": 100, "village": 100, "contact": 200}
FIELDS = (
    "name", "state", "district", "block", "village", "contributor_types",
    "mfp_ids", "years_experience", "language", "contact",
)
MANAGERS = ("expert", "coordinator")


class ProfileError(AccountError):
    """Invalid profile or consent; safe to show to the user."""


class NotFound(Exception):
    """Missing, or not visible to this user. Both look the same on purpose."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def device_id(value: Optional[str]) -> Optional[str]:
    """An ID made on the contributor's device, so that sending twice creates one record."""
    if value is None:
        return None
    try:
        if str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise ProfileError("This record has an invalid ID")


def _device_time(value: Optional[str]) -> Optional[str]:
    """When consent was given according to the device. Kept apart from the server's own time."""
    if value is None:
        return None
    try:
        given = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        given = None
    if not given or not given.tzinfo:
        raise ProfileError("The time consent was given is not valid")
    return given.astimezone(timezone.utc).isoformat(timespec="seconds")


def _choice(value, allowed, label: str) -> None:
    if value not in allowed:
        raise ProfileError(f"Choose a valid {label}")


def current_consent(profile: dict) -> dict:
    return max(profile["consents"], key=lambda consent: consent["version"])


class ProfileService:
    def __init__(self, store):
        self.store = store

    # ── Validation ──────────────────────────────────────────────────────────

    def _clean_profile(self, data: dict) -> dict:
        clean = {}
        for field, limit in TEXT_LIMITS.items():
            value = (data.get(field) or "").strip()
            if len(value) > limit:
                raise ProfileError(f"{field.capitalize()} must be {limit} characters or fewer")
            clean[field] = value or None
        if not clean["district"]:
            raise ProfileError("District is required")
        _choice(data.get("state"), options.STATES, "state")
        _choice(data.get("language"), options.LANGUAGES, "preferred language")
        types = list(dict.fromkeys(data.get("contributor_types") or []))
        if not types:
            raise ProfileError("Choose at least one kind of work")
        for value in types:
            _choice(value, options.CONTRIBUTOR_TYPES, "kind of work")
        years = data.get("years_experience")
        if years is not None and not 0 <= years <= 90:
            raise ProfileError("Years of experience must be between 0 and 90")
        mfp_ids = sorted(set(data.get("mfp_ids") or []))
        if not mfp_ids:
            raise ProfileError("Choose at least one material")
        if len(self.store.material_names(mfp_ids)) != len(mfp_ids):
            raise ProfileError("One of the chosen materials does not exist")
        clean.update(
            state=data["state"], language=data["language"], contributor_types=types,
            years_experience=years, mfp_ids=mfp_ids,
        )
        return clean

    def _clean_consent(self, user: dict, data: dict, name: Optional[str]) -> dict:
        if data.get("collect") is not True:
            raise ProfileError("Consent is needed before any information is saved")
        if data.get("statement_version") != options.CONSENT_VERSION:
            raise ProfileError("The consent statement has changed. Reload the page and read it again")
        _choice(data.get("audience"), options.AUDIENCES, "audience")
        _choice(data.get("attribution"), options.ATTRIBUTIONS, "way to be credited")
        _choice(data.get("explained_in"), options.LANGUAGES, "language for the consent explanation")
        method = data.get("method")
        if user["role"] == "expert":
            method = "self"
        elif method not in ("verbal", "written"):
            raise ProfileError("Record how the contributor gave consent: verbal or written")
        if data["attribution"] == "named" and not name:
            raise ProfileError("A name is needed to be credited by name")
        return self._consent_record(
            user, status="given", audience=data["audience"], attribution=data["attribution"],
            use_in_answers=data.get("use_in_answers") is True, method=method,
            explained_in=data["explained_in"], statement_version=options.CONSENT_VERSION,
            **({"given_on_device_at": _device_time(data["given_at"])} if data.get("given_at") else {}),
        )

    @staticmethod
    def _consent_record(user: dict, **values) -> dict:
        return {"consent_id": str(uuid.uuid4()), "recorded_by": user["username"], "recorded_at": _now(), **values}

    # ── Access ──────────────────────────────────────────────────────────────

    def _view(self, user: dict, profile: dict) -> Optional[dict]:
        """Return what this user may see, or None when the profile is not theirs to see."""
        owner = profile["created_by"] == user["user_id"]
        if not owner and user["role"] not in ("reviewer", "admin"):
            return None
        consent = current_consent(profile)
        view = {field: profile.get(field) for field in FIELDS}
        if user["role"] == "reviewer":
            view["contact"] = None
            if profile.get("owner_user_id"):
                # An expert's own username could reveal who they are.
                profile = {**profile, "consents": [{**c, "recorded_by": "the contributor"} for c in profile["consents"]]}
                consent = current_consent(profile)
            if consent["status"] == "withdrawn":
                view = dict.fromkeys(FIELDS)
            elif consent["attribution"] != "named":
                view["name"] = None
        names = self.store.material_names(view["mfp_ids"]) if view["mfp_ids"] else {}
        view.update(
            profile_id=profile["profile_id"], created_at=profile["created_at"], updated_at=profile["updated_at"],
            materials=[names.get(i, f"Material {i}") for i in view["mfp_ids"] or []],
            consent=consent, sample=bool(profile.get("sample")),
            consent_history=sorted(profile["consents"], key=lambda c: c["version"], reverse=True),
            can_edit=owner and user["role"] in MANAGERS,
        )
        return view

    def _managed(self, user: dict, profile_id: str) -> dict:
        profile = self.store.get_profile(profile_id)
        if not profile or profile["created_by"] != user["user_id"] or user["role"] not in MANAGERS:
            raise NotFound()
        return profile

    # ── Operations ──────────────────────────────────────────────────────────

    def create(self, user: dict, profile: dict, consent: dict, sample: bool = False, profile_id: Optional[str] = None) -> dict:
        """`sample` marks made-up demonstration data. The website cannot set or remove it."""
        sent = device_id(profile_id) and self._already_sent(user, profile_id)
        if sent:
            return sent
        clean = self._clean_profile(profile)
        record = self._clean_consent(user, consent, clean["name"])
        now = _now()
        clean.update(profile_id=profile_id or str(uuid.uuid4()), created_by=user["user_id"], created_at=now, updated_at=now)
        if sample:
            clean["sample"] = True
        if user["role"] == "expert":
            # Unique in the database: one profile per expert account.
            clean["owner_user_id"] = user["user_id"]
        try:
            return self._view(user, self.store.create_profile(clean, {**record, "version": 1}))
        except DuplicateProfile:
            sent = profile_id and self._already_sent(user, profile_id)
            if sent:
                return sent
            raise ProfileError("You already have a profile") from None

    def _already_sent(self, user: dict, profile_id: str) -> Optional[dict]:
        """The profile as it is now. Repeating a request never restores consent that was withdrawn since."""
        return self._view(user, self._managed(user, profile_id)) if self.store.get_profile(profile_id) else None

    def list(self, user: dict) -> list[dict]:
        only = None if user["role"] in ("reviewer", "admin") else user["user_id"]
        views = (self._view(user, profile) for profile in self.store.list_profiles(only))
        return [view for view in views if view]

    def get(self, user: dict, profile_id: str) -> dict:
        profile = self.store.get_profile(profile_id)
        view = self._view(user, profile) if profile else None
        if not view:
            raise NotFound()
        return view

    def update(self, user: dict, profile_id: str, data: dict) -> dict:
        consent = current_consent(self._managed(user, profile_id))
        if consent["status"] == "withdrawn":
            raise ProfileError("Consent was withdrawn. Record consent again before changing this profile")
        clean = self._clean_profile(data)
        if consent["attribution"] == "named" and not clean["name"]:
            raise ProfileError("This contributor chose to be named. Change that choice before removing the name")
        return self._view(user, self.store.update_profile(profile_id, {**clean, "updated_at": _now()}))

    def give_consent(self, user: dict, profile_id: str, data: dict) -> dict:
        profile = self._managed(user, profile_id)
        record = self._clean_consent(user, data, profile.get("name"))
        return self._view(user, self.store.add_consent(profile_id, record, _now()))

    def withdraw(self, user: dict, profile_id: str) -> dict:
        """Add a withdrawal to the history. Earlier choices stay on record but no longer apply."""
        if current_consent(self._managed(user, profile_id))["status"] == "withdrawn":
            raise ProfileError("Consent is already withdrawn")
        record = self._consent_record(user, status="withdrawn", use_in_answers=False)
        return self._view(user, self.store.add_consent(profile_id, record, _now()))
