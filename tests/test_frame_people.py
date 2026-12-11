import asyncio

import pytest

from app.frame import Frame, FrameError
from app.immich import ImmichError
from app.settings import Effective

from conftest import asset, person

A, B = person(1, "Asha")["id"], person(2, "Ben")["id"]


def setup_people(fake, on):
    fake.people = [person(2, "Ben"), person(1, "Asha"), {**person(3, "x"), "name": ""}, person(4, "Hidden", hidden=True)]
    fake.random_assets = [asset(i) for i in range(1, 7)]
    fake.asset_people = {a["id"]: set(s) for a, s in zip(fake.random_assets, on)}


def run_frame(immich, get, n=1):
    async def go():
        f = Frame(immich, get)
        try:
            return [await f.next_photo() for _ in range(n)]
        finally:
            await f.close()
    return asyncio.run(go())


def test_people_are_named_visible_and_sorted(immich, fake):
    setup_people(fake, [[]] * 6)
    assert [p["name"] for p in asyncio.run(immich.people())] == ["Asha", "Ben"]


def test_people_pages_are_all_read(immich, fake):
    fake.people = [person(i, f"N{i:04d}") for i in range(1, 1202)]
    assert len(asyncio.run(immich.people())) == 1201


def test_people_403_names_the_permission(immich, fake):
    fake.deny_people = True
    with pytest.raises(ImmichError, match="person.read"):
        asyncio.run(immich.people())


def test_together_shows_only_photos_with_everyone(immich, fake):
    setup_people(fake, [[A, B], [A], [B], [A, B], [], []])
    got = run_frame(immich, lambda: Effective(people=(A, B), people_mode="together", on_this_day=False), 2)
    assert {g["id"][-1] for g in got} == {"1", "4"}


def test_any_merges_people_without_duplicates(immich, fake):
    setup_people(fake, [[A, B], [A], [B], [], [], []])
    got = run_frame(immich, lambda: Effective(people=(A, B), people_mode="any", on_this_day=False), 3)
    assert sorted(g["id"][-1] for g in got) == ["1", "2", "3"]


def test_unknown_people_are_dropped_and_none_known_is_an_error(immich, fake):
    setup_people(fake, [[A]] * 6)
    ghost = "99999999-9999-4999-8999-999999999999"
    assert run_frame(immich, lambda: Effective(people=(ghost, A), on_this_day=False))
    with pytest.raises(FrameError, match="No photos match the album, people and dates"):
        run_frame(immich, lambda: Effective(people=(ghost,), on_this_day=False))


def test_unreadable_people_list_uses_the_chosen_ids(immich, fake):
    setup_people(fake, [[A]] * 6)
    fake.deny_people = True
    assert run_frame(immich, lambda: Effective(people=(A,), on_this_day=False))


def test_date_range_is_inclusive_on_the_photos_own_date(immich, fake):
    fake.random_assets = [
        asset(1, "2019-12-31T23:30:00.000Z"), asset(2, "2020-01-01T00:10:00.000Z"),
        asset(3, "2020-01-31T23:50:00.000Z"), asset(4, "2020-02-01T00:10:00.000Z"),
    ]
    got = run_frame(immich, lambda: Effective(date_from="2020-01-01", date_to="2020-01-31", on_this_day=False), 2)
    assert sorted(g["id"][-1] for g in got) == ["2", "3"]


def test_nothing_matching_gives_the_no_match_message(immich, fake):
    fake.random_assets = [asset(1, "2015-06-06T10:00:00.000Z")]
    with pytest.raises(FrameError, match="No photos match"):
        run_frame(immich, lambda: Effective(date_from="2020-01-01", on_this_day=False))


def test_changing_the_selection_drops_the_queue(immich, fake):
    setup_people(fake, [[A], [A], [B], [B], [B], [B]])
    state = {"e": Effective(people=(A,), on_this_day=False)}

    async def go():
        f = Frame(immich, lambda: state["e"])
        first = await f.next_photo()
        state["e"] = Effective(people=(B,), on_this_day=False)
        second = await f.next_photo()
        await f.close()
        return first, second

    first, second = asyncio.run(go())
    assert first["id"][-1] in "12" and second["id"][-1] in "3456"


def test_on_this_day_skips_years_outside_the_range(immich, fake):
    from datetime import date
    today = date.today()
    for y in (2, 5):
        fake.by_day[(today.year - y, today.month, today.day)] = [asset(90 + y, f"{today.year - y}-{today.month:02d}-{today.day:02d}T10:00:00.000Z")]

    async def go():
        f = Frame(immich, lambda: Effective(date_from=f"{today.year - 3}-01-01"))
        f._start_on_this_day(await f.album_id(), today)
        await f._otd_task
        got = [p.id[-2:] for p in f._otd_queue]
        await f.close()
        return got

    assert asyncio.run(go()) == ["92"]
