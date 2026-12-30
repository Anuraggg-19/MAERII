"""HTTP behaviour: cookies, role checks and safe failures."""
import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from app.server import app
from app.tekaim.accounts import AccountService
from app.tekaim.config import ROLES, Settings
from app.tekaim.router import COOKIE, get_service

PASSWORD = "forest-honey-1"
NEW_USER = {"username": "collector", "display_name": "Collector", "role": "expert", "password": PASSWORD}


@pytest.fixture
def service(store):
    service = AccountService(store, Settings(enabled=True))
    for role in ROLES:
        service.create_user(role, role.title(), role, PASSWORD)
    app.dependency_overrides[get_service] = lambda: service
    yield service
    app.dependency_overrides.pop(get_service)


def client(username=None):
    result = TestClient(app)
    if username:
        assert result.post("/api/tekaim/login", json={"username": username, "password": PASSWORD}).status_code == 200
    return result


def test_module_is_off_by_default(monkeypatch):
    monkeypatch.delenv("TEKAIM_ENABLED", raising=False)
    app.dependency_overrides[get_service] = lambda: AccountService(None, Settings())
    try:
        assert client().get("/api/tekaim/me").status_code == 404
        assert client().post("/api/tekaim/login", json={"username": "a", "password": "b"}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_service)


def test_login_cookie_session_and_logout(service):
    browser = TestClient(app)
    assert browser.get("/api/tekaim/me").status_code == 401
    response = browser.post("/api/tekaim/login", json={"username": "reviewer", "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "password" not in response.text
    token = browser.cookies[COOKIE]
    assert browser.get("/api/tekaim/me").json()["user"]["role"] == "reviewer"
    assert browser.post("/api/tekaim/logout").status_code == 200
    # The old token must be dead on the server, not only removed from the browser.
    assert TestClient(app, cookies={COOKIE: token}).get("/api/tekaim/me").status_code == 401


def test_cookie_is_secure_when_configured(service):
    service.settings = Settings(enabled=True, secure_cookie=True)
    response = client().post("/api/tekaim/login", json={"username": "admin", "password": PASSWORD})
    assert "secure" in response.headers["set-cookie"].lower()


def test_wrong_password_is_401(service):
    response = client().post("/api/tekaim/login", json={"username": "admin", "password": "wrong"})
    assert response.status_code == 401 and "set-cookie" not in response.headers


@pytest.mark.parametrize("role,status", [
    (None, 401), ("expert", 403), ("coordinator", 403), ("reviewer", 403), ("admin", 201),
])
def test_only_admins_manage_accounts(service, role, status):
    browser = client(role)
    allowed = role == "admin"
    assert browser.get("/api/tekaim/users").status_code == (200 if allowed else status)
    assert browser.patch("/api/tekaim/users/expert", json={"active": True}).status_code == (200 if allowed else status)
    assert browser.post("/api/tekaim/users", json=NEW_USER).status_code == status


def test_admin_errors_are_clear(service):
    admin = client("admin")
    assert admin.post("/api/tekaim/users", json={**NEW_USER, "username": "expert"}).status_code == 422
    assert admin.post("/api/tekaim/users", json={**NEW_USER, "role": "owner"}).status_code == 422
    assert admin.patch("/api/tekaim/users/nobody", json={"active": False}).status_code == 404
    assert admin.patch("/api/tekaim/users/admin", json={"active": False}).status_code == 422
    assert "password_hash" not in admin.get("/api/tekaim/users").text


def test_password_change_keeps_this_browser_logged_in(service):
    browser, other = client("expert"), client("expert")
    body = {"current_password": PASSWORD, "new_password": "new-password-1"}
    assert browser.post("/api/tekaim/me/password", json=body).status_code == 200
    assert browser.get("/api/tekaim/me").status_code == 200
    assert other.get("/api/tekaim/me").status_code == 401


@pytest.mark.parametrize("headers,status", [
    ({"sec-fetch-site": "cross-site"}, 403),
    ({"sec-fetch-site": "same-site"}, 403),
    ({"origin": "https://evil.example"}, 403),
    ({"origin": "http://testserver"}, 200),
    ({"sec-fetch-site": "same-origin", "origin": "http://127.0.0.1:5173"}, 200),
])
def test_cross_site_writes_are_refused(service, headers, status):
    body = {"username": "admin", "password": PASSWORD}
    assert client().post("/api/tekaim/login", json=body, headers=headers).status_code == status


def test_offline_database_gives_503(service):
    class Offline:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise ServiceUnavailable("secret-host")
            return fail

    service.store = Offline()
    login = client().post("/api/tekaim/login", json={"username": "admin", "password": PASSWORD})
    session = TestClient(app, cookies={COOKIE: "x"}).get("/api/tekaim/me")
    for response in (login, session):
        assert response.status_code == 503 and "secret-host" not in response.text
