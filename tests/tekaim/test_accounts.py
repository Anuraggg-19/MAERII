"""Login, session and account rules."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.tekaim.accounts import AccountError, AccountService, LoginFailed
from app.tekaim.config import Settings
from app.tekaim.security import hash_password, verify_password
from scripts.create_tekaim_admin import run as admin_command

PASSWORD = "forest-honey-1"


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def service(store, clock):
    service = AccountService(store, Settings(enabled=True), clock)
    service.create_user("admin", "Admin", "admin", PASSWORD)
    service.create_user("Sample.Expert", "Sample Expert", "expert", PASSWORD)
    return service


def test_password_hash_is_salted_and_verifiable():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second and PASSWORD not in first
    assert verify_password(PASSWORD, first)
    assert not verify_password("wrong", first)
    assert not verify_password(PASSWORD, "damaged")


def test_login_ignores_username_case_and_hides_the_hash(service):
    user, token = service.login("SAMPLE.expert ", PASSWORD)
    assert user["username"] == "sample.expert" and user["role"] == "expert"
    assert "password_hash" not in user and "failed_logins" not in user
    assert service.current_user(token) == user


def test_session_ends_on_logout_and_expiry(service, clock):
    _, first = service.login("admin", PASSWORD)
    _, second = service.login("admin", PASSWORD)
    service.logout(first)
    assert service.current_user(first) is None
    assert service.current_user(second)
    clock.now += service.settings.session_seconds
    assert service.current_user(second) is None
    assert service.current_user(None) is None
    assert service.current_user("made-up") is None


def test_wrong_and_unknown_logins_fail_the_same_way(service):
    for username in ("admin", "nobody"):
        with pytest.raises(LoginFailed):
            service.login(username, "wrong-password")


def test_account_locks_then_recovers(service, clock):
    for _ in range(service.settings.max_failed_logins):
        with pytest.raises(LoginFailed):
            service.login("admin", "wrong-password")
    with pytest.raises(LoginFailed):
        service.login("admin", PASSWORD)
    clock.now += service.settings.lock_seconds
    assert service.login("admin", PASSWORD)


def test_successful_login_clears_failed_attempts(service):
    for _ in range(3):
        for _ in range(service.settings.max_failed_logins - 1):
            with pytest.raises(LoginFailed):
                service.login("admin", "wrong-password")
        assert service.login("admin", PASSWORD)


def test_parallel_attempts_are_all_counted(service, store):
    if type(store).__name__ == "MemoryStore":
        pytest.skip("Concurrency is a database guarantee")
    with ThreadPoolExecutor(8) as pool:
        counts = list(pool.map(lambda _: store.begin_login("admin", 5e6, 900)["failed_logins"], range(16)))
    assert sorted(counts) == list(range(1, 17))


@pytest.mark.parametrize("fields", [
    ("ab", "Name", "expert", PASSWORD),
    ("bad name", "Name", "expert", PASSWORD),
    ("valid", " ", "expert", PASSWORD),
    ("valid", "Name", "owner", PASSWORD),
    ("valid", "Name", "expert", "short"),
    ("ADMIN", "Duplicate", "expert", PASSWORD),
])
def test_invalid_or_duplicate_accounts_are_refused(service, fields):
    with pytest.raises(AccountError):
        service.create_user(*fields)
    assert len(service.list_users()) == 2


@pytest.mark.parametrize("change", [
    {"active": False}, {"role": "reviewer"}, {"password": "another-password"},
])
def test_admin_changes_end_existing_sessions(service, change):
    _, token = service.login("sample.expert", PASSWORD)
    service.login("sample.expert", PASSWORD)
    assert service.admin_update("admin", "sample.expert", **change)
    assert service.current_user(token) is None
    assert len(service.list_users()) == 2


def test_deactivated_user_cannot_log_in(service):
    service.admin_update("admin", "sample.expert", active=False)
    with pytest.raises(LoginFailed):
        service.login("sample.expert", PASSWORD)


def test_admin_cannot_change_self_or_send_nothing(service):
    with pytest.raises(AccountError):
        service.admin_update("admin", "ADMIN", active=False)
    with pytest.raises(AccountError):
        service.admin_update("admin", "sample.expert")
    assert service.admin_update("admin", "nobody", active=False) is None


def test_own_password_change(service):
    _, old = service.login("admin", PASSWORD)
    with pytest.raises(AccountError):
        service.change_password("admin", "wrong", "new-password-1")
    assert service.current_user(old)
    fresh = service.change_password("admin", PASSWORD, "new-password-1")
    assert service.current_user(old) is None and service.current_user(fresh)
    assert service.login("admin", "new-password-1")


def test_admin_command_creates_and_recovers(service):
    admin_command(service, "Second", PASSWORD, reset=False)
    admin_command(service, "Second", "recovered-pass", reset=True)
    assert service.login("second", "recovered-pass")[0]["role"] == "admin"
    with pytest.raises(AccountError):
        admin_command(service, "sample.expert", PASSWORD, reset=True)
