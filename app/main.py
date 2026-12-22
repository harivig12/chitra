"""The Chitra web app: a slideshow page for an old tablet, served from your own Immich.

Every frame route (/, /frame, /frame/next, /frame/img) follows one access rule: Open_Mode, an
allow-listed device IP, or the old link token (?k=...). It reads one album's photos, resized, and
nothing else. All routes are GET and read-only.
"""

from __future__ import annotations

import html
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .access import decide_access
from .config import FRAME_PORT, Config, ConfigError, from_env
from .frame import Frame, FrameError
from .immich import Immich, ImmichError
from .state import AppState, build_state

HERE = Path(__file__).parent
log = logging.getLogger("chitra")

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
)
LEVELS = {"verbose": 5, "debug": logging.DEBUG, "info": logging.INFO, "log": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"time": self.formatTime(record), "level": record.levelname.lower(), "name": record.name, "message": record.getMessage()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def setup_logging(config: Config) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        _JsonFormatter() if config.log_format == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(LEVELS[config.log_level])
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its request lines include Immich URLs


def _page(name: str, **values: str) -> str:
    text = (HERE / "templates" / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"__{key.upper()}__", html.escape(value, quote=True))
    return text


def security_headers(response: Response, path: str) -> Response:
    """The headers every page of both apps carries (the admin app shares this)."""
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if not path.startswith("/static/") and "Cache-Control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


def peer_ip(request: Request) -> str | None:
    """The TCP peer of the connection. Forwarding headers are never read: anyone could send them."""
    client = request.scope.get("client")
    return client[0] if client else None


def create_app(
    config: Config | None = None, immich: Immich | None = None, token: str | None = None, state: AppState | None = None
) -> FastAPI:
    """The frame app (port 8780). `immich` and `token` are given by tests; in production both come from the environment.

    `run()` passes one `state` shared with the admin app; it then also closes it (the app only closes what it built).
    """
    config = config or from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if state is not None:
            app.state.shared = state
            await _startup_report(config, state)
            yield
            return
        client = immich or Immich(config.immich_url, config.immich_api_key, config.request_timeout_s)
        built = build_state(config, client, token)
        app.state.shared = built
        await _startup_report(config, built)
        try:
            yield
        finally:
            await built.frame.close()
            await client.close()

    app = FastAPI(title="Chitra", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if request.url.path.startswith("/static/admin"):  # admin assets are served on the admin port only
            return security_headers(Response(status_code=404), request.url.path)
        return security_headers(await call_next(request), request.url.path)

    def check(request: Request, k: str, what: str):
        """One access rule for every frame route. Returns (Access, shared state)."""
        state = request.app.state.shared
        e = state.settings.effective()
        who = peer_ip(request)
        access = decide_access(who, allow_list=e.allow_list, open_mode=e.open_mode, token=state.token.get(), given=k or None)
        if not access.allowed:
            log.warning("Frame %s refused for %s: %s.", what, who or "?", access.reason)
        return access, who

    def denied_page(request: Request, who: str | None) -> Response:
        admin = f"http://{request.url.hostname or '<this-server>'}:{request.app.state.shared.config.admin_port}" if config.admin else "(the admin page is switched off)"
        return HTMLResponse(_page("denied.html", version=__version__, ip=who or "unknown", admin=admin), status_code=403)

    def frame_html(request: Request, k: str, what: str) -> Response:
        access, who = check(request, k, what)
        if not access.allowed:
            return denied_page(request, who)
        log.info("Frame page opened from %s (%s).", who or "?", access.via)
        # The page starts with the saved settings, so night mode (on or off) is right before any
        # photo is fetched. _page escapes the JSON for the attribute; no inline script (CSP).
        e = request.app.state.shared.settings.effective()
        cfg = {"interval_s": e.interval_s, "clock_24h": e.clock_24h, "show_clock": e.show_clock, "night": e.night, "night_start": e.night_start, "night_end": e.night_end}
        return HTMLResponse(_page("frame.html", token=k if access.via == "token" else "", version=__version__, cfg=json.dumps(cfg)))

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/", response_class=HTMLResponse)
    async def root(request: Request, k: str = "") -> Response:
        return frame_html(request, k, "page")

    @app.get("/frame", response_class=HTMLResponse)
    async def frame_page(request: Request, k: str = "") -> Response:
        return frame_html(request, k, "page")

    @app.get("/frame/next")
    async def frame_next(request: Request, k: str = "", w: int = 1024, h: int = 768) -> Response:
        """The next slide for a w x h screen (the page sends its own size; the shape decides pairing)."""
        access, _ = check(request, k, "photo")
        if not access.allowed:
            return JSONResponse({"error": "This device is not allowed to show the frame. Open the frame address again to see why."}, status_code=403)
        try:
            photo = await request.app.state.shared.frame.next_photo(w, h)
        except FrameError as exc:
            log.warning("No photo: %s", exc)
            return JSONResponse({"error": str(exc)}, status_code=503)
        log.log(5, "Next photo %s (on this day: %s).", photo["id"], photo["on_this_day"])
        return JSONResponse(photo)

    @app.get("/frame/img/{slide_id}")
    async def frame_image(request: Request, slide_id: str, k: str = "", w: int = 1024, h: int = 768) -> Response:
        """One composed slide. `slide_id` is "<id>" or "<idA>+<idB>"; the page sends the '+' as %2B,
        which the router decodes; a literal '+' in a path is not a space, so both forms work."""
        access, _ = check(request, k, "image")
        if not access.allowed:
            return Response(status_code=403)
        try:
            data = await request.app.state.shared.frame.image(slide_id, w, h)
        except KeyError:
            return Response(status_code=404)
        except (FrameError, OSError, ValueError) as exc:  # Immich down, or no preview Pillow can read
            log.warning("Image %s not read: %s", slide_id, exc)
            return Response(status_code=503)
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    return app


async def _startup_report(config: Config, state: AppState) -> None:
    """Say what was found and used, so a wrong setting shows up in the first lines of the log."""
    immich, frame = state.immich, state.frame
    token = state.token.get()
    origin = state.token.origin
    log.info("Chitra %s. Immich %s, album \u201c%s\u201d, %ss per photo.", __version__, config.immich_url, config.album, config.interval_s)
    log.info(
        "On this day first: %s. Night mode: %s (%s to %s). Data dir: %s.",
        "on" if config.on_this_day else "off", "on" if config.night else "off", config.night_start, config.night_end, config.data_dir,
    )
    e = state.settings.effective()
    people = f"{len(e.people)} ({e.people_mode})" if e.people else "none"
    dates = f"{e.date_from or 'any'} to {e.date_to or 'any'}"
    log.info(
        "Settings file %s: %s. People filter: %s. Dates: %s. Allowed device IPs: %d. Hidden photos: %d. Open mode: %s.",
        state.settings.path, state.settings.status, people, dates, len(e.allow_list), len(e.hidden_photos), "ON (any device may open the frame)" if e.open_mode else "off",
    )
    log.info("Frame address: http://<this-server>:%s/ (port 8780 inside the container).", "8780")
    if config.admin:
        if not state.admin.path.exists():  # run() normally did this before the servers started
            state.admin.ensure(config.admin_password)
        log.info(
            "Admin page: http://<this-server>:<FRAME_ADMIN_PORT, default 8781>/ . Admin account %s (user 'admin'%s).",
            state.admin.status, ", password must be changed at first sign-in" if state.admin.must_change() else "",
        )
    else:
        log.info("Admin page is switched off (FRAME_ADMIN=false).")
    if origin == "new":
        # Shown once, only because this process just made it; later use `python -m app.cli link`.
        log.warning("Made a new frame link token: %s . Open http://<this-server>:8780/ on the tablet (allow its IP in the admin page), or use the old link http://<this-server>:8780/frame?k=%s .", token, token)
    else:
        log.info("Frame link token read from %s. Show the link with: docker exec chitra python -m app.cli link", "FRAME_TOKEN" if origin == "env" else str(config.token_file))
    started = time.monotonic()
    try:
        version = await immich.ping()
        album = await frame.album_id()
        log.info("Immich %s reachable; album found (%.1f s).", version, time.monotonic() - started)
    except (ImmichError, FrameError) as exc:
        log.warning("Not ready yet: %s The frame will keep trying.", exc)


def _quiet_server_class():
    """uvicorn.Server whose own signal capture is off, so one handler of ours stops both servers.
    See docs/diagnosis/2026-12-10-uvicorn-two-servers.md."""
    import contextlib

    import uvicorn

    class QuietServer(uvicorn.Server):
        @contextlib.contextmanager
        def capture_signals(self):
            yield

    return QuietServer


async def _serve_both(config: Config, frame_port: int, host: str) -> int:
    """Run the frame server and (unless FRAME_ADMIN=false) the admin server in this loop. Returns the exit code."""
    import asyncio
    import signal

    import uvicorn

    from .admin import create_admin_app

    Quiet = _quiet_server_class()
    client = Immich(config.immich_url, config.immich_api_key, config.request_timeout_s)
    state = build_state(config, client)
    if config.admin:
        # Before either port opens, so the admin page never answers without an account.
        state.admin.ensure(config.admin_password)
    apps = [(frame_port, create_app(config, state=state))]
    if config.admin:
        apps.append((config.admin_port, create_admin_app(state)))
    servers = [
        Quiet(uvicorn.Config(app, host=host, port=port, proxy_headers=False, log_config=None, access_log=False))
        for port, app in apps
    ]
    stopping = False
    failed = False

    def stop() -> None:
        nonlocal stopping
        stopping = True
        for s in servers:
            s.should_exit = True

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop)

    async def run_one(server, port: int) -> None:
        nonlocal failed
        try:
            await server.serve()
        except SystemExit:  # uvicorn exits this way when it cannot bind or its lifespan fails
            log.error("The server on port %d could not start (is the port already in use?). Stopping.", port)
            failed = True
            stop()
            return
        if not stopping:  # one server ended by itself: stop the other and report failure
            log.error("The server on port %d stopped unexpectedly. Stopping.", port)
            failed = True
            stop()

    try:
        await asyncio.gather(*(run_one(s, p) for s, (p, _) in zip(servers, apps)))
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)
        await state.frame.close()
        await client.close()
    return 1 if failed else 0


def run(frame_port: int = FRAME_PORT, host: str = "0.0.0.0") -> None:  # pragma: no cover - the container entrypoint
    import asyncio

    try:
        config = from_env()
    except ConfigError as exc:
        print(f"Chitra can't start: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    setup_logging(config)
    raise SystemExit(asyncio.run(_serve_both(config, frame_port, host)))


if __name__ == "__main__":  # pragma: no cover
    run()
