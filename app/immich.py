"""A small read-only Immich client: the calls the frame needs, nothing else.

Needs an API key with asset.read, asset.view, album.read and person.read. It never writes to Immich.
Every failure is an ImmichError whose message is safe to show on the frame.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

log = logging.getLogger(__name__)


class ImmichError(RuntimeError):
    """Shown on the frame as is: no URLs with keys, no stack traces."""


@dataclass(frozen=True)
class Photo:
    id: str
    city: str | None
    local: datetime  # wall-clock time the photo was taken (Immich's localDateTime, tz label ignored)
    width: int = 0  # as the photo is seen (EXIF rotation applied); 0 when Immich did not say
    height: int = 0

    @property
    def md(self) -> tuple[int, int]:
        return (self.local.month, self.local.day)

    @property
    def upright(self) -> bool:
        """Portrait. A nearly square photo (within 5 %) counts as landscape; unknown size too."""
        return self.height > self.width * 1.05


def _side(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _dims(a: dict[str, Any], exif: dict[str, Any]) -> tuple[int, int]:
    """Width and height as shown.

    Immich's asset width/height already have the EXIF rotation applied (checked on a real
    server: orientation 6/8 assets give an upright width/height matching the preview), so
    they are used as they are. exifImageWidth/Height are the raw sensor size, so only that
    fallback is swapped for orientations 5 to 8 (a quarter turn).
    """
    w, h = _side(a.get("width")), _side(a.get("height"))
    if w and h:
        return w, h
    w, h = _side(exif.get("exifImageWidth")), _side(exif.get("exifImageHeight"))
    if str(exif.get("orientation") or "").strip() in ("5", "6", "7", "8"):
        w, h = h, w
    return w, h


def _local(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _photo(a: dict[str, Any]) -> Photo | None:
    """None for anything that should not be on a frame: videos, trash, hidden, archived, no date."""
    if a.get("type") != "IMAGE" or a.get("isTrashed") or a.get("visibility", "timeline") != "timeline":
        return None
    local = _local(a.get("localDateTime")) or _local(a.get("fileCreatedAt"))
    if local is None or local.year < 1900:  # a few libraries hold bad EXIF dates (year 908)
        return None
    exif = a.get("exifInfo") or {}
    w, h = _dims(a, exif)
    return Photo(id=str(a["id"]), city=exif.get("city") or None, local=local, width=w, height=h)


PEOPLE_403 = "The API key lacks person.read, so people cannot be listed."


def _filters(person_ids: Sequence[str], after: str | None = None, before: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if person_ids:
        out["personIds"] = list(person_ids)
    if after:
        out["takenAfter"] = after
    if before:
        out["takenBefore"] = before
    return out


def _describe(exc: Exception, forbidden: str | None = None) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 403 and forbidden:
            return forbidden
        if code == 401:
            return "Immich rejected the API key (401). Check IMMICH_API_KEY."
        if code == 403:
            return "The API key lacks a permission (403). It needs asset.read, asset.view and album.read."
        return f"Immich returned HTTP {code}."
    if isinstance(exc, httpx.TimeoutException):
        return "Immich took too long to answer."
    if isinstance(exc, httpx.TransportError):
        return "Can't reach Immich. Check IMMICH_URL and that the server is running."
    return f"Unexpected error talking to Immich: {type(exc).__name__}"


class Immich:
    def __init__(self, base_url: str, api_key: str, timeout: float = 20.0, client: httpx.AsyncClient | None = None) -> None:
        self._owns = client is None
        self._http = client or httpx.AsyncClient(
            base_url=base_url, headers={"x-api-key": api_key, "Accept": "application/json"}, timeout=timeout
        )

    async def close(self) -> None:
        if self._owns:
            await self._http.aclose()

    async def _send(self, what: str, method: str, path: str, forbidden: str | None = None, **kw: Any) -> httpx.Response:
        try:
            res = await self._http.request(method, path, **kw)
            res.raise_for_status()
            return res
        except Exception as exc:  # noqa: BLE001 - translated to a message that is safe to show
            log.warning("Immich call failed: %s: %s", what, _describe(exc, forbidden))
            log.debug("Immich call failed: %s: %r", what, exc)
            raise ImmichError(_describe(exc, forbidden)) from exc

    async def ping(self) -> str:
        """The server version, e.g. 'v3.3.1' (no key needed, but proves the URL is right)."""
        v = (await self._send("version", "GET", "/api/server/version")).json()
        return f"v{v['major']}.{v['minor']}.{v['patch']}"

    async def albums(self) -> list[dict[str, Any]]:
        res = await self._send("albums", "GET", "/api/albums")
        return [{"id": str(a["id"]), "name": a["albumName"], "count": a.get("assetCount", 0)} for a in res.json()]

    async def people(self) -> list[dict[str, str]]:
        """Named, visible people as [{"id", "name"}], sorted by name, each once. Reads every page.

        Immich lists unnamed people too (most of them), so empty names are dropped here.
        """
        found: dict[str, str] = {}
        page: int | None = 1
        while page:
            res = await self._send(
                "people", "GET", "/api/people", PEOPLE_403, params={"size": 1000, "page": page, "withHidden": "false"}
            )
            data = res.json()
            for p in data.get("people", []):
                name = (p.get("name") or "").strip()
                if name and not p.get("isHidden") and p.get("id"):
                    found.setdefault(str(p["id"]), name)
            page = page + 1 if data.get("hasNextPage") else None
        return sorted(({"id": i, "name": n} for i, n in found.items()), key=lambda p: (p["name"].casefold(), p["id"]))

    async def person_thumbnail(self, person_id: str) -> bytes:
        res = await self._send("person thumbnail", "GET", f"/api/people/{person_id}/thumbnail", PEOPLE_403)
        return res.content

    async def random_photos(
        self, album_id: str, size: int = 50, *, person_ids: Sequence[str] = (), after: str | None = None, before: str | None = None
    ) -> list[Photo]:
        """`person_ids` are all required on a photo; `after`/`before` are inclusive ISO instants."""
        body: dict[str, Any] = {"albumIds": [album_id], "size": max(1, min(size, 1000)), "type": "IMAGE", "visibility": "timeline", "withExif": True}
        body.update(_filters(person_ids, after, before))
        res = await self._send("random photos", "POST", "/api/search/random", json=body)
        return [p for p in map(_photo, res.json()) if p]

    async def photos_on(
        self, album_id: str, month: int, day: int, year: int, limit: int = 300, *, person_ids: Sequence[str] = ()
    ) -> list[Photo]:
        """Photos in the album taken on one calendar day.

        Immich compares takenAfter/takenBefore as instants, so the window is padded by a day each
        side and the result is filtered by the photo's own wall-clock date.
        """
        mid = datetime(year, month, day, tzinfo=timezone.utc)
        out: list[Photo] = []
        page: int | None = 1
        while page and len(out) < limit:
            body = {
                "albumIds": [album_id], "type": "IMAGE", "withExif": True, "size": 200, "page": page,
                "takenAfter": (mid - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                "takenBefore": (mid + timedelta(days=2)).isoformat().replace("+00:00", "Z"),
                **_filters(person_ids),
            }
            data = (await self._send("photos on a day", "POST", "/api/search/metadata", json=body)).json()["assets"]
            out += [p for p in map(_photo, data["items"]) if p and (p.local.year, p.md) == (year, (month, day))]
            page = int(data["nextPage"]) if data.get("nextPage") else None
        return out[:limit]

    async def preview(self, asset_id: str) -> bytes:
        res = await self._send("preview", "GET", f"/api/assets/{asset_id}/thumbnail", params={"size": "preview"})
        return res.content
