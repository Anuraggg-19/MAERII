"""Account rules: who can log in, and what an administrator may change."""
from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from .config import ROLES, Settings
from .security import DUMMY_HASH, hash_password, hash_token, new_token, verify_password
from .store import DuplicateUser

USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,39}")
MIN_PASSWORD, MAX_PASSWORD = 10, 200


class AccountError(ValueError):
    """The request is not allowed or not valid; safe to show to the user."""


class LoginFailed(Exception):
    pass


def public_user(user: dict) -> dict:
    """Never expose the password hash or login counters."""
    return {key: user.get(key) for key in ("user_id", "username", "display_name", "role", "active", "created_at")}


def _username(value: str) -> str:
    return value.strip().lower()


def _check_password(password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"Password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters")


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise AccountError("Role must be one of: " + ", ".join(ROLES))


class AccountService:
    def __init__(self, store, settings: Settings, clock=time.time):
        self.store, self.settings, self.clock = store, settings, clock

    def create_user(self, username: str, display_name: str, role: str, password: str) -> dict:
        username, display_name = _username(username), display_name.strip()
        if not USERNAME.fullmatch(username):
            raise AccountError("Username must be 3 to 40 characters: letters, numbers, dot, dash or underscore")
        if not 1 <= len(display_name) <= 100:
            raise AccountError("Display name must be 1 to 100 characters")
        _check_role(role)
        _check_password(password)
        try:
            return public_user(self.store.create_user({
                "user_id": str(uuid.uuid4()),
                "username": username,
                "display_name": display_name,
                "role": role,
                "password_hash": hash_password(password),
                "active": True,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }))
        except DuplicateUser:
            raise AccountError("That username is already taken") from None

    def list_users(self) -> list[dict]:
        return [public_user(user) for user in self.store.list_users()]

    def login(self, username: str, password: str) -> tuple[dict, str]:
        now = self.clock()
        user = self.store.begin_login(_username(username), now, self.settings.lock_seconds)
        matches = verify_password(password, user["password_hash"] if user else DUMMY_HASH)
        # One error for every cause, so it does not reveal which accounts exist.
        if not user or not matches or not user["active"] or user["failed_logins"] > self.settings.max_failed_logins:
            raise LoginFailed()
        return public_user(user), self._start_session(user["username"])

    def _start_session(self, username: str) -> str:
        token, now = new_token(), self.clock()
        self.store.create_session(username, hash_token(token), now, now + self.settings.session_seconds)
        return token

    def current_user(self, token: Optional[str]) -> Optional[dict]:
        user = self.store.session_user(hash_token(token), self.clock()) if token else None
        return public_user(user) if user else None

    def logout(self, token: Optional[str]) -> None:
        if token:
            self.store.delete_session(hash_token(token))

    def change_password(self, username: str, current: str, new: str) -> str:
        """Change your own password. Ends all sessions and returns a fresh one."""
        _check_password(new)
        user = self.store.begin_login(username, self.clock(), self.settings.lock_seconds)
        if (
            not user
            or not verify_password(current, user["password_hash"])
            or user["failed_logins"] > self.settings.max_failed_logins
        ):
            raise AccountError("Current password is incorrect, or there were too many attempts")
        self.store.update_user(username, {"password_hash": hash_password(new)})
        return self._start_session(username)

    def admin_update(
        self, actor: str, username: str, *, role: Optional[str] = None,
        active: Optional[bool] = None, password: Optional[str] = None,
    ) -> Optional[dict]:
        username = _username(username)
        if username == actor:
            # Also guarantees that an active administrator always remains.
            raise AccountError("You cannot change your own role, status or password here")
        changes: dict = {}
        if role is not None:
            _check_role(role)
            changes["role"] = role
        if active is not None:
            changes["active"] = active
        if password is not None:
            _check_password(password)
            changes.update(password_hash=hash_password(password), failed_logins=0)
        if not changes:
            raise AccountError("Nothing to change")
        user = self.store.update_user(username, changes)
        return public_user(user) if user else None
