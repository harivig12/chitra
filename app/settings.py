"""Display and selection settings that can be changed in the admin UI and are kept in <data>/settings.json.

Precedence per setting: admin UI (settings.json) > environment variable > built-in default.
The pure functions (validate, resolve, sources, selection_key, dumps, loads) do no I/O;
SettingsStore adds the file, the lock and the reload check.
"""
from __future__ import annotations
import json
import logging
import re
import shutil
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .access import normalize_ip
from .config import HHMM, Config
from .fileutil import atomic_write, locked

log = logging.getLogger(__name__)

VERSION = 1
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
MAX_PEOPLE = 20
MAX_ALLOW = 64
MAX_HIDDEN = 500
# Names that exist but can never be changed from the admin UI (a wrong value would lock the owner out).
ENV_ONLY = frozenset({"immich_url", "immich_api_key", "data_dir", "frame_port", "admin_port", "token", "admin_password"})
# The fields that decide WHICH photos are queued; a change to any of them empties the queue.
SELECTION_FIELDS = ("album", "people", "people_mode", "date_from", "date_to")


class SettingsFileError(ValueError):
    """settings.json cannot be used. The message says why (never the file's content)."""


class SettingsInvalid(ValueError):
    """An update was refused. `errors` maps each bad field to a message; nothing was saved."""

    def __init__(self, errors: Mapping[str, str]):
        self.errors = dict(errors)
        super().__init__("; ".join(f"{k}: {v}" for k, v in self.errors.items()))


@dataclass(frozen=True)
class Effective:
    """Every managed setting as it applies right now, plus where each value came from."""
    album: str = "Frame"
    people: tuple[str, ...] = ()
    people_mode: str = "any"
    date_from: str | None = None
    date_to: str | None = None
    interval_s: int = 10
    on_this_day: bool = True
    show_details: bool = True
    show_clock: bool = True
    clock_24h: bool = False
    night: bool = True
    night_start: str = "22:00"
    night_end: str = "06:00"
    allow_list: tuple[str, ...] = ()
    hidden_photos: tuple[str, ...] = ()
    open_mode: bool = False
    sources: Mapping[str, str] = field(default_factory=dict, compare=False)


FIELDS = tuple(f for f in Effective.__dataclass_fields__ if f != "sources")
_LIST_FIELDS = ("people", "allow_list", "hidden_photos")


def _bool(v: object) -> bool:
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _album(v: object) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError("must not be empty")
    v = v.strip()
    if len(v) > 200:
        raise ValueError("must be at most 200 characters")
    return v


def _interval(v: object) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 5 <= v <= 600:
        raise ValueError("must be a whole number of seconds from 5 to 600")
    return v


def _hhmm(v: object) -> str:
    if not isinstance(v, str) or not HHMM.match(v):
        raise ValueError("must be a 24-hour time like 22:00")
    return v


def _mode(v: object) -> str:
    if v not in ("any", "together"):
        raise ValueError('must be "any" or "together"')
    return v  # type: ignore[return-value]


def _day(v: object) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str) or not DATE.match(v):
        raise ValueError("must be a date like 2024-05-31, or empty")
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ValueError("is not a real calendar date") from None
    return v


def _people(v: object) -> list[str]:
    if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) and UUID.match(x) for x in v):
        raise ValueError("must be a list of person ids")
    out = list(dict.fromkeys(x.lower() for x in v))
    if len(out) > MAX_PEOPLE:
        raise ValueError(f"at most {MAX_PEOPLE} people")
    return out


def _allow(v: object) -> list[str]:
    if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) for x in v):
        raise ValueError("must be a list of IP addresses")
    out = []
    for x in v:
        n = normalize_ip(x)
        if n is None:
            raise ValueError("contains something that is not an IP address")
        out.append(n)
    out = list(dict.fromkeys(out))
    if len(out) > MAX_ALLOW:
        raise ValueError(f"at most {MAX_ALLOW} addresses")
    return out


def _hidden(v: object) -> list[str]:
    if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) and UUID.match(x) for x in v):
        raise ValueError("must be a list of photo ids, each like 0b7e3c1a-1234-4abc-8def-0123456789ab")
    out = list(dict.fromkeys(x.lower() for x in v))
    if len(out) > MAX_HIDDEN:
        raise ValueError(f"at most {MAX_HIDDEN} hidden photos")
    return out
