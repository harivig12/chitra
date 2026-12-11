"""Checks that FakeImmich keeps the shapes verified against Immich v3.3.1 (docs/diagnosis/2026-12-11-immich-people-api.md)."""
import asyncio
import pytest
from app.immich import ImmichError
from conftest import ALBUM_ID, asset, person


def test_people_paging_hidden_and_thumbnail(fake, immich):
    async def run():
        fake.people = [person(1), person(2, ""), person(3, "", hidden=True), person(4, None)]
        fake.people[3]["name"] = ""
        page = (await immich._send("people", "GET", "/api/people", params={"size": 2, "page": 1})).json()
        assert set(page) == {"people", "hasNextPage", "total", "hidden"} and page["hasNextPage"] and page["total"] == 4
        rest = (await immich._send("people", "GET", "/api/people", params={"size": 2, "page": 2})).json()
        assert not rest["hasNextPage"] and len(rest["people"]) == 1  # hidden one left out by default
        assert (await immich._send("thumb", "GET", f"/api/people/{fake.people[0]['id']}/thumbnail")).headers["content-type"] == "image/jpeg"


    asyncio.run(run())

def test_person_ids_means_all_listed_and_dates_are_inclusive(fake, immich):
    async def run():
        fake.people = [person(1), person(2)]
        a, b = (p["id"] for p in fake.people)
        fake.random_assets = [asset(1), asset(2, taken="2016-01-01T00:00:00.000Z"), asset(3)]
        ids = [x["id"] for x in fake.random_assets]
        fake.asset_people = {ids[0]: {a, b}, ids[1]: {a}, ids[2]: {b}}
        async def rnd(**extra):
            body = {"albumIds": [ALBUM_ID], "type": "IMAGE", "size": 50, **extra}
            return (await immich._send("random", "POST", "/api/search/random", json=body)).json()
        assert [x["id"] for x in await rnd(personIds=[a, b])] == [ids[0]]
        assert {x["id"] for x in await rnd(personIds=[a])} == {ids[0], ids[1]}
        assert (await rnd())[0]["people"] == []                       # people only filled with withPeople
        assert len((await rnd(personIds=[a, b], withPeople=True))[0]["people"]) == 2
        edge = "2016-01-01T00:00:00.000Z"
        assert [x["id"] for x in await rnd(takenAfter=edge, takenBefore=edge)] == [ids[1]]


    asyncio.run(run())

def test_bad_filters_are_400_and_missing_permission_is_403(fake, immich):
    async def run():
        body = {"albumIds": [ALBUM_ID], "type": "IMAGE", "size": 5}
        with pytest.raises(ImmichError):
            await immich._send("random", "POST", "/api/search/random", json={**body, "personIds": ["nope"]})
        with pytest.raises(ImmichError):
            await immich._send("random", "POST", "/api/search/random", json={**body, "takenAfter": "2015-01-01"})
        fake.deny_people = True
        with pytest.raises(ImmichError):
            await immich._send("people", "GET", "/api/people")
    asyncio.run(run())

