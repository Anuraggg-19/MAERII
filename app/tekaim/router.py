"""TEKAIM HTTP endpoints. Every route is absent (404) while the module is off."""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal, Optional
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field

from .accounts import AccountError, AccountService, LoginFailed
from .ask import AskService, LimitReached
from .config import Settings
from .engines import local_evidence
from .feedback import FeedbackService
from .contributions import Conflict
from .media import EXTENSIONS, Incoming, LocalFiles
from .options import as_dict
from .questions import QUESTIONNAIRE_VERSION, template
from .profiles import NotFound, ProfileService
from .reviews import ReviewService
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
            except NotFound:
                raise HTTPException(404, "Not found") from None
            except Conflict:
                raise HTTPException(409, "This was changed somewhere else. Open it again to see the latest version") from None
            except LimitReached:
                raise HTTPException(429, "Today's limit for AI answers is reached. Please try again tomorrow") from None
            except LoginFailed:
                raise HTTPException(
                    401, "Incorrect username or password, or too many attempts. Try again later."
                ) from None
            except (DriverError, Neo4jError) as exc:
                log.warning("TEKAIM storage unavailable: %s", type(exc).__name__)
                raise HTTPException(503, "Expert knowledge storage is unavailable. Try again shortly.") from None
            except OSError as exc:
                log.error("TEKAIM file storage failed: %s", type(exc).__name__)
                raise HTTPException(503, "The file could not be stored. Try again shortly.") from None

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


status_router = APIRouter(prefix="/api/tekaim", tags=["tekaim"])


@status_router.get("/status")
def status(service: AccountService = Depends(get_service)):
    """Lets the website hide the module while it is off. Needs no login or database."""
    return {"enabled": service.settings.enabled, "offline": service.settings.enabled and service.settings.offline}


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


def get_profiles(service: AccountService = Depends(get_service)) -> ProfileService:
    return ProfileService(service.store)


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


# ── Profiles and consent ────────────────────────────────────────────────────

class ProfileBody(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    state: str = Field(max_length=100)
    district: str = Field(max_length=200)
    block: Optional[str] = Field(default=None, max_length=200)
    village: Optional[str] = Field(default=None, max_length=200)
    contributor_types: list[str] = Field(max_length=10)
    mfp_ids: list[int] = Field(max_length=200)
    years_experience: Optional[int] = None
    language: str = Field(max_length=100)
    contact: Optional[str] = Field(default=None, max_length=400)


class ConsentBody(BaseModel):
    collect: bool
    statement_version: str = Field(max_length=40)
    audience: str = Field(max_length=40)
    attribution: str = Field(max_length=40)
    use_in_answers: bool = False
    method: Optional[str] = Field(default=None, max_length=40)
    explained_in: str = Field(max_length=100)
    given_at: Optional[str] = Field(default=None, max_length=40)


class NewProfile(BaseModel):
    profile: ProfileBody
    consent: ConsentBody
    profile_id: Optional[str] = Field(default=None, max_length=36)


manager = require_role("expert", "coordinator")


def _options() -> dict:
    return {**as_dict(), "questionnaire_version": QUESTIONNAIRE_VERSION}


@router.get("/options")
def form_options(_: dict = Depends(current_user)):
    return _options()


@router.get("/profiles")
def list_profiles(user: dict = Depends(current_user), profiles: ProfileService = Depends(get_profiles)):
    return {"profiles": profiles.list(user)}


@router.post("/profiles", status_code=201)
def create_profile(
    body: NewProfile, user: dict = Depends(manager), profiles: ProfileService = Depends(get_profiles),
):
    return {"profile": profiles.create(user, body.profile.model_dump(), body.consent.model_dump(), profile_id=body.profile_id)}


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: str, user: dict = Depends(current_user), profiles: ProfileService = Depends(get_profiles)):
    return {"profile": profiles.get(user, profile_id)}


@router.put("/profiles/{profile_id}")
def update_profile(
    profile_id: str, body: ProfileBody,
    user: dict = Depends(manager), profiles: ProfileService = Depends(get_profiles),
):
    return {"profile": profiles.update(user, profile_id, body.model_dump())}


@router.post("/profiles/{profile_id}/consent")
def give_consent(
    profile_id: str, body: ConsentBody,
    user: dict = Depends(manager), profiles: ProfileService = Depends(get_profiles),
):
    return {"profile": profiles.give_consent(user, profile_id, body.model_dump())}


@router.post("/profiles/{profile_id}/withdraw")
def withdraw_consent(
    profile_id: str, user: dict = Depends(manager), profiles: ProfileService = Depends(get_profiles),
):
    return {"profile": profiles.withdraw(user, profile_id)}


