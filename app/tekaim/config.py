"""TEKAIM settings. The module stays off until TEKAIM_ENABLED=true."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

ROLES = ("expert", "coordinator", "reviewer", "admin")


def _flag(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    enabled: bool = field(default_factory=lambda: _flag("TEKAIM_ENABLED"))
    # Must be true when served over HTTPS; plain local HTTP needs false.
    secure_cookie: bool = field(default_factory=lambda: _flag("TEKAIM_SECURE_COOKIE"))
    session_seconds: int = 12 * 60 * 60
    max_failed_logins: int = 5
    lock_seconds: int = 15 * 60
