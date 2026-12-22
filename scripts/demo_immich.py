#!/usr/bin/env python3
"""A tiny fake Immich for development and screenshots. Serves generated pictures only, never real photos.

    python scripts/demo_immich.py [port] [--photos DIR]   # default port 18900, listens on 127.0.0.1
With --photos DIR it serves the JPEG/PNG files of DIR (asset ids stable per file name, EXIF orientation applied,
preview 1440 px and thumbnail 250 px on the long side, dates spread over several years, a few on today's date in
earlier years, made-up cities) instead of generated pictures. Without it the generated set is served.

Answers the calls Chitra makes: /api/server/version, /api/albums (one album "Frame"), /api/search/random,
/api/search/metadata, /api/people (paged like docs/diagnosis/2026-12-11-immich-people-api.md),
/api/people/{id}/thumbnail and /api/assets/{id}/thumbnail. Any API key is accepted.
Needs only Pillow (already in requirements.txt).
"""
import io
import functools
import argparse
import uuid
from pathlib import Path
import json
import random
import re
import sys
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw, ImageOps

ALBUM_ID = "11111111-1111-4111-8111-111111111111"
PEOPLE_NAMES = ["Asha", "Ravi", "Meera", "Kabir"]
SKIN = [(224, 172, 130), (198, 134, 96), (240, 196, 160), (160, 106, 76)]
CITIES = ["Lisbon", "Porto", "Kyoto", "Cusco", "Oslo", "Hanoi", "Nairobi", "Lima"]
SKIES = [((30, 120, 247), (170, 215, 255)), ((250, 120, 60), (255, 214, 140)), ((60, 80, 170), (190, 160, 220)), ((20, 150, 160), (190, 240, 235))]
# A mixed set like a real album, so the frame's pairing shows: (width, height) per shape.
UPRIGHT, WIDE, CLASSIC = (1440, 1920), (2560, 1440), (1600, 1200)
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def person_id(n: int) -> str:
    return f"22222222-2222-4222-8222-{n:012d}"


