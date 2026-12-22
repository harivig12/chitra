import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Config  # noqa: E402
from app.immich import Immich  # noqa: E402

ALBUM_ID = "11111111-1111-4111-8111-111111111111"
KEY = "test-key"
TOKEN = "tok_0123456789abcdefghij"


def asset(n: int, taken: str = "2015-06-06T16:12:55.000Z", city: str | None = "Lisbon", **kw):
    return {
        "id": f"00000000-0000-4000-8000-{n:012d}", "type": "IMAGE", "localDateTime": taken, "fileCreatedAt": taken,
        "visibility": "timeline", "isTrashed": False, "exifInfo": {"city": city}, **kw,
    }


def upright(n: int, **kw):
    """A portrait asset (Immich's width/height are as shown, EXIF rotation applied)."""
    return asset(n, width=3000, height=4000, **kw)


def landscape(n: int, **kw):
    return asset(n, width=4000, height=3000, **kw)


def person(n: int, name: str | None = "", hidden: bool = False) -> dict:
    """A person as GET /api/people returns it (name is "" when unnamed). Shape: docs/diagnosis/2026-12-11-immich-people-api.md."""
    return {
        "id": f"22222222-2222-4222-8222-{n:012d}", "name": f"Person {n}" if name == "" else name, "birthDate": None,
        "thumbnailPath": f"/data/thumbs/{n}.jpeg", "isHidden": hidden, "isFavorite": False,
        "updatedAt": "2026-01-01T00:00:00.000Z", "otherPeople": [], "sharedBy": [], "sharedWith": [],
    }
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)$")
def jpeg(w: int = 2000, h: int = 1500, colour: tuple[int, int, int] = (120, 80, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, "JPEG", quality=70)
    return out.getvalue()


class FakeImmich:
    """Answers the calls the frame makes; `fail` makes every call fail with that status."""

    def __init__(self) -> None:
        self.random_assets = [asset(i) for i in range(1, 6)]
        self.by_day: dict[tuple[int, int, int], list[dict]] = {}
        self.albums = [{"id": ALBUM_ID, "albumName": "Frame", "assetCount": 5}]
        self.calls: list[tuple[str, str]] = []
        self.fail: int | None = None
        self.image = jpeg()
        self.people: list[dict] = []                      # GET /api/people rows, in the order Immich returns them
        self.asset_people: dict[str, set[str]] = {}       # asset id -> person ids on it
        self.deny_people = False                          # True: people routes answer 403 (key lacks person.read)
        self.images: dict[str, bytes] = {}                # asset id -> its preview (default: self.image)
        self.fail_previews: set[str] = set()              # asset ids whose preview answers 500
    def _bad(self, field: str, msg: str) -> httpx.Response:
        return httpx.Response(400, json={"message": "Validation failed", "errors": [{"code": "invalid_format", "path": ["body", field], "message": msg}]})
    def _filter(self, body: dict, items: list[dict]) -> httpx.Response | list[dict]:
        """personIds = every listed person on the photo; takenAfter/takenBefore = inclusive instants on fileCreatedAt."""
        ids = body.get("personIds") or []
        if any(not _UUID.match(i) for i in ids):
            return self._bad("personIds", "Invalid UUID")
        for key in ("takenAfter", "takenBefore"):
            if key in body and not _TS.match(body[key]):
                return self._bad(key, "Invalid ISO datetime")
        out = [a for a in items if set(ids) <= self.asset_people.get(a["id"], set())]
        for key, ok in (("takenAfter", lambda t, b: t >= b), ("takenBefore", lambda t, b: t <= b)):
            if key in body:
                bound = datetime.fromisoformat(body[key].replace("Z", "+00:00"))
                out = [a for a in out if ok(datetime.fromisoformat(a["fileCreatedAt"].replace("Z", "+00:00")), bound)]
        if body.get("withPeople"):
            by_id = {p["id"]: p for p in self.people}
            out = [{**a, "people": [by_id[i] for i in sorted(self.asset_people.get(a["id"], ())) if i in by_id]} for a in out]
        else:
            out = [{**a, "people": []} for a in out]
        return out

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        if req.headers.get("x-api-key") != KEY:
            return httpx.Response(401, json={"message": "bad key"})
        if self.fail:
            return httpx.Response(self.fail, json={"message": "nope"})
        path = req.url.path
        if path == "/api/server/version":
            return httpx.Response(200, json={"major": 3, "minor": 3, "patch": 1})
        if path == "/api/albums":
            return httpx.Response(200, json=self.albums)
        if path == "/api/search/random":
            body = json.loads(req.content)
            assert body["albumIds"] == [ALBUM_ID] and body["type"] == "IMAGE"
            got = self._filter(body, self.random_assets)
            return got if isinstance(got, httpx.Response) else httpx.Response(200, json=got[: body.get("size", 250)])
        if path == "/api/search/metadata":
            body = json.loads(req.content)
            after = datetime.fromisoformat(body["takenAfter"].replace("Z", "+00:00"))
            before = datetime.fromisoformat(body["takenBefore"].replace("Z", "+00:00"))
            items = [
                a for day, rows in self.by_day.items() for a in rows
                if after <= datetime(*day, tzinfo=after.tzinfo) <= before
            ]
            got = self._filter({k: v for k, v in body.items() if k not in ("takenAfter", "takenBefore")}, items)
            if isinstance(got, httpx.Response):
                return got
            items = got
            return httpx.Response(200, json={"assets": {"items": items, "nextPage": None, "count": len(items), "total": len(items)}})
        if path == "/api/people" or (path.startswith("/api/people/") and path.endswith("/thumbnail")):
            if self.deny_people:
                return httpx.Response(403, json={"message": "Missing required permission: person.read", "error": "Forbidden", "statusCode": 403})
            if path == "/api/people":
                q = req.url.params
                size, page = int(q.get("size", 500)), int(q.get("page", 1))
                if not 1 <= size <= 1000 or page < 1:
                    return self._bad("size", "Out of range")
                rows = [p for p in self.people if q.get("withHidden") == "true" or not p["isHidden"]]
                chunk = rows[(page - 1) * size: page * size]
                return httpx.Response(200, json={
                    "people": chunk, "hasNextPage": page * size < len(rows),
                    "total": len(self.people), "hidden": sum(1 for p in self.people if p["isHidden"]),
                })
            pid = path.split("/")[3]
            if pid not in {p["id"] for p in self.people}:
                return httpx.Response(404, json={"message": "Not found or no person.read access", "error": "Bad Request", "statusCode": 400})
            return httpx.Response(200, content=self.image, headers={"content-type": "image/jpeg"})
        if path.startswith("/api/assets/") and path.endswith("/thumbnail"):
            aid = path.split("/")[3]
            if aid in self.fail_previews:
                return httpx.Response(500, json={"message": "nope"})
            return httpx.Response(200, content=self.images.get(aid, self.image), headers={"content-type": "image/jpeg"})
        return httpx.Response(404)


@pytest.fixture
def fake() -> FakeImmich:
    return FakeImmich()


@pytest.fixture
def config(tmp_path) -> Config:
    return Config(immich_url="http://immich.test", immich_api_key=KEY, data_dir=tmp_path)


@pytest.fixture
def immich(fake, config) -> Immich:
    return Immich(config.immich_url, KEY, client=httpx.AsyncClient(
        base_url=config.immich_url, headers={"x-api-key": KEY}, transport=httpx.MockTransport(fake)))


# Property tests (hypothesis) run 100 examples with no per-example deadline (the offline suite stays quick).
try:
    from hypothesis import settings as _hyp_settings

    _hyp_settings.register_profile("default", max_examples=100, deadline=None)
    _hyp_settings.load_profile("default")
except ImportError:  # hypothesis is dev-only; plain example tests still run without it
    pass
