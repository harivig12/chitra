import asyncio
import io
from datetime import date

import pytest
from PIL import Image

from app.frame import Frame, FrameError, caption, fit_size, resize_cover
from app.immich import ImmichError, Photo
from app.settings import Effective

from conftest import asset, jpeg


def test_fit_size_clamps_and_rounds_up_to_64():
    assert fit_size(1) == 192  # the 160 px floor, rounded up to a multiple of 64
    assert fit_size(1000) == 1024
    assert fit_size(1024) == 1024
    assert fit_size(99999) == 2048


def test_resize_covers_the_screen_and_never_upscales():
    big = Image.open(io.BytesIO(resize_cover(jpeg(4000, 3000), 1024, 768)))
    assert big.size == (1024, 768)  # exact 4:3 cover
    tall = Image.open(io.BytesIO(resize_cover(jpeg(3000, 4000), 1024, 768)))
    assert tall.width == 1024 and tall.height >= 768  # portrait: width fits, the page crops the rest
    small = Image.open(io.BytesIO(resize_cover(jpeg(400, 300), 1024, 768)))
    assert small.size == (400, 300)


def test_caption():
    p = Photo("a", "Lisbon", __import__("datetime").datetime(2019, 3, 5, 10, 0))
    today = date(2026, 3, 5)
    assert caption(p, today, False) == "Lisbon · 5 Mar 2019"
    assert caption(p, today, True) == "Lisbon · On this day, 7 years ago"
    assert caption(Photo("b", None, p.local.replace(year=2025)), today, True) == "On this day, 1 year ago"


def test_random_photos_do_not_repeat_until_the_batch_is_used(immich, config):
    async def run():
        f = Frame(immich, lambda: Effective())
        ids = [(await f.next_photo())["id"] for _ in range(5)]
        await f.close()
        return ids

    ids = asyncio.run(run())
    assert len(set(ids)) == 5


def test_on_this_day_photos_come_first_then_random(immich, fake, config):
    today = date.today()
    fake.by_day[(today.year - 3, today.month, today.day)] = [
        asset(90, f"{today.year - 3}-{today.month:02d}-{today.day:02d}T10:00:00.000Z", city="Goa")
    ]

    async def run():
        f = Frame(immich, lambda: Effective())
        f._start_on_this_day(await f.album_id(), today)
        await f._otd_task
        first = await f.next_photo()
        second = await f.next_photo()
        await f.close()
        return first, second

    first, second = asyncio.run(run())
    assert first["on_this_day"] and first["caption"] == "Goa · On this day, 3 years ago"
    assert not second["on_this_day"]


def test_on_this_day_off_skips_the_search(immich, fake, config):

    async def run():
        f = Frame(immich, lambda: Effective(on_this_day=False))
        await f.next_photo()
        await f.close()

    asyncio.run(run())
    assert ("POST", "/api/search/metadata") not in fake.calls


def test_videos_trash_and_hidden_are_never_shown(immich, fake, config):
    fake.random_assets = [
        asset(1, type="VIDEO"), asset(2, isTrashed=True), asset(3, visibility="archive"), asset(4, taken="0908-01-01T00:00:00.000Z"), asset(5),
    ]

    async def run():
        f = Frame(immich, lambda: Effective())
        got = (await f.next_photo())["id"]
        await f.close()
        return got

    assert asyncio.run(run()).endswith("5")


def test_empty_album_and_missing_album_give_a_plain_message(immich, fake, config):
    async def first(album):
        f = Frame(immich, lambda: Effective(album=album))
        try:
            await f.next_photo()
        finally:
            await f.close()

    fake.random_assets = []
    with pytest.raises(FrameError, match="no photos"):
        asyncio.run(first("Frame"))
    with pytest.raises(FrameError, match="No Immich album called .*nope.*FRAME_ALBUM"):
        asyncio.run(first("nope"))


def test_only_offered_photos_can_be_read_and_images_are_cached(immich, fake, config):
    async def run():
        f = Frame(immich, lambda: Effective())
        with pytest.raises(KeyError):
            await f.image("00000000-0000-4000-8000-000000000001", 1024, 768)
        pid = (await f.next_photo())["id"]
        a = await f.image(pid, 1000, 700)
        b = await f.image(pid, 1024, 704)  # same 64 px steps: one Immich read
        await f.close()
        return a, b

    a, b = asyncio.run(run())
    assert a == b
    assert sum(1 for c in fake.calls if c[1].endswith("/thumbnail")) == 1


@pytest.mark.parametrize("status,words", [(401, "API key"), (403, "permission"), (500, "HTTP 500")])
def test_immich_errors_have_a_cause(immich, fake, config, status, words):
    fake.fail = status

    async def run():
        f = Frame(immich, lambda: Effective())
        try:
            await f.next_photo()
        finally:
            await f.close()

    with pytest.raises(FrameError, match=words):
        asyncio.run(run())


def test_immich_error_type_is_translated(immich, fake):
    fake.fail = 401
    with pytest.raises(ImmichError, match="401"):
        asyncio.run(immich.albums())