def asset_id(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def shape(n: int) -> tuple[int, int]:
    """4 upright (n = 2, 5, 8, 11), 4 wide 16:9 (3, 6, 9, 12), the rest 4:3."""
    return (WIDE, CLASSIC, UPRIGHT)[n % 3]


def build_data() -> tuple[list[dict], list[dict], dict[str, set[str]]]:
    """12 pictures: 3 taken on today's month and day in earlier years (one of each shape), the rest
    spread over other dates. width/height match the pixels served, as Immich's asset fields do."""
    rnd = random.Random(7)
    today = date.today()
    people = [{"id": person_id(i + 1), "name": n, "birthDate": None, "thumbnailPath": f"/demo/{i + 1}.jpeg", "isHidden": False,
               "isFavorite": False, "updatedAt": "2026-01-01T00:00:00.000Z"} for i, n in enumerate(PEOPLE_NAMES)]
    people += [{"id": person_id(10 + i), "name": "", "birthDate": None, "thumbnailPath": f"/demo/u{i}.jpeg", "isHidden": False,
                "isFavorite": False, "updatedAt": "2026-01-01T00:00:00.000Z"} for i in range(5)]  # unnamed, as real servers have many
    assets, on = [], {}
    for n in range(1, 13):
        if n <= 3:
            when = datetime(today.year - n, today.month, min(today.day, 28), 10 + n, 15, tzinfo=timezone.utc)
        else:
            when = datetime(2015 + n % 8, 1 + (n * 5) % 12, 1 + (n * 7) % 27, 9 + n % 8, 30, tzinfo=timezone.utc)
        iso = when.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        aid = asset_id(n)
        w, h = shape(n)
        assets.append({"id": aid, "type": "IMAGE", "width": w, "height": h, "localDateTime": iso, "fileCreatedAt": iso, "visibility": "timeline",
                       "isTrashed": False, "exifInfo": {"city": CITIES[n % len(CITIES)]}})
        on[aid] = {person_id(1 + k) for k in range(4) if (n + k) % 3 == 0 or (n == 1 and k < 2)}
    return assets, people, on


ASSETS, PEOPLE, ON_ASSET = build_data()
PHOTOS: dict[str, dict[str, bytes]] = {}  # asset id -> {"preview": jpeg, "thumbnail": jpeg}; empty in generated mode
PREVIEW_PX, THUMB_PX = 1440, 250
PHOTO_TYPES = (".jpg", ".jpeg", ".png")
def _jpeg(im: Image.Image, long_side: int) -> bytes:
    im = im.copy()
    im.thumbnail((long_side, long_side), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()
def load_photos(folder: Path, today: date | None = None) -> None:
    """Replace the generated set with the pictures in `folder` (sorted by name). Nothing is read from Immich."""
    today = today or date.today()
    files = sorted(f for f in Path(folder).iterdir() if f.suffix.lower() in PHOTO_TYPES)
    if not files:
        raise SystemExit(f"No .jpg or .png files in {folder}")
    assets, photos = [], {}
    for n, f in enumerate(files):
        with Image.open(f) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")  # width/height as shown, like Immich's fields
        if n < 3:  # the first three are "on this day" in earlier years
            when = datetime(today.year - 1 - n, today.month, min(today.day, 28), 10 + n, 15, tzinfo=timezone.utc)
        else:
            when = datetime(2016 + n % 9, 1 + (n * 5) % 12, 1 + (n * 7) % 27, 9 + n % 8, 30, tzinfo=timezone.utc)
        iso = when.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        aid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"chitra-demo/{f.name}"))
        assets.append({"id": aid, "type": "IMAGE", "width": im.width, "height": im.height, "localDateTime": iso, "fileCreatedAt": iso,
                       "visibility": "timeline", "isTrashed": False, "exifInfo": {"city": CITIES[n % len(CITIES)]}})
        photos[aid] = {"preview": _jpeg(im, PREVIEW_PX), "thumbnail": _jpeg(im, THUMB_PX)}
    ASSETS[:] = assets
    ON_ASSET.clear()
    ON_ASSET.update({a["id"]: set() for a in assets})
    PHOTOS.clear()
    PHOTOS.update(photos)


