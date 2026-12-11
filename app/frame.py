"""Which photo comes next, and the resized image for the tablet's screen.

Photos taken on today's date in earlier years come first (each once per day), then random
photos from the album, never repeating within the last RECENT. Images are resized on the server
to the tablet's screen, so an old device never decodes a 12-megapixel photo.
"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import date, datetime

from PIL import Image, ImageOps

from .immich import Immich, ImmichError, Photo
from .selection import in_range, merge_any, window_for
from .settings import Effective, selection_key

log = logging.getLogger(__name__)

ALBUM_TTL_S = 300
PEOPLE_TTL_S = 300
ON_THIS_DAY_YEARS = 60
RANDOM_BATCH = 50
RECENT = 300
SERVED_KEEP = 500  # ids this frame was offered; only these can be fetched through the token
IMAGE_KEEP = 24  # resized images held in memory (the page preloads one ahead)
MIN_SIDE, MAX_SIDE = 160, 2048
JPEG_QUALITY = 82
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class FrameError(Exception):
    """Shown on the frame as is."""


def fit_size(value: int) -> int:
    """Clamp a requested side and round it up to 64 px so nearby sizes share a cache entry."""
    v = max(MIN_SIDE, min(MAX_SIDE, int(value)))
    return min(MAX_SIDE, -(-v // 64) * 64)


def resize_cover(data: bytes, w: int, h: int) -> bytes:
    """Scale (never up) so the photo covers a w x h screen; the page crops it with background-size: cover."""
    with Image.open(io.BytesIO(data)) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")
    scale = max(w / img.width, h / img.height)
    if scale < 1:
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def caption(p: Photo, today: date, on_this_day: bool) -> str:
    when = f"{p.local.day} {MONTHS[p.local.month - 1]} {p.local.year}"
    if on_this_day:
        years = today.year - p.local.year
        when = f"On this day, {years} year{'s' if years != 1 else ''} ago"
    return " · ".join(part for part in (p.city, when) if part)


NO_MATCH = "No photos match the album, people and dates chosen in the admin page."


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class Frame:
    def __init__(self, immich: Immich, settings: Callable[[], Effective]) -> None:
        self._immich = immich
        self._provider = settings
        self._e: Effective = settings()  # the settings the queues below were built under
        self._key = selection_key(self._e)
        self._ids: tuple[str, ...] = tuple(self._e.people)  # chosen people that exist in Immich
        self._album: tuple[float, str, str] | None = None  # (fetched at, album name, album id)
        self._people_seen: tuple[float, frozenset[str] | None] | None = None  # None: the list could not be read
        self._otd_day: date | None = None
        self._otd_queue: list[Photo] = []
        self._otd_task: asyncio.Task | None = None
        self._random: list[Photo] = []
        self._recent: deque[str] = deque(maxlen=RECENT)
        self._served: OrderedDict[str, None] = OrderedDict()
        self._images: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()
        self._lock = asyncio.Lock()

    async def album_id(self) -> str:
        name = self._e.album
        hit = self._album
        if hit and hit[1] == name and time.monotonic() - hit[0] < ALBUM_TTL_S:
            return hit[2]
        found = next((a for a in await self._immich.albums() if a["name"] == name), None)
        if found is None:
            raise FrameError(f"No Immich album called \u201c{name}\u201d. Set the album in the admin page or FRAME_ALBUM.")
        self._album = (time.monotonic(), name, found["id"])
        return found["id"]

    def _filtered(self) -> bool:
        return bool(self._ids or self._e.people or self._e.date_from or self._e.date_to)

    # ---- people and settings changes -----------------------------------------------------

    async def _known_people(self, chosen: tuple[str, ...]) -> tuple[str, ...]:
        """The chosen people that still exist in Immich. If the list cannot be read, all of them."""
        if not chosen:
            return ()
        hit = self._people_seen
        if hit is None or time.monotonic() - hit[0] > PEOPLE_TTL_S:
            try:
                known: frozenset[str] | None = frozenset(p["id"] for p in await self._immich.people())
            except ImmichError as exc:
                log.warning("People list not read (%s); using the chosen people as they are.", exc)
                known = None
            hit = self._people_seen = (time.monotonic(), known)
        if hit[1] is None:
            return chosen
        kept = tuple(i for i in chosen if i in hit[1])
        if len(kept) < len(chosen):
            log.warning("%d chosen person(s) no longer exist in Immich and are left out.", len(chosen) - len(kept))
        return kept

    def _reset(self, e: Effective) -> None:
        """The photo selection changed: nothing queued under the old one may be shown."""
        if self._otd_task and not self._otd_task.done():
            self._otd_task.cancel()
        self._otd_day, self._otd_queue, self._otd_task = None, [], None
        self._random = []
        self._recent.clear()
        if self._album and self._album[1] != e.album:
            self._album = None
        self._people_seen = None
        log.info("Photo selection changed; starting a new queue.")

    # ---- on this day: one search per earlier year (Immich answers oldest first) ----------

    def _start_on_this_day(self, album_id: str, today: date) -> None:
        if self._otd_day == today:
            return
        if self._otd_task and not self._otd_task.done():
            self._otd_task.cancel()
        self._otd_day, self._otd_queue = today, []
        e = self._e
        self._otd_task = asyncio.create_task(
            self._load_on_this_day(album_id, today, self._ids, e.people_mode, _day(e.date_from), _day(e.date_to))
        )

    async def _load_on_this_day(
        self, album_id: str, today: date, ids: tuple[str, ...] = (), mode: str = "any",
        date_from: date | None = None, date_to: date | None = None,
    ) -> None:
        found: list[Photo] = []
        try:
            for back in range(1, ON_THIS_DAY_YEARS + 1):
                try:
                    day = date(today.year - back, today.month, today.day)
                except ValueError:  # 29 February
                    continue
                if not in_range(day, date_from, date_to):
                    continue  # no request for a year outside the chosen dates
                if mode == "any" and len(ids) > 1:
                    found += merge_any([
                        await self._immich.photos_on(album_id, day.month, day.day, day.year, person_ids=(i,)) for i in ids
                    ])
                else:
                    found += await self._immich.photos_on(album_id, day.month, day.day, day.year, person_ids=ids)
        except ImmichError as exc:
            log.warning("On-this-day photos not read (%s); showing random photos.", exc)
        random.shuffle(found)
        if self._otd_day == today:
            self._otd_queue = found
        log.info("%d photo(s) taken on %s in earlier years.", len(found), today.strftime("%d %b"))

    # ---- next photo ---------------------------------------------------------------------

    def settings(self) -> dict:
        e = self._e
        return {
            "interval_s": e.interval_s, "clock_24h": e.clock_24h, "night": e.night,
            "night_start": e.night_start, "night_end": e.night_end,
        }

    async def next_photo(self) -> dict:
        today = datetime.now().astimezone().date()
        async with self._lock:
            e = self._provider()
            key = selection_key(e)
            if key != self._key:
                self._reset(e)
                self._key = key
            self._e = e
            try:
                self._ids = await self._known_people(tuple(e.people))
                if e.people and not self._ids:
                    raise FrameError(NO_MATCH)
                album_id = await self.album_id()
                if e.on_this_day:
                    self._start_on_this_day(album_id, today)
                if e.on_this_day and self._otd_queue:
                    photo, otd = self._otd_queue.pop(), True
                else:
                    photo, otd = await self._random_photo(album_id), False
            except ImmichError as exc:
                raise FrameError(str(exc)) from exc
            self._served[photo.id] = None
            self._served.move_to_end(photo.id)
            while len(self._served) > SERVED_KEEP:
                self._served.popitem(last=False)
        return {
            "id": photo.id,
            "caption": caption(photo, today, otd) if e.show_details else "",
            "on_this_day": otd,
            "settings": self.settings(),
        }

    async def _random_batch(self, album_id: str) -> list[Photo]:
        e, ids = self._e, self._ids
        date_from, date_to = _day(e.date_from), _day(e.date_to)
        after, before = window_for(date_from, date_to)
        if e.people_mode == "any" and len(ids) > 1:
            each = -(-RANDOM_BATCH // len(ids))
            batch = merge_any([
                await self._immich.random_photos(album_id, each, person_ids=(i,), after=after, before=before) for i in ids
            ])
            random.shuffle(batch)
        else:
            batch = await self._immich.random_photos(album_id, RANDOM_BATCH, person_ids=ids, after=after, before=before)
        return [p for p in batch if in_range(p.local.date(), date_from, date_to)]

    async def _random_photo(self, album_id: str) -> Photo:
        for _ in range(3):
            if not self._random:
                batch = await self._random_batch(album_id)
                # A small album repeats sooner than RECENT allows; then any photo will do.
                self._random = [p for p in batch if p.id not in self._recent] or batch
            if self._random:
                photo = self._random.pop()
                self._recent.append(photo.id)
                return photo
        if self._filtered():
            raise FrameError(NO_MATCH)
        raise FrameError(f"The album \u201c{self._e.album}\u201d has no photos to show.")

    # ---- images -------------------------------------------------------------------------

    async def image(self, asset_id: str, w: int, h: int) -> bytes:
        """The photo resized for a w x h screen. Only photos this frame offered can be read."""
        if asset_id not in self._served:
            raise KeyError(asset_id)
        key = (asset_id, fit_size(w), fit_size(h))
        hit = self._images.get(key)
        if hit is not None:
            self._images.move_to_end(key)
            return hit
        try:
            data = await self._immich.preview(asset_id)
        except ImmichError as exc:
            raise FrameError(str(exc)) from exc
        out = await asyncio.to_thread(resize_cover, data, key[1], key[2])
        self._images[key] = out
        while len(self._images) > IMAGE_KEEP:
            self._images.popitem(last=False)
        return out

    async def close(self) -> None:
        if self._otd_task and not self._otd_task.done():
            self._otd_task.cancel()
            try:
                await self._otd_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutting down
                pass