_CHECKS = {
    "album": _album, "people": _people, "people_mode": _mode, "date_from": _day, "date_to": _day,
    "interval_s": _interval, "on_this_day": _bool, "show_details": _bool, "show_clock": _bool, "clock_24h": _bool, "night": _bool,
    "night_start": _hhmm, "night_end": _hhmm, "allow_list": _allow, "hidden_photos": _hidden, "open_mode": _bool,
}
assert set(_CHECKS) == set(FIELDS)


def validate(partial: Mapping[str, object], current: Mapping[str, object] | None = None) -> tuple[dict, dict[str, str]]:
    """(clean values, {field: message}). Unknown and env-only names are errors.

    `current` supplies the dates already in force so `date_from <= date_to` is checked on the merged values.
    """
    clean: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, value in partial.items():
        if name in ENV_ONLY:
            errors[str(name)] = "can only be changed in the .env file"
        elif name not in _CHECKS:
            errors[str(name)] = "unknown setting"
        else:
            try:
                clean[name] = _CHECKS[name](value)
            except ValueError as exc:
                errors[name] = str(exc)
    merged = {**(current or {}), **clean}
    start, end = merged.get("date_from"), merged.get("date_to")
    if start and end and start > end and "date_from" not in errors and "date_to" not in errors:
        # Report on the field the caller actually sent (or the later one when both are sent).
        bad = "date_to" if "date_to" in partial else "date_from"
        errors[bad] = "the end date must not be before the start date"
        clean.pop(bad, None)
    return clean, errors


def resolve(cfg: Config, stored: Mapping[str, object]) -> Effective:
    """stored if present, else the env value (when set in the environment), else the default."""
    base = Effective()
    values: dict[str, Any] = {}
    for name in FIELDS:
        if name in stored:
            value = stored[name]
        elif name in cfg.env_set:
            value = getattr(cfg, name)
        else:
            value = getattr(base, name)
        values[name] = tuple(value) if name in _LIST_FIELDS else value
    return Effective(**values, sources=sources(cfg, stored))


def sources(cfg: Config, stored: Mapping[str, object]) -> dict[str, str]:
    """{'album': 'admin' | 'env' | 'default', ...}"""
    return {n: "admin" if n in stored else "env" if n in cfg.env_set else "default" for n in FIELDS}


def selection_key(e: Effective) -> tuple:
    """Changes only when the set of photos to show changes."""
    return (e.album, tuple(e.people), e.people_mode, e.date_from, e.date_to)


def dumps(stored: Mapping[str, object]) -> str:
    return json.dumps({"version": VERSION, "values": dict(stored)}, indent=2, sort_keys=True) + "\n"


def loads(text: str) -> dict:
    """The raw `values` object. Raises SettingsFileError on bad JSON, wrong shape or wrong version."""
    try:
        doc = json.loads(text)
    except ValueError:
        raise SettingsFileError("it is not valid JSON") from None
    if not isinstance(doc, dict) or doc.get("version") != VERSION:
        raise SettingsFileError(f"it is not a version {VERSION} settings file")
    values = doc.get("values", {})
    if not isinstance(values, dict):
        raise SettingsFileError('"values" must be an object')
    return values


def _clean_stored(values: Mapping[str, object]) -> dict:
    """Keep the known fields that validate; one bad field is ignored with a warning, the rest apply."""
    out: dict[str, Any] = {}
    for name, value in values.items():
        if name not in _CHECKS:
            continue  # unknown keys are ignored here and dropped on the next save
        clean, errors = validate({name: value})
        if errors:
            log.warning("Settings file: ignoring %s (%s).", name, errors[name])
        else:
            out[name] = clean[name]
    start, end = out.get("date_from"), out.get("date_to")
    if start and end and start > end:
        log.warning("Settings file: ignoring date_to (before date_from).")
        del out["date_to"]
    return out