def face(draw: ImageDraw.ImageDraw, cx: int, cy: int, r: int, skin: tuple[int, int, int]) -> None:
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=skin)
    eye = max(2, r // 9)
    for dx in (-r // 3, r // 3):
        draw.ellipse((cx + dx - eye, cy - r // 6 - eye, cx + dx + eye, cy - r // 6 + eye), fill=(50, 40, 40))
    draw.arc((cx - r // 2, cy - r // 4, cx + r // 2, cy + r // 2), 20, 160, fill=(120, 50, 50), width=max(2, r // 14))


@functools.lru_cache(maxsize=None)
def picture(n: int) -> bytes:
    """Sky gradient, sun, hills, and a simple face circle per person on the asset, at the asset's size."""
    w, h = shape(n)
    unit = min(w, h) / 768  # sun and faces scale with the picture
    top, bottom = SKIES[n % len(SKIES)]
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        d.line((0, y, w, y), fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    d.ellipse((w * (0.15 + 0.07 * (n % 7)), h * 0.12, w * (0.15 + 0.07 * (n % 7)) + 110 * unit, h * 0.12 + 110 * unit), fill=(255, 180, 0))
    d.polygon([(0, h), (0, h * 0.7), (w * 0.3, h * 0.45), (w * 0.55, h * 0.72), (w * 0.75, h * 0.55), (w, h * 0.75), (w, h)], fill=(24, 194, 73))
    d.polygon([(0, h), (0, h * 0.85), (w * 0.4, h * 0.7), (w, h * 0.88), (w, h)], fill=(20, 150, 60))
    ids = sorted(ON_ASSET.get(asset_id(n), ()))
    for k, pid in enumerate(ids):
        face(d, int(w * (0.3 + 0.4 * k / max(1, len(ids)) + 0.1)), int(h * 0.78), round(70 * unit), SKIN[int(pid[-1]) % 4 - 1])
    out = io.BytesIO()
    im.save(out, "JPEG", quality=80)
    return out.getvalue()


def person_thumb(idx: int) -> bytes:
    im = Image.new("RGB", (250, 250), [(250, 41, 33), (237, 121, 181), (255, 180, 0), (30, 131, 247), (24, 194, 73)][idx % 5])
    face(ImageDraw.Draw(im), 125, 125, 80, SKIN[idx % 4])
    out = io.BytesIO()
    im.save(out, "JPEG", quality=80)
    return out.getvalue()


def filtered(body: dict) -> list[dict]:
    ids = set(body.get("personIds") or [])
    out = [a for a in ASSETS if ids <= ON_ASSET[a["id"]]]
    for key, ok in (("takenAfter", lambda t, b: t >= b), ("takenBefore", lambda t, b: t <= b)):
        if key in body:
            bound = datetime.fromisoformat(body[key].replace("Z", "+00:00"))
            out = [a for a in out if ok(datetime.fromisoformat(a["fileCreatedAt"].replace("Z", "+00:00")), bound)]
    by_id = {p["id"]: p for p in PEOPLE}
    return [{**a, "people": [by_id[i] for i in sorted(ON_ASSET[a["id"]])] if body.get("withPeople") else []} for a in out]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # quiet
        pass

    def send(self, status: int, payload, ctype: str = "application/json") -> None:
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        path, q = url.path, parse_qs(url.query)
        if path == "/api/server/version":
            return self.send(200, {"major": 3, "minor": 3, "patch": 1})
        if path == "/api/albums":
            return self.send(200, [{"id": ALBUM_ID, "albumName": "Frame", "assetCount": len(ASSETS)}])
        if path == "/api/people":
            size, page = int(q.get("size", ["500"])[0]), int(q.get("page", ["1"])[0])
            if not 1 <= size <= 1000 or page < 1:
                return self.send(400, {"message": "Validation failed"})
            chunk = PEOPLE[(page - 1) * size: page * size]
            return self.send(200, {"people": chunk, "hasNextPage": page * size < len(PEOPLE), "total": len(PEOPLE), "hidden": 0})
        m = re.fullmatch(r"/api/people/([^/]+)/thumbnail", path)
        if m:
            idx = next((i for i, p in enumerate(PEOPLE) if p["id"] == m.group(1)), None)
            return self.send(404, {"message": "Not found"}) if idx is None else self.send(200, person_thumb(idx), "image/jpeg")
        m = re.fullmatch(r"/api/assets/([^/]+)/thumbnail", path)
        if m:
            if PHOTOS:
                kind = "preview" if q.get("size", [""])[0] == "preview" else "thumbnail"
                data = PHOTOS.get(m.group(1), {}).get(kind)
                return self.send(404, {"message": "Not found"}) if data is None else self.send(200, data, "image/jpeg")
            n = next((i + 1 for i, a in enumerate(ASSETS) if a["id"] == m.group(1)), None)
            return self.send(404, {"message": "Not found"}) if n is None else self.send(200, picture(n), "image/jpeg")
        self.send(404, {"message": "Not found"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        bad = [i for i in body.get("personIds") or [] if not UUID.match(i)]
        if bad:
            return self.send(400, {"message": "Validation failed"})
        path = urlparse(self.path).path
        if path == "/api/search/random":
            return self.send(200, filtered(body)[: body.get("size", 250)])
        if path == "/api/search/metadata":
            items = filtered(body)
            return self.send(200, {"assets": {"items": items, "nextPage": None, "count": len(items), "total": len(items)}})
        self.send(404, {"message": "Not found"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="A tiny fake Immich for development and screenshots.")
    ap.add_argument("port", nargs="?", type=int, default=18900)
    ap.add_argument("--photos", type=Path, help="serve the pictures in this folder instead of generated ones")
    args = ap.parse_args()
    if args.photos:
        load_photos(args.photos)
    print(f"Demo Immich on http://127.0.0.1:{args.port} ({len(ASSETS)} {'photos from ' + str(args.photos) if args.photos else 'generated pictures only'})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
