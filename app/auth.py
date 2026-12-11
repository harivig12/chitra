"""Admin sign-in building blocks: password hashing, the failed-login throttle, the account file and sessions.

Standard library only. Nothing here logs or returns a password, a hash or a session id, except the one
generated first password that `AdminAccount.ensure` hands back (and logs once, as the requirements allow).
"""
from __future__ import annotations
import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .fileutil import atomic_write, locked

log = logging.getLogger(__name__)

SCRYPT_N = 2**14  # tests may lower this; stored hashes carry their own n, r, p
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
KEY_BYTES = 32
SESSION_IDLE_S = 7 * 86400
MIN_PASSWORD_LEN = 8


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    # maxmem is set above scrypt's 32 MiB default so a stored hash with a larger n still verifies
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=KEY_BYTES,
                          maxmem=256 * 1024 * 1024)


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """`scrypt$n$r$p$<b64 salt>$<b64 key>`."""
    salt = os.urandom(SALT_BYTES) if salt is None else salt
    key = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    """True only for the right password. Any malformed or unsupported hash is simply False."""
    try:
        scheme, n, r, p, salt_b64, key_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        if n < 2 or n & (n - 1) or not 1 <= r <= 32 or not 1 <= p <= 16 or n > 2**20:
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        want = base64.b64decode(key_b64, validate=True)
        if not salt or len(want) != KEY_BYTES:
            return False
        got = _scrypt(password, salt, n, r, p)
    except (ValueError, TypeError, binascii.Error, AttributeError, MemoryError):
        return False
    return hmac.compare_digest(got, want)


class LoginThrottle:
    """Per-IP lock after repeated failures. Time comes from an injected clock so tests never sleep."""

    MAX_FAILS = 5
    WINDOW_S = 900
    LOCK_S = 900
    MAX_TRACKED = 1024

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        # ip -> [failure times, locked_until]; ordered by last use so the oldest is dropped first
        self._ips: OrderedDict[str, list] = OrderedDict()

    def is_locked(self, ip: str) -> float:
        """Seconds left on the lock, 0 when the IP may try."""
        entry = self._ips.get(ip)
        if entry is None:
            return 0
        left = entry[1] - self._clock()
        return left if left > 0 else 0

    def record_failure(self, ip: str) -> None:
        if self.is_locked(ip):
            return  # refused attempts are not counted and do not extend the lock
        now = self._clock()
        entry = self._ips.setdefault(ip, [[], 0.0])
        self._ips.move_to_end(ip)
        entry[0] = [t for t in entry[0] if now - t < self.WINDOW_S]
        entry[0].append(now)
        if len(entry[0]) >= self.MAX_FAILS:
            entry[0] = []
            entry[1] = now + self.LOCK_S
        while len(self._ips) > self.MAX_TRACKED:
            self._ips.popitem(last=False)

    def record_success(self, ip: str) -> None:
        if not self.is_locked(ip):
            self._ips.pop(ip, None)


def session_expired(last_seen: float, now: float, idle_s: float = SESSION_IDLE_S) -> bool:
    return now - last_seen > idle_s


