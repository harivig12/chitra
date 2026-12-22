"""Which slide comes next, and the composed image for the tablet's screen.

Photos taken on today's date in earlier years come first (each once per day), then random
photos from the album, never repeating within the last RECENT. Nothing is ever cropped: a photo
that suits the screen's shape is shown whole on a blurred fill; one that does not (upright on a
sideways screen, landscape on an upright one) is paired with another such photo from the same
source. The server composes each slide into one JPEG of the screen size, so an old device never
decodes a 12-megapixel photo and holds one image per slide.
"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import re
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import date, datetime

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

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
BLUR_SCALE = 8  # the blurred fill is made at 1/8 size
DARKEN = 0.35  # the blurred fill is this much darker than the photo
GAP_AT_1024 = 8  # px between the two photos of a pair on a 1024 px screen
GAP_COLOUR = (12, 12, 12)
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)  # fullmatch: no trailing newline
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class FrameError(Exception):
    """Shown on the frame as is."""


def fit_size(value: int) -> int:
    """Clamp a requested side and round it up to 64 px so nearby sizes share a cache entry."""
    v = max(MIN_SIDE, min(MAX_SIDE, int(value)))
    return min(MAX_SIDE, -(-v // 64) * 64)


def slide_parts(slide_id: str) -> list[str]:
    """The photo ids of a slide id ("<id>" or "<idA>+<idB>"). KeyError for anything else."""
    parts = slide_id.split("+")
    if len(parts) > 2 or len(set(parts)) != len(parts) or not all(UUID.fullmatch(p) for p in parts):
        raise KeyError(slide_id)
    return parts


def _decode(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as src:
        return ImageOps.exif_transpose(src).convert("RGB")


def _cell(img: Image.Image, cw: int, ch: int) -> Image.Image:
    """The whole photo fitted in a cw x ch box (never scaled up), on a blurred, darkened copy of itself.

    The fill is made at 1/8 size and scaled up, so it costs little even on a slow server.
    """
    sw, sh = max(1, cw // BLUR_SCALE), max(1, ch // BLUR_SCALE)
    scale = max(sw / img.width, sh / img.height)
    bw, bh = sw / scale, sh / scale
    box = ((img.width - bw) / 2, (img.height - bh) / 2, (img.width + bw) / 2, (img.height + bh) / 2)
    small = img.resize((sw, sh), Image.BILINEAR, box=box, reducing_gap=2.0)
    small = small.filter(ImageFilter.GaussianBlur(max(2.0, min(sw, sh) / 24)))
    cell = ImageEnhance.Brightness(small.resize((cw, ch), Image.BILINEAR)).enhance(1 - DARKEN)
    fit = min(cw / img.width, ch / img.height, 1.0)
    fw, fh = min(cw, max(1, round(img.width * fit))), min(ch, max(1, round(img.height * fit)))
    fg = img if (fw, fh) == img.size else img.resize((fw, fh), Image.LANCZOS, reducing_gap=3.0)
    cell.paste(fg, ((cw - fw) // 2, (ch - fh) // 2))
    return cell


def compose(parts: list[bytes], w: int, h: int) -> bytes:
    """One w x h JPEG for a slide: one photo, or two side by side (stacked on an upright screen).

    Nothing is cropped. A part Pillow cannot read is left out; ValueError when none can be read.
    """
    imgs = []
    for data in parts:
        try:
            imgs.append(_decode(data))
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            log.warning("A preview could not be read (%s); it is left out of the slide.", exc)
    if not imgs:
        raise ValueError("no readable preview")
    if len(imgs) == 1:
        canvas = _cell(imgs[0], w, h)
    else:
        canvas = Image.new("RGB", (w, h), GAP_COLOUR)
        gap = max(2, round(GAP_AT_1024 * max(w, h) / 1024))
        if w >= h:  # sideways screen: left | right
            a = (w - gap) // 2
            canvas.paste(_cell(imgs[0], a, h), (0, 0))
            canvas.paste(_cell(imgs[1], w - gap - a, h), (a + gap, 0))
        else:  # upright screen: top over bottom
            a = (h - gap) // 2
            canvas.paste(_cell(imgs[0], w, a), (0, 0))
            canvas.paste(_cell(imgs[1], w, h - gap - a), (0, a + gap))
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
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

    def _drop_hidden(self, hidden: frozenset[str]) -> None:
        """A hidden photo is dropped from the queues and the recent list; the next photo already respects it."""
        if not hidden:
            return
        self._otd_queue = [p for p in self._otd_queue if p.id not in hidden]
        self._random = [p for p in self._random if p.id not in hidden]
        if any(i in hidden for i in self._recent):
            self._recent = deque((i for i in self._recent if i not in hidden), maxlen=RECENT)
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
        found = [p for p in found if p.id not in self._e.hidden_photos]
        if self._otd_day == today:
            self._otd_queue = found
        log.info("%d photo(s) taken on %s in earlier years.", len(found), today.strftime("%d %b"))

    # ---- next photo ---------------------------------------------------------------------

    def settings(self) -> dict:
        e = self._e
        return {
            "interval_s": e.interval_s, "clock_24h": e.clock_24h, "show_clock": e.show_clock, "night": e.night,
            "night_start": e.night_start, "night_end": e.night_end,
        }

    async def next_photo(self, w: int = 1024, h: int = 768) -> dict:
        """The next slide for a w x h screen: one photo, or two that each need a partner."""
        today = datetime.now().astimezone().date()
        upright_screen = fit_size(h) > fit_size(w)

        def needs_partner(p: Photo) -> bool:
            # Unknown size (0 x 0) is not upright, so it counts as landscape.
            return p.upright != upright_screen

        async with self._lock:
            e = self._provider()
            key = selection_key(e)
            if key != self._key:
                self._reset(e)
                self._key = key
            self._e = e
            self._drop_hidden(frozenset(e.hidden_photos))
            try:
                self._ids = await self._known_people(tuple(e.people))
                if e.people and not self._ids:
                    raise FrameError(NO_MATCH)
                album_id = await self.album_id()
                if e.on_this_day:
                    self._start_on_this_day(album_id, today)
                if e.on_this_day and self._otd_queue:
                    photo, otd = self._otd_queue.pop(), True
                    partner = self._otd_partner(photo, needs_partner) if needs_partner(photo) else None
                else:
                    photo, otd = await self._random_photo(album_id), False
                    partner = await self._random_partner(album_id, photo, needs_partner) if needs_partner(photo) else None
            except ImmichError as exc:
                raise FrameError(str(exc)) from exc
            shown = [photo] + ([partner] if partner else [])
            slide_id = "+".join(p.id for p in shown)
            for sid in [p.id for p in shown] + ([slide_id] if partner else []):
                self._served[sid] = None
                self._served.move_to_end(sid)
            while len(self._served) > SERVED_KEEP:
                self._served.popitem(last=False)
        parts = [
            {"id": p.id, "caption": caption(p, today, otd) if e.show_details else "", "on_this_day": otd} for p in shown
        ]
        return {
            "id": slide_id,
            "caption": "  |  ".join(p["caption"] for p in parts if p["caption"]),
            "on_this_day": otd,
            "settings": self.settings(),
            "photos": parts,
        }

    def _otd_partner(self, photo: Photo, wanted: Callable[[Photo], bool]) -> Photo | None:
        """The next on-this-day photo that also needs a partner, taken out of the queue."""
        for i in range(len(self._otd_queue) - 1, -1, -1):
            p = self._otd_queue[i]
            if p.id != photo.id and wanted(p):
                del self._otd_queue[i]
                self._recent.append(p.id)
                return p
        return None

    def _take_random(self, photo: Photo, wanted: Callable[[Photo], bool]) -> Photo | None:
        for i in range(len(self._random) - 1, -1, -1):
            p = self._random[i]
            if p.id != photo.id and wanted(p):
                del self._random[i]
                self._recent.append(p.id)
                return p
        return None

    async def _random_partner(self, album_id: str, photo: Photo, wanted: Callable[[Photo], bool]) -> Photo | None:
        """The next random photo that also needs a partner. At most one extra batch is fetched;
        its other photos stay queued. None (the photo is shown alone) when there is no such photo."""
        found = self._take_random(photo, wanted)
        if found is not None:
            return found
        try:
            batch = await self._random_batch(album_id)
        except ImmichError as exc:
            log.warning("No partner photo read (%s); showing the photo alone.", exc)
            return None
        queued = {p.id for p in self._random} | {photo.id}
        fresh = [p for p in batch if p.id not in queued]
        # A small album repeats sooner than RECENT allows; then any partner will do.
        self._random = ([p for p in fresh if p.id not in self._recent] or fresh) + self._random
        return self._take_random(photo, wanted)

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
        hidden = e.hidden_photos
        return [p for p in batch if in_range(p.local.date(), date_from, date_to) and p.id not in hidden]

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

    async def image(self, slide_id: str, w: int, h: int) -> bytes:
        """The slide composed for a w x h screen. Only slides this frame offered can be read.

        KeyError for a malformed or never-offered slide id. When one photo of a pair cannot be
        fetched the other is shown alone; FrameError when none can be.
        """
        parts = slide_parts(slide_id)
        if slide_id not in self._served:
            raise KeyError(slide_id)
        key = (slide_id, fit_size(w), fit_size(h))
        hit = self._images.get(key)
        if hit is not None:
            self._images.move_to_end(key)
            return hit
        got: list[bytes] = []
        errors: list[str] = []
        for part in parts:
            try:
                got.append(await self._immich.preview(part))
            except ImmichError as exc:
                errors.append(str(exc))
        if not got:
            raise FrameError(errors[0])
        if errors:
            log.warning("One photo of slide %s not read (%s); showing the other alone.", slide_id, errors[0])
        out = await asyncio.to_thread(compose, got, key[1], key[2])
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
