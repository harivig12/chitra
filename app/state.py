"""What the frame app and the admin app share inside one process."""

from __future__ import annotations

import logging
import secrets
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .auth import AdminAccount, LoginThrottle, SessionStore
from .config import MIN_TOKEN, Config
from .fileutil import atomic_write
from .settings import SettingsStore

if TYPE_CHECKING:
    from .frame import Frame
    from .immich import Immich

log = logging.getLogger("chitra")


class TokenHolder:
    """The frame link token. FRAME_TOKEN wins; otherwise `<data>/frame-token`, re-read when its mtime changes
    (so `python -m app.cli link --new` in another process takes effect without a restart)."""

    def __init__(self, config: Config, given: str | None = None) -> None:
        self._config = config
        self._given = given or config.token or None
        self._lock = threading.Lock()
        self._sig: tuple[int, int] | None = None
        self._value = ""
        self.origin = "env" if self._given else "file"

    def _stat(self) -> tuple[int, int] | None:
        try:
            st = self._config.token_file.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def get(self) -> str:
        if self._given:
            return self._given
        with self._lock:
            sig = self._stat()
            if sig != self._sig or not self._value:
                self._sig = sig
                text = ""
                if sig is not None:
                    try:
                        text = self._config.token_file.read_text(encoding="utf-8").strip()
                    except OSError:
                        text = ""
                if len(text) >= MIN_TOKEN:
                    self._value = text
                else:
                    self._value = self._make()
                    self.origin = "new"
            return self._value

    def _make(self) -> str:
        token = secrets.token_urlsafe(24)
        self._config.data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(self._config.token_file, token + "\n")
        self._sig = self._stat()
        return token

    def make_new(self) -> str:
        """Replace the token (the old link stops working). Not possible when FRAME_TOKEN is set."""
        if self._given:
            raise ValueError("The link token is set by FRAME_TOKEN in .env; change it there.")
        with self._lock:
            self._value = self._make()
            self.origin = "new"
            return self._value


@dataclass
class AppState:
    config: Config
    settings: SettingsStore
    admin: AdminAccount
    sessions: SessionStore
    throttle: LoginThrottle
    token: TokenHolder
    immich: "Immich"
    frame: "Frame"


def build_state(config: Config, immich: "Immich", token: str | None = None) -> AppState:
    from .frame import Frame

    settings = SettingsStore(config)
    admin = AdminAccount(config.data_dir / "admin.json")
    return AppState(
        config=config, settings=settings, admin=admin, sessions=SessionStore(admin), throttle=LoginThrottle(),
        token=TokenHolder(config, token), immich=immich, frame=Frame(immich, settings.effective),
    )