@router.get("/offline/kit")
def offline_kit(
    response: Response, user: dict = Depends(manager), service: AccountService = Depends(get_service),
    profiles: ProfileService = Depends(get_profiles),
):
    """What a device needs to record an interview without internet. No answers, contacts, places or other people's records."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "user": {key: user[key] for key in ("user_id", "username", "display_name", "role")},
        "options": _options(), "questionnaire": template(),
        "materials": [{"mfp_id": i, "name": name} for i, name in service.store.all_material_names().items()],
        "profiles": [
            {**{key: p[key] for key in ("profile_id", "name", "mfp_ids", "materials", "contributor_types")},
             "consent": {"status": "given"}}
            for p in profiles.list(user) if p["consent"]["status"] == "given"
        ],
    }


# ── Contributions ───────────────────────────────────────────────────────────

class NewContribution(BaseModel):
    profile_id: str = Field(max_length=100)
    mfp_id: int
    roles: list[str] = Field(max_length=10)
    contribution_id: Optional[str] = Field(default=None, max_length=36)


class DraftBody(BaseModel):
    revision: int
    answers: dict = Field(max_length=100)
    restricted_sections: list[str] = Field(default_factory=list, max_length=20)
    operation_id: Optional[str] = Field(default=None, max_length=36)


def get_reviews(service: AccountService = Depends(get_service)) -> ReviewService:
    return ReviewService(service.store, LocalFiles(service.settings.media_dir))


@router.post("/contributions", status_code=201)
def create_contribution(
    body: NewContribution, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contribution": service.create(user, body.profile_id, body.mfp_id, body.roles, body.contribution_id)}


@router.get("/profiles/{profile_id}/contributions")
def list_contributions(
    profile_id: str, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contributions": service.list(user, profile_id)}


@router.get("/contributions/{contribution_id}")
def get_contribution(
    contribution_id: str, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contribution": service.get(user, contribution_id)}


@router.put("/contributions/{contribution_id}")
def save_contribution(
    contribution_id: str, body: DraftBody,
    user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contribution": service.save(
        user, contribution_id, body.revision, body.answers, body.restricted_sections, body.operation_id,
    )}


@router.delete("/contributions/{contribution_id}")
def delete_contribution(
    contribution_id: str, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    service.delete(user, contribution_id)
    return {"deleted": True}


# ── Media ───────────────────────────────────────────────────────────────────

class MediaChange(BaseModel):
    private: bool


@router.post("/contributions/{contribution_id}/media", status_code=201)
async def upload_media(
    contribution_id: str, request: Request, stage: str, private: bool = False, people_agreed: bool = False,
    upload_id: Optional[str] = Query(default=None, max_length=36),
    user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    """The body is the file itself. The caption is a header so it stays out of server access logs."""
    caption = unquote(request.headers.get("x-caption", ""))
    await run_in_threadpool(service.check_upload, user, contribution_id, stage, caption, people_agreed)
    temporary = service.files.temporary()
    try:
        with temporary.open("wb") as output:
            incoming = Incoming(output)
            async for chunk in request.stream():
                incoming.write(chunk)
        media = await run_in_threadpool(
            service.add_media, user, contribution_id, temporary, incoming, stage, caption, private, upload_id
        )
    finally:
        temporary.unlink(missing_ok=True)
    return {"media": media}


@router.get("/media/{media_id}")
def open_media(
    media_id: str, user: dict = Depends(require_role("expert", "coordinator", "reviewer")),
    service: ReviewService = Depends(get_reviews),
):
    media, path = service.open_media(user, media_id)
    return FileResponse(
        path, media_type=media["mime"], filename=f"maerii-{media['kind']}.{EXTENSIONS[media['mime']]}",
        content_disposition_type="attachment" if media["kind"] == "document" else "inline",
        headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.patch("/media/{media_id}")
def change_media(
    media_id: str, body: MediaChange,
    user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"media": service.set_media_private(user, media_id, body.private)}


@router.delete("/media/{media_id}")
def delete_media(
    media_id: str, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    service.delete_media(user, media_id)
    return {"deleted": True}


# ── Submitting and review ───────────────────────────────────────────────────

class SubmitBody(BaseModel):
    revision: int
    confirmed: bool = False


class DecisionBody(BaseModel):
    action: Literal["start", "verify", "return", "reject", "hold", "release"]
    revision: int
    note: str = Field(default="", max_length=4000)


reviewer = require_role("reviewer")


@router.get("/contributions/{contribution_id}/checks")
def check_contribution(
    contribution_id: str, user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"checks": service.check(user, contribution_id), "changes": service.draft_changes(user, contribution_id)}


class CorrectionBody(BaseModel):
    reason: str = Field(max_length=2000)


@router.post("/contributions/{contribution_id}/correction", status_code=201)
def correct_contribution(
    contribution_id: str, body: CorrectionBody,
    user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contribution": service.correct(user, contribution_id, body.reason)}


@router.post("/contributions/{contribution_id}/submit")
def submit_contribution(
    contribution_id: str, body: SubmitBody,
    user: dict = Depends(manager), service: ReviewService = Depends(get_reviews),
):
    return {"contribution": service.submit(user, contribution_id, body.revision, body.confirmed)}


@router.get("/reviews")
def review_queue(user: dict = Depends(reviewer), service: ReviewService = Depends(get_reviews)):
    return {"reviews": service.queue(user)}


@router.get("/reviews/{contribution_id}")
def open_review(contribution_id: str, user: dict = Depends(reviewer), service: ReviewService = Depends(get_reviews)):
    return {"review": service.review(user, contribution_id)}


@router.post("/reviews/{contribution_id}/decision")
def decide_review(
    contribution_id: str, body: DecisionBody,
    user: dict = Depends(reviewer), service: ReviewService = Depends(get_reviews),
):
    return service.decide(user, contribution_id, body.action, body.revision, body.note)


class ComparisonBody(BaseModel):
    decision: Literal["distinct", "duplicate", "unresolved"]
    note: str = Field(max_length=4000)
    basis: str = Field(max_length=300)
    revision: int = Field(ge=0)


@router.post("/reviews/{contribution_id}/comparisons/{other_id}")
def decide_comparison(
    contribution_id: str, other_id: str, body: ComparisonBody, user: dict = Depends(reviewer),
    service: ReviewService = Depends(get_reviews),
):
    service.compare_with(user, contribution_id, other_id, body.decision, body.note, body.basis, body.revision)
    return {"review": service.review(user, contribution_id)}


class RequestBody(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


@router.post("/reviews/{contribution_id}/request")
def request_correction(
    contribution_id: str, body: RequestBody, user: dict = Depends(reviewer),
    service: ReviewService = Depends(get_reviews),
):
    service.review(user, contribution_id)  # refuses what this reviewer may not see
    FeedbackService(service.store).request_correction(user, contribution_id, body.note.strip())
    return {"requested": True}


# ── Feedback on answers ─────────────────────────────────────────────────────

class FeedbackTarget(BaseModel):
    kind: Literal["expert", "published"]
    contribution_id: Optional[str] = Field(default=None, max_length=100)
    version: Optional[int] = Field(default=None, ge=1)
    passage_id: Optional[str] = Field(default=None, max_length=100, pattern=r"^[a-z_]+:(single|\d{1,4})$")
    label: Optional[str] = Field(default=None, max_length=300)
    link: Optional[str] = Field(default=None, max_length=2000)
    title: Optional[str] = Field(default=None, max_length=1000)


class FeedbackBody(BaseModel):
    mfp_id: int
    topic: str = Field(max_length=50)
    kind: Literal["interpretation", "attribution", "outdated", "privacy", "missing", "experience"]
    comment: str = Field(max_length=2000)
    target: Optional[FeedbackTarget] = None
    chosen_by_ai: bool = False


class FeedbackDecision(BaseModel):
    action: Literal["start", "resolve", "dismiss", "reopen", "identify"]
    outcome: Optional[Literal["excluded", "correction", "held", "new_account"]] = None
    passage_id: Optional[str] = Field(default=None, max_length=100)
    note: str = Field(default="", max_length=2000)


reporter = require_role("expert", "coordinator", "reviewer")


@router.post("/feedback", status_code=201)
def report_answer(body: FeedbackBody, user: dict = Depends(reporter), service: AccountService = Depends(get_service)):
    data = {**body.__dict__, "target": body.target.__dict__ if body.target else None}
    return {"feedback": FeedbackService(service.store).report(user, data)}


@router.get("/feedback")
def list_feedback(user: dict = Depends(reporter), service: AccountService = Depends(get_service)):
    return {"feedback": FeedbackService(service.store).list(user)}


@router.post("/feedback/{feedback_id}/decision")
def decide_feedback(
    feedback_id: str, body: FeedbackDecision, user: dict = Depends(reviewer), service: AccountService = Depends(get_service),
):
    return {"feedback": FeedbackService(service.store).decide(user, feedback_id, body.action, body.outcome, body.note, body.passage_id)}


# ── Questions (open to everyone; only public, permitted knowledge is used) ──

class Question(BaseModel):
    mfp_id: int
    question: str = Field(max_length=1000)


@lru_cache(maxsize=4)
def _ask_service(service: AccountService) -> AskService:
    return AskService(service.store, service.settings.daily_questions)


def get_ask(service: AccountService = Depends(get_service)) -> AskService:
    return _ask_service(service)


@router.post("/ask")
def ask(body: Question, response: Response, service: AskService = Depends(get_ask)):
    response.headers["Cache-Control"] = "no-store"
    return service.ask(body.mfp_id, body.question)


# ── Local knowledge in Overview, What to Make and Market Prices (open to everyone) ──

@router.get("/evidence/{mfp_id}")
def evidence_for_page(
    mfp_id: int, view: Literal["overview", "making", "market"], request: Request, response: Response,
    service: AccountService = Depends(get_service),
):
    response.headers["Cache-Control"] = "no-store"
    user = service.current_user(request.cookies.get(COOKIE))
    # Reviewers get a link from each observation to the full account behind it.
    return {**local_evidence(service.store, mfp_id, view), "can_open": bool(user and user["role"] == "reviewer")}
