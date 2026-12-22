"""Settings from environment variables (all FRAME_*, plus IMMICH_URL and IMMICH_API_KEY).

Changing one needs the container recreated (`docker compose up -d`), not just restarted.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from .fileutil import atomic_write

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
FRAME_PORT = 8780  # the port the frame listens on inside the container
# Managed setting name -> its env var (only these can be overridden from the admin UI).
MANAGED_ENV = {
    "album": "FRAME_ALBUM", "interval_s": "FRAME_INTERVAL_S", "on_this_day": "FRAME_ON_THIS_DAY",
    "show_details": "FRAME_SHOW_DETAILS", "show_clock": "FRAME_SHOW_CLOCK", "clock_24h": "FRAME_CLOCK_24H", "night": "FRAME_NIGHT",
    "night_start": "FRAME_NIGHT_START", "night_end": "FRAME_NIGHT_END",
}
MIN_TOKEN = 16


class ConfigError(ValueError):
    """A setting is missing or wrong. The message says which one and what to do."""


@dataclass(frozen=True)
class Config:
    immich_url: str
    immich_api_key: str
    album: str = "Frame"
    interval_s: int = 10
    on_this_day: bool = True  # photos taken on today's date in earlier years come first
    show_details: bool = True  # place and date under the photo
    show_clock: bool = True  # the clock and date on the frame
    clock_24h: bool = False
    night: bool = True  # between night_start and night_end: no photos, a dim clock only
    night_start: str = "22:00"
    night_end: str = "06:00"
    data_dir: Path = Path("/data")
    token: str | None = None  # from FRAME_TOKEN; when unset one is made and kept in data_dir
    log_level: str = "info"
    log_format: str = "console"
    request_timeout_s: float = 20.0
    env_set: frozenset[str] = frozenset()  # managed settings whose env var is non-empty (they beat nothing stored, lose to the admin UI)
    admin: bool = True  # FRAME_ADMIN
    admin_port: int = 8781  # FRAME_ADMIN_PORT, inside the container
    admin_password: str | None = None  # FRAME_ADMIN_PASSWORD, only used to create the first account
    admin_secure_cookie: bool = False  # FRAME_ADMIN_SECURE_COOKIE: mark the session cookie Secure (HTTPS only)

    @property
    def token_file(self) -> Path:
        return self.data_dir / "frame-token"


def _flag(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key, "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{key} must be true or false, got {env[key]!r}.")


def _hhmm(env: Mapping[str, str], key: str, default: str) -> str:
    raw = env.get(key, "").strip() or default
    if not HHMM.match(raw):
        raise ConfigError(f"{key} must be a 24-hour time like 22:00, got {raw!r}.")
    return raw


def from_env(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    url = env.get("IMMICH_URL", "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise ConfigError("IMMICH_URL must be set, for example http://192.168.0.10:2283 (no /api at the end).")
    if url.endswith("/api"):
        url = url[: -len("/api")]
    key = env.get("IMMICH_API_KEY", "").strip()
    if not key:
        raise ConfigError("IMMICH_API_KEY must be set (Immich > Account settings > API keys).")
    try:
        interval = int(env.get("FRAME_INTERVAL_S", "").strip() or 10)
    except ValueError:
        raise ConfigError("FRAME_INTERVAL_S must be a whole number of seconds from 5 to 600.") from None
    if not 5 <= interval <= 600:
        raise ConfigError("FRAME_INTERVAL_S must be a whole number of seconds from 5 to 600.")
    token = env.get("FRAME_TOKEN", "").strip() or None
    if token is not None and (len(token) < MIN_TOKEN or not re.fullmatch(r"[A-Za-z0-9_-]+", token)):
        raise ConfigError(f"FRAME_TOKEN must be at least {MIN_TOKEN} letters, digits, - or _ (or leave it empty).")
    level = (env.get("FRAME_LOG_LEVEL", "").strip() or "info").lower()
    if level not in ("verbose", "debug", "info", "log", "warn", "error"):
        raise ConfigError("FRAME_LOG_LEVEL must be one of verbose, debug, log, warn, error.")
    fmt = (env.get("FRAME_LOG_FORMAT", "").strip() or "console").lower()
    if fmt not in ("console", "json"):
        raise ConfigError("FRAME_LOG_FORMAT must be console or json.")
    try:
        admin_port = int(env.get("FRAME_ADMIN_PORT", "").strip() or 8781)
    except ValueError:
        raise ConfigError("FRAME_ADMIN_PORT must be a port number from 1024 to 65535.") from None
    if not 1024 <= admin_port <= 65535:
        raise ConfigError("FRAME_ADMIN_PORT must be a port number from 1024 to 65535.")
    if admin_port == FRAME_PORT:
        raise ConfigError(f"FRAME_ADMIN_PORT must differ from the frame port {FRAME_PORT}.")
    env_set = frozenset(name for name, var in MANAGED_ENV.items() if env.get(var, "").strip())
    return Config(
        immich_url=url,
        immich_api_key=key,
        album=env.get("FRAME_ALBUM", "").strip() or "Frame",
        interval_s=interval,
        on_this_day=_flag(env, "FRAME_ON_THIS_DAY", True),
        show_details=_flag(env, "FRAME_SHOW_DETAILS", True),
        show_clock=_flag(env, "FRAME_SHOW_CLOCK", True),
        clock_24h=_flag(env, "FRAME_CLOCK_24H", False),
        night=_flag(env, "FRAME_NIGHT", True),
        night_start=_hhmm(env, "FRAME_NIGHT_START", "22:00"),
        night_end=_hhmm(env, "FRAME_NIGHT_END", "06:00"),
        data_dir=Path(env.get("FRAME_DATA_DIR", "").strip() or "/data"),
        token=token,
        log_level=level,
        log_format=fmt,
        env_set=env_set,
        admin=_flag(env, "FRAME_ADMIN", True),
        admin_port=admin_port,
        admin_password=env.get("FRAME_ADMIN_PASSWORD", "") or None,  # not stripped: spaces may be part of a password
        admin_secure_cookie=_flag(env, "FRAME_ADMIN_SECURE_COOKIE", False),
    )


def load_token(config: Config) -> tuple[str, str]:
    """The frame link token and where it came from: 'env', 'file' or 'new' (just made, shown once)."""
    if config.token:
        return config.token, "env"
    path = config.token_file
    if path.is_file():
        stored = path.read_text(encoding="utf-8").strip()
        if len(stored) >= MIN_TOKEN:
            return stored, "file"
    return new_token(config), "new"


def new_token(config: Config) -> str:
    """Make and keep a fresh token (the old link stops working)."""
    token = secrets.token_urlsafe(24)
    config.data_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(config.token_file, token + "\n")
    return token
