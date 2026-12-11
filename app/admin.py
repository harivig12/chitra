"""The admin app (its own port, 8781): sign-in, sessions, CSRF, settings, albums, people and the frame link token.

It is a separate FastAPI app built by `create_admin_app(state)` from the AppState the frame app uses, so a
saved setting is seen by the frame at its next photo. Secrets (API key, passwords, hashes, session ids, the
token except the one-time link the admin asks for) are never logged or returned.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import math
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import FRAME_PORT
from .immich import PEOPLE_403, ImmichError
from .settings import ENV_ONLY, FIELDS, UUID, SettingsInvalid
from .state import AppState

log = logging.getLogger("chitra")

HERE = Path(__file__).parent
STATIC = HERE / "admin_static"
COOKIE = "frame_admin"
COOKIE_MAX_AGE = 7 * 86400
UNSAFE = frozenset({"POST", "PUT", "DELETE"})
VIEWS = ("signin", "password", "admin")


class Deny(Exception):
    """An answer to send instead of running the route."""

    def __init__(self, status: int, error: str, headers: dict[str, str] | None = None, **extra: object) -> None:
        self.status, self.error, self.headers, self.extra = status, error, headers or {}, extra


def clean_username(value: object) -> str:
    """User text for the log: control characters removed, at most 32 characters."""
    text = value if isinstance(value, str) else ""
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp"))[:32]


def _bracket(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def frame_address(request: Request) -> str:
    return f"http://{_bracket(request.url.hostname or '<this-server>')}:{FRAME_PORT}"


def check_origin(request: Request) -> None:
    """If an Origin header is sent, its host must be the Host this request was made to."""
    origin = request.headers.get("origin")
    if origin is not None and urlparse(origin).netloc.lower() != request.headers.get("host", "").lower():
        log.warning("Admin request refused from %s: Origin does not match Host.", _peer(request))
        raise Deny(403, "csrf")


def _peer(request: Request) -> str:
    client = request.scope.get("client")  # the TCP peer; forwarding headers are never read
    return client[0] if client else "unknown"


async def json_body(request: Request) -> dict:
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise Deny(415, "Send the body as application/json.")
    try:
        body = await request.json()
    except ValueError:
        raise Deny(400, "The body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise Deny(400, "The body must be a JSON object.")
    return body


def guard(allow_change: bool = False):
    """Dependency: a live session, plus Origin and CSRF checks on POST/PUT/DELETE, plus the forced password change."""

    async def dep(request: Request):
        state: AppState = request.app.state.shared
        sid = request.cookies.get(COOKIE)
        session = state.sessions.get(sid)
        if session is None:
            raise Deny(401, "sign_in_required")
        if request.method in UNSAFE:
            check_origin(request)
            sent = request.headers.get("x-csrf-token", "")
            if not hmac.compare_digest(sent.encode(), session.csrf.encode()):
                log.warning("Admin request refused from %s: missing or wrong CSRF token.", _peer(request))
                raise Deny(403, "csrf")
        if not allow_change and state.admin.must_change():
            raise Deny(403, "password_change_required")
        request.state.sid = sid
        return session

    return dep


def create_admin_app(state: AppState) -> FastAPI:
    from .main import peer_ip, security_headers  # late: main will import this module to start the admin server

    app = FastAPI(title="Chitra admin", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.shared = state
    app.mount("/brand", StaticFiles(directory=HERE / "static"), name="brand")  # logo and icons shared with the frame
    app.mount("/admin-assets", StaticFiles(directory=STATIC), name="admin-assets")
    secure = state.config.admin_secure_cookie

    def set_cookie(response: Response, sid: str) -> None:
        # Not Secure unless asked: the admin page is normally plain http on the home network.
        response.set_cookie(COOKIE, sid, max_age=COOKIE_MAX_AGE, httponly=True, samesite="strict", secure=secure, path="/")

    @app.exception_handler(Deny)
    async def denied(_: Request, exc: Deny) -> JSONResponse:
        return JSONResponse({"error": exc.error, **exc.extra}, status_code=exc.status, headers=exc.headers)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        sid = getattr(request.state, "sid", None)
        if sid and "set-cookie" not in response.headers:
            set_cookie(response, sid)  # an authenticated request keeps the session alive
        return security_headers(response, request.url.path)

    # ---- pages ----------------------------------------------------------------------------

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/", response_class=HTMLResponse)
    async def page(request: Request) -> Response:
        session = state.sessions.get(request.cookies.get(COOKIE))
        view = "signin" if session is None else "password" if state.admin.must_change() else "admin"
        text = (STATIC / "admin.html").read_text(encoding="utf-8").replace("__VIEW__", view)
        return HTMLResponse(text)

    # ---- sign-in, sign-out, password ---------------------------------------------------------

    @app.post("/api/signin")
    async def signin(request: Request) -> Response:
        check_origin(request)
        ip = peer_ip(request) or "unknown"
        body = await json_body(request)
        username, password = body.get("username"), body.get("password")
        name = clean_username(username)
        left = state.throttle.is_locked(ip)
        if left:
            minutes = max(1, math.ceil(left / 60))
            log.warning("Admin sign-in from %s as %s: locked out, %d min left.", ip, name, minutes)
            raise Deny(429, f"Too many attempts. Try again in {minutes} minutes.", {"Retry-After": str(math.ceil(left))})
        if not isinstance(username, str) or not isinstance(password, str):
            raise Deny(400, "Send a username and a password.")
        ok = await asyncio.to_thread(state.admin.verify, username, password)  # always hashes: same cost either way
        if not ok:
            state.throttle.record_failure(ip)
            user_known = hmac.compare_digest(username.encode(), state.admin.username.encode())
            log.warning("Admin sign-in from %s as %s: %s.", ip, name, "wrong password" if user_known else "unknown user")
            raise Deny(401, "The username or password is wrong.")
        state.throttle.record_success(ip)
        sid, session = state.sessions.create(ip)
        must_change = state.admin.must_change()
        log.info("Admin sign-in from %s as %s: signed in%s.", ip, name, " (must change password)" if must_change else "")
        response = JSONResponse({"csrf": session.csrf, "must_change": must_change})
        set_cookie(response, sid)
        return response

    @app.post("/api/signout")
    async def signout(request: Request, session=Depends(guard(allow_change=True))) -> Response:
        state.sessions.end(request.state.sid)
        log.info("Admin signed out from %s.", _peer(request))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict", secure=secure)
        return response

    @app.get("/api/session")
    async def session_info(request: Request, session=Depends(guard(allow_change=True))) -> dict:
        return {"user": state.admin.username, "csrf": session.csrf, "must_change": state.admin.must_change(),
                "client_ip": peer_ip(request), "frame_address": frame_address(request)}

    @app.post("/api/password")
    async def password(request: Request, session=Depends(guard(allow_change=True))) -> dict:
        ip = peer_ip(request) or "unknown"
        left = state.throttle.is_locked(ip)
        if left:
            minutes = max(1, math.ceil(left / 60))
            raise Deny(429, f"Too many attempts. Try again in {minutes} minutes.")
        body = await json_body(request)
        current, new = body.get("current"), body.get("new")
        if not isinstance(current, str) or not isinstance(new, str):
            raise Deny(400, "Send the current and the new password.")
        try:
            await asyncio.to_thread(state.admin.change_password, current, new)
        except ValueError as exc:
            if "wrong" in str(exc):
                state.throttle.record_failure(ip)
            log.warning("Admin password change from %s refused: %s", ip, exc)
            raise Deny(400, str(exc)) from None
        state.sessions.end_others(request.state.sid)
        log.info("Admin password changed from %s; other sessions ended.", ip)
        return {"ok": True}

    # ---- settings ---------------------------------------------------------------------------

    def settings_doc() -> dict:
        e = state.settings.effective()
        values = {f: list(v) if isinstance(v, tuple) else v for f in FIELDS for v in [getattr(e, f)]}
        return {"values": values, "sources": dict(e.sources), "env_only": sorted(ENV_ONLY),
                "status": state.settings.status}

    def save_failed(exc: OSError) -> Deny:
        reason = exc.strerror or type(exc).__name__
        log.error("Could not save settings: %s", reason)
        return Deny(500, f"Could not save settings: {reason}")

    @app.get("/api/settings")
    async def get_settings(_=Depends(guard())) -> dict:
        return settings_doc()

    @app.put("/api/settings")
    async def put_settings(request: Request, _=Depends(guard())) -> Response:
        body = await json_body(request)
        try:
            await asyncio.to_thread(state.settings.update, body)
        except SettingsInvalid as exc:
            return JSONResponse({"errors": exc.errors}, status_code=400)
        except OSError as exc:
            raise save_failed(exc) from None
        return JSONResponse(settings_doc())

    @app.delete("/api/settings/{name}")
    async def reset_setting(name: str, _=Depends(guard())) -> Response:
        try:
            await asyncio.to_thread(state.settings.reset, name)
        except SettingsInvalid as exc:
            return JSONResponse({"errors": exc.errors}, status_code=400)
        except OSError as exc:
            raise save_failed(exc) from None
        return JSONResponse(settings_doc())

    # ---- Immich lookups -----------------------------------------------------------------------

    @app.get("/api/albums")
    async def albums(_=Depends(guard())) -> list:
        try:
            return await state.immich.albums()
        except ImmichError as exc:
            raise Deny(502, str(exc)) from None

    @app.get("/api/people")
    async def people(_=Depends(guard())) -> dict:
        try:
            found = await state.immich.people()
        except ImmichError as exc:
            if str(exc) != PEOPLE_403:
                raise Deny(502, str(exc)) from None
            return {"people": [], "missing": [], "error": str(exc)}
        known = {p["id"] for p in found}
        missing = [i for i in state.settings.effective().people if i not in known]
        return {"people": found, "missing": missing, "error": None}

    @app.get("/api/people/{person_id}/thumbnail")
    async def person_thumbnail(person_id: str, _=Depends(guard())) -> Response:
        if not UUID.match(person_id):
            raise Deny(404, "not_found")
        try:
            data = await state.immich.person_thumbnail(person_id.lower())
        except ImmichError as exc:
            raise Deny(502, str(exc)) from None
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    # ---- frame link token ---------------------------------------------------------------------

    def link(request: Request, token: str) -> str:
        return f"{frame_address(request)}/frame?k={token}"

    @app.get("/api/token")
    async def token_info(request: Request, _=Depends(guard())) -> dict:
        return {"masked_link": link(request, "\u2022" * 12), "can_change": state.token.origin != "env"}

    @app.post("/api/token/show")
    async def token_show(request: Request, _=Depends(guard())) -> dict:
        return {"link": link(request, state.token.get())}

    @app.post("/api/token/new")
    async def token_new(request: Request, _=Depends(guard())) -> dict:
        try:
            token = await asyncio.to_thread(state.token.make_new)
        except ValueError as exc:
            raise Deny(409, str(exc)) from None
        except OSError as exc:
            raise Deny(500, f"Could not save the token: {exc.strerror or type(exc).__name__}") from None
        log.info("New frame link token made.")
        return {"link": link(request, token)}

    return app