class AdminAccount:
    """The one admin login, kept in `admin.json` (0600), apart from the settings file."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = self.path.with_name(self.path.name + ".lock")
        self.status = "found"
        self._cache: dict = {}
        self._mtime: int | None = None

    # -- file access -------------------------------------------------------------------------
    def _read(self) -> dict:
        """The file's content, re-read only when its mtime changed (the CLI may edit it)."""
        try:
            mtime = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            self._cache, self._mtime = {}, None
            return self._cache
        if mtime != self._mtime:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self._cache = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                log.warning("Admin account file %s is unreadable.", self.path.name)
                self._cache = {}
            self._mtime = mtime
        return self._cache

    def _write(self, data: dict) -> None:
        atomic_write(self.path, json.dumps(data, indent=2) + "\n")
        self._cache = data
        self._mtime = self.path.stat().st_mtime_ns

    # -- account -----------------------------------------------------------------------------
    def ensure(self, initial_password: str | None) -> tuple[str, str | None]:
        """Create the account on first start. Returns ("found"|"created", generated password or None)."""
        with locked(self._lock):
            if self._read().get("hash"):
                self.status = "found"
                return "found", None
            generated = None
            password = initial_password
            if not password:
                generated = password = secrets.token_urlsafe(12)
            self._write({"version": 1, "username": "admin", "hash": hash_password(password),
                         "must_change": True, "epoch": 0})
        self.status = "created"
        if generated:
            log.warning("Admin account created. This process just made the password %s for user 'admin'. "
                        "It is shown only now; you must change it at first sign-in.", generated)
        else:
            log.info("Admin account created for user 'admin' from FRAME_ADMIN_PASSWORD; "
                     "you must change it at first sign-in.")
        return "created", generated

    def verify(self, username: str, password: str) -> bool:
        data = self._read()
        stored = data.get("hash")
        if not isinstance(stored, str):
            return False
        # always hash, so a wrong username costs the same time as a wrong password
        ok = verify_password(password, stored)
        return ok and hmac.compare_digest(str(username).encode(), str(data.get("username", "")).encode())

    def change_password(self, current: str, new: str) -> None:
        """Raises ValueError with a plain reason; the file is untouched then."""
        if len(new) < MIN_PASSWORD_LEN:
            raise ValueError(f"The new password must be at least {MIN_PASSWORD_LEN} characters.")
        with locked(self._lock):
            self._cache, self._mtime = {}, None  # re-read under the lock
            data = dict(self._read())
            if not verify_password(current, str(data.get("hash", ""))):
                raise ValueError("The current password is wrong.")
            if new == current:
                raise ValueError("The new password must differ from the current one.")
            data.update(hash=hash_password(new), must_change=False)
            self._write(data)

    def reset_password(self, end_sessions: bool) -> str:
        """Set a generated password (returned once for the caller to show); the next sign-in must change it."""
        password = secrets.token_urlsafe(12)
        with locked(self._lock):
            self._cache, self._mtime = {}, None
            data = dict(self._read())
            data.setdefault("version", 1)
            data.setdefault("username", "admin")
            data.update(hash=hash_password(password), must_change=True)
            if end_sessions:
                data["epoch"] = int(data.get("epoch", 0)) + 1
            self._write(data)
        return password

    def bump_epoch(self) -> int:
        """End every session of the running server (used when the password is changed)."""
        with locked(self._lock):
            self._cache, self._mtime = {}, None
            data = dict(self._read())
            data["epoch"] = int(data.get("epoch", 0)) + 1
            self._write(data)
            return data["epoch"]

    def epoch(self) -> int:
        try:
            return int(self._read().get("epoch", 0))
        except (TypeError, ValueError):
            return 0

    def must_change(self) -> bool:
        return bool(self._read().get("must_change", False))

    @property
    def username(self) -> str:
        return str(self._read().get("username", "admin"))


@dataclass
class Session:
    csrf: str
    epoch: int
    last_seen: float
    ip: str


class SessionStore:
    """Sessions held in memory, keyed by sha256 of the id, so a memory dump holds no usable cookie."""

    def __init__(self, account: AdminAccount, clock: Callable[[], float] = time.time) -> None:
        self._account = account
        self._clock = clock
        self._sessions: dict[str, Session] = {}

    @staticmethod
    def _key(session_id: str) -> str:
        return hashlib.sha256(session_id.encode("utf-8")).hexdigest()

    def create(self, ip: str) -> tuple[str, Session]:
        """A new session. Returns (id for the cookie, session). The id is not kept, only its hash."""
        session_id = secrets.token_urlsafe(32)
        session = Session(csrf=secrets.token_urlsafe(24), epoch=self._account.epoch(),
                          last_seen=self._clock(), ip=ip)
        self._sessions[self._key(session_id)] = session
        return session_id, session

    def get(self, session_id: str | None, *, touch: bool = True) -> Session | None:
        """The live session or None. Idle or old-epoch sessions are removed (and logged) here."""
        if not session_id:
            return None
        key = self._key(session_id)
        session = self._sessions.get(key)
        if session is None:
            return None
        now = self._clock()
        if session_expired(session.last_seen, now):
            del self._sessions[key]
            log.info("Admin session expired from %s: idle for more than 7 days.", session.ip)
            return None
        if session.epoch != self._account.epoch():
            del self._sessions[key]
            log.info("Admin session from %s ended: sessions were reset.", session.ip)
            return None
        if touch:
            session.last_seen = now
        return session

    def end(self, session_id: str | None) -> None:
        if session_id:
            self._sessions.pop(self._key(session_id), None)

    def end_others(self, keep_id: str | None) -> None:
        keep = self._key(keep_id) if keep_id else None
        for key in [k for k in self._sessions if k != keep]:
            del self._sessions[key]

    def end_all(self) -> None:
        self._sessions.clear()

    def __len__(self) -> int:
        return len(self._sessions)
