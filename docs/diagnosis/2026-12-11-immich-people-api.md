# Immich people and `personIds` API shapes (v3.3.1)

Checked 2026-12-11 against a real server from inside its container (script copied in, key passed as an environment variable, nothing stored). Only field names, types, counts and status codes were recorded. No names, ids or photo content.

## Changes to the design (read first)

1. **`/api/people` returns unnamed people too, and most of them are unnamed.** In the first 1000 rows most had an empty `name` (a string `""`, not null). `withHidden=false` does not remove them. `people()` must drop empty names itself. On a large library that means paging through every person to find the few named ones.
2. **The list is not sorted by name** and is not named-first. Sort in the app (design already says so).
3. **Max page `size` is 1000** (5000 gives 400). The default is 500. Use `size=1000`.
4. **`hidden` is a count** in the page envelope (`{people, hasNextPage, total, hidden}`). `total` counts every person including unnamed. Do not use `total` as the number of named people.
5. **Asset search results have `people: []` unless `withPeople: true` is sent.** The design's "filter returned photos" step must not rely on `people` for `/api/search/random` unless it asks for it. Not needed for `personIds` filtering, which is done by Immich.
6. **Photo dates:** `localDateTime` is the wall-clock time written as if it were UTC (`...Z`), and `fileCreatedAt` is the real instant. They differ by the zone offset (a few hours on a sampled photo; nearly every sampled photo differed). `takenAfter` and `takenBefore` compare against the **real instant** (`fileCreatedAt`), not `localDateTime`. So the one-day padding plus a filter on `localDateTime` is right, and `in_range` must use `localDateTime`.
7. **`takenAfter` / `takenBefore` need a full ISO datetime.** A date-only string (`2015-01-01`) is rejected with 400. `...T00:00:00Z`, `...T00:00:00.000Z` and `...T00:00:00.000+05:45` are accepted.
8. **Both bounds are inclusive** (a photo exactly at `takenAfter` or exactly at `takenBefore` is returned).
9. **`takenAfter` later than `takenBefore` is not an error** (200). Validate in the app.
10. **Not verified:** the response for a key without `person.read`. Making a restricted key means creating an API key on Immich, which is a write, so it was not done. `GET /api/api-keys/me` works with this key (200, fields below) and lists the permissions. The real key has all four needed permissions. The 403 body in `FakeImmich` is a guess; the client must key off the status code (403), not the message.

Everything else matched the design.

## Verified shapes

### `GET /api/people`

Query: `size` (1 to 1000, default 500), `page` (from 1), `withHidden` (true or false).

```
200 application/json
{ "people": [Person], "hasNextPage": bool, "total": int, "hidden": int }
Person = { id: str, name: str ("" when unnamed), birthDate: str|null, thumbnailPath: str,
           isHidden: bool, isFavorite: bool, updatedAt: str,
           otherPeople: [], sharedBy: [], sharedWith: [] }
```

Paging: pages are disjoint; `hasNextPage` is true until the last page. No hidden people existed to test the hidden flag against (`hidden` was 0), so `withHidden` behaviour is unverified; `isHidden` is a bool on each person, so filter on it as well.

### `GET /api/people/{id}/thumbnail`

- Known person: 200, `image/jpeg`, JPEG bytes.
- Unknown id (valid UUID): 404, JSON `{message: str}`.

### `POST /api/search/random`

Body fields accepted: `albumIds`, `type`, `size`, `visibility`, `withExif`, `withPeople`, `personIds`, `takenAfter`, `takenBefore`.

- Response is a bare JSON list of assets.
- `personIds: [A]` returned only photos with A. `personIds: [A, B]` returned only photos with both (checked with `withPeople: true`, 50 of 50).
- A `takenAfter`/`takenBefore` window returned only photos inside it.

### `POST /api/search/metadata`

Same fields plus `page` (from 1) and `size` (250 worked).

```
200 { "assets": { items: [Asset], total: int, count: int, nextPage: str|null, nextCursor: null, facets: [] } }
```

- `nextPage` is a string number, or null on the last page (the existing client already does `int(...)`).
- **`personIds` means all listed people** (AND). A two-person search returned only photos with both, far fewer than a one-person search, and some of the one-person photos lacked the second person. "Any" needs one query per person, as designed.
- Asset keys: `checksum, createdAt, duplicateId, duration, fileCreatedAt, fileModifiedAt, hasMetadata, height, id, isArchived, isEdited, isFavorite, isOffline, isTrashed, libraryId, livePhotoVideoId, localDateTime, originalFileName, originalMimeType, originalPath, ownerId, people, resized, thumbhash, type, updatedAt, visibility, width`.
- With `withPeople: true`, each `people` entry has the same fields as a Person (no `faces` key).

### Errors

- `personIds` entry that is not a UUID: 400, `{message, errors: [{origin, code, format, pattern, path, message}]}`.
- `personIds` with a valid but unknown UUID: 200 with zero items.
- Bad date format: 400, same `errors` shape.

### `GET /api/api-keys/me`

200, fields `createdAt, id, name, permissions, updatedAt`. Could give a "which permission is missing" hint. Whether it works for a key with fewer permissions was not checked, so treat failure as "unknown". The requirements do not need it.

## What was changed in tests

`tests/conftest.py` `FakeImmich` now serves `/api/people` (paging, `size` limit 1000, hidden filter), the person thumbnail route (404 for unknown), `personIds` with AND semantics, inclusive `takenAfter`/`takenBefore` on `fileCreatedAt`, 400 for non-UUID ids and non-ISO dates, `people: []` unless `withPeople`, and `deny_people` for the 403 case. `tests/test_fake_immich.py` pins these.
