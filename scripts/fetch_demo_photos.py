#!/usr/bin/env python3
"""Download 16 sample photos for the demo (stdlib only).
    python scripts/fetch_demo_photos.py [DIR]      # default ./demo-photos
The photos come from Lorem Picsum (https://picsum.photos), which serves Unsplash photos that are free to use
under the Unsplash license. DIR gets photo-01.jpg ... photo-16.jpg (2000 px on the long side) and CREDITS.md.
Then run: python scripts/demo_immich.py 18900 --photos DIR
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

LIST_URL = "https://picsum.photos/v2/list?page=1&limit=100"
# Fixed picks: a mix of wide, upright and 4:3 photos.
PHOTO_IDS = [436, 369, 116, 13, 557, 68, 719, 57, 75, 78, 508, 520, 806, 870, 95, 147]
LONG_SIDE = 2000
PAUSE_S = 1.0
HEADERS = {"User-Agent": "chitra-demo-fetch"}


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_list() -> dict:
    """Picsum's photo list, as {id: entry}."""
    return {int(p["id"]): p for p in json.loads(_get(LIST_URL))}


def photo_url(entry: dict) -> str:
    """Download URL for one list entry, 2000 px on the long side, keeping the aspect ratio."""
    w, h = int(entry["width"]), int(entry["height"])
    scale = LONG_SIDE / max(w, h)
    return "https://picsum.photos/id/%d/%d/%d.jpg" % (int(entry["id"]), round(w * scale), round(h * scale))


def credits_text(entries: list) -> str:
    lines = [
        "# Photo credits",
        "From [Lorem Picsum](https://picsum.photos); the photos are from Unsplash and free to use under the "
        "[Unsplash license](https://unsplash.com/license).",
        "| File | Author | Unsplash URL | Picsum id |",
        "|---|---|---|---|",
    ]
    for n, e in enumerate(entries, 1):
        lines.append("| photo-%02d.jpg | %s | %s | %s |" % (n, e["author"], e["url"], e["id"]))
    return "\n".join(lines) + "\n"


def main(argv, download=_get, lister=fetch_list, sleep=time.sleep) -> int:
    out = Path(argv[0] if argv else "demo-photos")
    out.mkdir(parents=True, exist_ok=True)
    listing = lister()
    missing = [i for i in PHOTO_IDS if i not in listing]
    if missing:
        print("Picsum no longer lists ids %s" % missing, file=sys.stderr)
        return 1
    entries = [listing[i] for i in PHOTO_IDS]
    for n, e in enumerate(entries, 1):
        target = out / ("photo-%02d.jpg" % n)
        if not target.exists():
            target.write_bytes(download(photo_url(e)))
            print("saved", target)
            sleep(PAUSE_S)
    (out / "CREDITS.md").write_text(credits_text(entries), encoding="utf-8")
    print("done:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
