"""Create a TEKAIM administrator, or reset one's password if locked out.

Usage:
    python scripts/create_tekaim_admin.py USERNAME
    python scripts/create_tekaim_admin.py USERNAME --reset-password
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.neo4j_client import close_driver
from app.tekaim.accounts import AccountError, AccountService
from app.tekaim.config import Settings
from app.tekaim.store import Neo4jStore


def run(service: AccountService, username: str, password: str, reset: bool) -> str:
    username = username.strip().lower()
    if not reset:
        service.create_user(username, username, "admin", password)
        return f"Administrator '{username}' created."
    user = service.store.get_user(username)
    if not user or user["role"] != "admin":
        raise AccountError("No administrator with that username")
    service.admin_update("", username, active=True, password=password)
    return f"Password reset for '{username}'."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("username")
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()
    password = getpass.getpass("Password (at least 10 characters): ")
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    try:
        print(run(AccountService(Neo4jStore(), Settings()), args.username, password, args.reset_password))
        return 0
    except AccountError as exc:
        print(f"Not done: {exc}")
        return 1
    except Exception as exc:
        print(f"Could not reach Neo4j ({type(exc).__name__}). Is the Aura instance running?")
        return 1
    finally:
        close_driver()


if __name__ == "__main__":
    raise SystemExit(main())
