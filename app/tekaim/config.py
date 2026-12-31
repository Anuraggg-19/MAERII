"""TEKAIM settings. The module stays off until TEKAIM_ENABLED=true."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROLES = ("expert", "coordinator", "reviewer", "admin")


def _flag(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    enabled: bool = field(default_factory=lambda: _flag("TEKAIM_ENABLED"))
    # Must be true when served over HTTPS; plain local HTTP needs false.
    secure_cookie: bool = field(default_factory=lambda: _flag("TEKAIM_SECURE_COOKIE"))
    # Uploaded files. The default is inside data/, which Git ignores.
    media_dir: Path = field(default_factory=lambda: Path(
        os.getenv("TEKAIM_MEDIA_DIR") or PROJECT_ROOT / "data" / "tekaim_media"
    ))
    session_seconds: int = 12 * 60 * 60
    max_failed_logins: int = 5
    lock_seconds: int = 15 * 60
