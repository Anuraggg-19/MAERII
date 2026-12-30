"""TEKAIM HTTP endpoints. Every route is absent (404) while the module is off."""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field

from .accounts import AccountError, AccountService, LoginFailed
from .config import Settings
from .store import Neo4jStore

COOKIE = "maerii_tekaim"
Role = Literal["expert", "coordinator", "reviewer", "admin"]
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_service() -> AccountService:
    return AccountService(Neo4jStore(), Settings())


class SafeErrorRoute(APIRoute):
    """Turn expected failures into clear responses without leaking internals."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request: Request) -> Response:
            try:
                return await handler(request)
            except AccountError as exc:
                raise HTTPException(422, str(exc)) from None
            except LoginFailed:
                raise HTTPException(
                    401, "Incorrect username or password, or too many attempts. Try again later."
                ) from None
            except (DriverError, Neo4jError) as exc:
                log.warning("TEKAIM storage unavailable: %s", type(exc).__name__)
                raise HTTPException(503, "Expert knowledge storage is unavailable. Try again shortly.") from None

        return safe_handler


def _same_origin(request: Request) -> None:
    """Refuse state-changing requests sent by another website."""
    if request.method in {"GET", "HEAD"}:
        return
    site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    if site:
        allowed = site in {"same-origin", "none"}
    else:
        allowed = not origin or urlsplit(origin).netloc == request.headers.get("host")
    if not allowed:
        raise HTTPException(403, "Cross-site request refused")


def _enabled(service: AccountService = Depends(get_service)) -> None:
    if not service.settings.enabled:
        raise HTTPException(404, "Not Found")


router = APIRouter(
    prefix="/api/tekaim", tags=["tekaim"], route_class=SafeErrorRoute,
    dependencies=[Depends(_enabled), Depends(_same_origin)],
)


def current_user(request: Request, service: AccountService = Depends(get_service)) -> dict:
    user = service.current_user(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Please log in")
    return user


def require_role(*roles: str):
    """Dependency for later features: `user = Depends(require_role("reviewer"))`."""
    def check(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Your role does not allow this")
        return user
    return check


class LoginRequest(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class NewUser(LoginRequest):
    display_name: str = Field(max_length=100)
    role: Role


class UserUpdate(BaseModel):
    role: Optional[Role] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, max_length=200)


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        COOKIE, token, max_age=settings.session_seconds, httponly=True,
        secure=settings.secure_cookie, samesite="strict", path="/api/tekaim",
    )
    response.headers["Cache-Control"] = "no-store"


@router.post("/login")
def login(body: LoginRequest, response: Response, service: AccountService = Depends(get_service)):
    user, token = service.login(body.username, body.password)
    _set_cookie(response, token, service.settings)
    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response, service: AccountService = Depends(get_service)):
    service.logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/api/tekaim")
    return {"logged_out": True}


@router.get("/me")
def me(response: Response, user: dict = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"user": user}


@router.post("/me/password")
def change_password(
    body: PasswordChange, response: Response,
    user: dict = Depends(current_user), service: AccountService = Depends(get_service),
):
    token = service.change_password(user["username"], body.current_password, body.new_password)
    _set_cookie(response, token, service.settings)
    return {"changed": True}


@router.get("/users")
def list_users(_: dict = Depends(require_role("admin")), service: AccountService = Depends(get_service)):
    return {"users": service.list_users()}


@router.post("/users", status_code=201)
def create_user(
    body: NewUser, _: dict = Depends(require_role("admin")), service: AccountService = Depends(get_service),
):
    return {"user": service.create_user(body.username, body.display_name, body.role, body.password)}


@router.patch("/users/{username}")
def update_user(
    username: str, body: UserUpdate,
    actor: dict = Depends(require_role("admin")), service: AccountService = Depends(get_service),
):
    user = service.admin_update(
        actor["username"], username, role=body.role, active=body.active, password=body.password
    )
    if not user:
        raise HTTPException(404, "User not found")
    return {"user": user}