class SettingsStore:
    """settings.json plus the environment, read fresh whenever the file changes (so the CLI and the UI agree)."""

    def __init__(self, cfg: Config):
        self._cfg = cfg
        self._lock = threading.Lock()
        self._sig: tuple[int, int] | None = None  # (mtime_ns, size) of the file the cache was read from
        self._stored: dict = {}
        self._loaded = False
        self._effective: Effective | None = None
        self.status = "empty"  # found | empty | unreadable

    @property
    def path(self) -> Path:
        return self._cfg.data_dir / "settings.json"

    @property
    def _lock_path(self) -> Path:
        return self._cfg.data_dir / "settings.lock"

    def _signature(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _refresh(self, force: bool = False) -> None:
        sig = self._signature()
        if self._loaded and not force and sig == self._sig:
            return
        self._sig, self._loaded, self._effective = sig, True, None
        if sig is None:
            self._stored, self.status = {}, "empty"
            return
        try:
            self._stored = _clean_stored(loads(self.path.read_text(encoding="utf-8")))
            self.status = "found" if self._stored else "empty"
        except (SettingsFileError, OSError, UnicodeDecodeError) as exc:
            reason = exc if isinstance(exc, SettingsFileError) else "it cannot be read"
            if self.status != "unreadable":  # say it once, not on every request
                log.error("Settings file %s is unusable (%s). Using .env values and defaults; the file is left as it is.", self.path, reason)
            self._stored, self.status = {}, "unreadable"

    def effective(self) -> Effective:
        with self._lock:
            self._refresh()
            if self._effective is None:
                self._effective = resolve(self._cfg, self._stored)
            return self._effective

    def stored(self) -> dict:
        with self._lock:
            self._refresh()
            return dict(self._stored)

    def _save(self, new: dict, changed: list[str]) -> Effective:
        """Write under the file lock. The caller holds both locks and has refreshed the cache."""
        if self.status == "unreadable" and self.path.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = self.path.with_name(f"settings.json.broken-{stamp}")
            shutil.copy2(self.path, backup)
            log.warning("Kept the unreadable settings file as %s.", backup.name)
        atomic_write(self.path, dumps(new))
        self._refresh(force=True)
        if changed:
            log.info("Settings saved: changed %s", ", ".join(changed))  # names only, never values
        return resolve(self._cfg, self._stored)

    def update(self, partial: Mapping[str, object]) -> Effective:
        with self._lock, locked(self._lock_path):
            self._refresh(force=True)  # another process may have saved since we last looked
            current = resolve(self._cfg, self._stored)
            clean, errors = validate(partial, {"date_from": current.date_from, "date_to": current.date_to})
            if errors:
                raise SettingsInvalid(errors)
            new = {**self._stored, **clean}
            changed = sorted(k for k in clean if k not in self._stored or self._stored[k] != clean[k])
            if new == self._stored and self.status != "unreadable" and self._signature() is not None:
                return current
            return self._save(new, changed)

    def reset(self, name: str) -> Effective:
        """Forget the admin value for one setting so the .env value (or default) applies again."""
        if name not in _CHECKS:
            raise SettingsInvalid({name: "unknown setting"})
        with self._lock, locked(self._lock_path):
            self._refresh(force=True)
            if name not in self._stored:
                return resolve(self._cfg, self._stored)
            new = {k: v for k, v in self._stored.items() if k != name}
            return self._save(new, [name])

    def allow_ip(self, ip: str) -> tuple[str, bool]:
        """Add one device IP to the allow-list under the file lock. Returns (normalized ip, added).
        Raises ValueError for text that is not an IP address, SettingsInvalid when the list is full."""
        norm = normalize_ip(ip)
        if norm is None:
            raise ValueError(f"{ip!r} is not an IP address.")
        with self._lock, locked(self._lock_path):
            self._refresh(force=True)
            current = resolve(self._cfg, self._stored)
            if norm in current.allow_list:
                return norm, False
            new = {**self._stored, "allow_list": [*current.allow_list, norm]}
            clean, errors = validate({"allow_list": new["allow_list"]})
            if errors:
                raise SettingsInvalid(errors)
            self._save({**self._stored, **clean}, ["allow_list"])
            return norm, True
    def set_hidden(self, photo_id: str, hide: bool) -> tuple[str, bool]:
        """Hide or unhide one photo under the file lock. Returns (normalized id, changed).
        Raises ValueError for text that is not a photo id, SettingsInvalid when the list is full."""
        if not isinstance(photo_id, str) or not UUID.match(photo_id.strip()):
            raise ValueError("that is not a photo id (it looks like 0b7e3c1a-1234-4abc-8def-0123456789ab).")
        norm = photo_id.strip().lower()
        with self._lock, locked(self._lock_path):
            self._refresh(force=True)
            current = resolve(self._cfg, self._stored)
            if (norm in current.hidden_photos) == hide:
                return norm, False
            ids = [*current.hidden_photos, norm] if hide else [i for i in current.hidden_photos if i != norm]
            clean, errors = validate({"hidden_photos": ids})
            if errors:
                raise SettingsInvalid(errors)
            self._save({**self._stored, **clean}, ["hidden_photos"])
            return norm, True
