"""Slides: nothing is cropped; photos that do not suit the screen's shape are shown in pairs."""

import asyncio
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.frame import Frame, FrameError, compose, slide_parts
from app.immich import Photo, _dims, _photo
from app.main import create_app
from app.settings import Effective
from conftest import TOKEN, asset, jpeg, landscape, upright

RED, GREEN, BLUE, YELLOW, GREY = (220, 30, 30), (30, 200, 30), (30, 30, 220), (230, 220, 30), (128, 128, 128)
DEVICE = "192.168.1.50"


def aid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def img(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def near(px, colour, tol=45) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(px, colour))


# ---- compose -----------------------------------------------------------------------------

@pytest.mark.parametrize("w,h", [(1024, 768), (768, 1024)])
@pytest.mark.parametrize("src", [(4000, 3000), (2000, 2000), (3000, 4000), (400, 300)])
def test_single_slide_is_exactly_the_screen(w, h, src):
    assert img(compose([jpeg(*src)], w, h)).size == (w, h)


@pytest.mark.parametrize("w,h", [(1024, 768), (768, 1024)])
def test_pair_is_exactly_the_screen(w, h):
    assert img(compose([jpeg(3000, 4000), jpeg(3000, 4000)], w, h)).size == (w, h)


def test_landscape_photo_keeps_all_four_borders():
    src = Image.new("RGB", (2000, 1000), GREY)
    for box, colour in (((0, 0, 2000, 60), RED), ((0, 940, 2000, 1000), GREEN),
                        ((0, 60, 60, 940), BLUE), ((1940, 60, 2000, 940), YELLOW)):
        src.paste(colour, box)
    buf = io.BytesIO()
    src.save(buf, "JPEG", quality=95)
    out = img(compose([buf.getvalue()], 1024, 768))  # fitted to 1024 x 512, centred at y = 128
    assert out.size == (1024, 768)
    assert near(out.getpixel((512, 128 + 10)), RED)
    assert near(out.getpixel((512, 128 + 512 - 10)), GREEN)
    assert near(out.getpixel((10, 384)), BLUE)
    assert near(out.getpixel((1013, 384)), YELLOW)
    assert near(out.getpixel((512, 384)), GREY)
    # The bands above and below are the darkened blur, not the photo itself.
    assert sum(out.getpixel((512, 40))) < sum(RED)


def test_upright_single_is_whole_and_centred():
    out = img(compose([jpeg(900, 1200, RED)], 1024, 768))  # fitted to 576 x 768
    assert near(out.getpixel((512, 5)), RED) and near(out.getpixel((512, 762)), RED)
    assert near(out.getpixel((512 - 280, 384)), RED) and near(out.getpixel((512 + 280, 384)), RED)


def test_pair_halves_come_from_the_right_photos():
    side = img(compose([jpeg(900, 1200, RED), jpeg(900, 1200, BLUE)], 1024, 768))
    assert near(side.getpixel((256, 384)), RED) and near(side.getpixel((768, 384)), BLUE)
    stack = img(compose([jpeg(1200, 900, RED), jpeg(1200, 900, BLUE)], 768, 1024))
    assert near(stack.getpixel((384, 256)), RED) and near(stack.getpixel((384, 768)), BLUE)


def test_unreadable_part_is_left_out_and_none_is_an_error():
    out = img(compose([b"not a jpeg", jpeg(900, 1200, BLUE)], 1024, 768))
    assert out.size == (1024, 768) and near(out.getpixel((512, 384)), BLUE)
    with pytest.raises(ValueError):
        compose([b"nope"], 1024, 768)


def test_slide_parts():
    a, b = aid(1), aid(2)
    assert slide_parts(a) == [a] and slide_parts(f"{a}+{b}") == [a, b]
    for bad in ("x", f"{a}+x", f"{a}+{a}", f"{a}+{b}+{aid(3)}", f"{a}\n", "", f"{a}+"):
        with pytest.raises(KeyError):
            slide_parts(bad)


# ---- sizes from Immich --------------------------------------------------------------------

def test_dims_use_immich_width_height_as_shown():
    # Real server check: orientation 6/8 assets have width/height already rotated (match the preview).
    assert _dims({"width": 3000, "height": 4000}, {"orientation": "6", "exifImageWidth": 4000, "exifImageHeight": 3000}) == (3000, 4000)
    assert _dims({"width": 4000, "height": 3000}, {"orientation": "1"}) == (4000, 3000)


def test_dims_fallback_to_exif_swaps_for_quarter_turns():
    assert _dims({}, {"orientation": "6", "exifImageWidth": 4000, "exifImageHeight": 3000}) == (3000, 4000)
    assert _dims({}, {"orientation": "1", "exifImageWidth": 4000, "exifImageHeight": 3000}) == (4000, 3000)
    assert _dims({"width": None}, {}) == (0, 0)


def test_unknown_size_counts_as_landscape():
    p = _photo(asset(1))
    assert (p.width, p.height) == (0, 0) and not p.upright
    assert _photo(upright(2)).upright and not _photo(landscape(3)).upright
    assert not Photo("s", None, p.local, 1000, 1040).upright  # within 5 %: square, landscape


# ---- pairing ------------------------------------------------------------------------------

def run_frame(immich, steps, otd=None):
    async def go():
        f = Frame(immich, lambda: Effective())
        try:
            if otd:
                from datetime import date
                f._start_on_this_day(await f.album_id(), date.today())
                await f._otd_task
            return [await step(f) for step in steps]
        finally:
            await f.close()
    return asyncio.run(go())


def ids_of(slide):
    return [p["id"] for p in slide["photos"]]


def randoms(fake):
    return sum(1 for c in fake.calls if c[1] == "/api/search/random")


def test_upright_on_landscape_screen_is_paired_with_another_upright(immich, fake):
    fake.random_assets = [upright(1), landscape(2), upright(3)]
    [s] = run_frame(immich, [lambda f: f.next_photo(1024, 768)])
    assert ids_of(s) == [aid(3), aid(1)] and s["id"] == f"{aid(3)}+{aid(1)}"
    assert s["caption"].count("  |  ") == 1 and s["on_this_day"] is False


def test_upright_without_partner_is_single_after_one_extra_batch(immich, fake):
    fake.random_assets = [landscape(2), upright(1)]
    [s] = run_frame(immich, [lambda f: f.next_photo(1024, 768)])
    assert ids_of(s) == [aid(1)] and s["id"] == aid(1) and "|" not in s["caption"]
    assert randoms(fake) == 2  # the first batch and at most one more


def test_landscape_on_landscape_screen_is_single(immich, fake):
    fake.random_assets = [landscape(1), landscape(2)]
    [s] = run_frame(immich, [lambda f: f.next_photo(1024, 768)])
    assert ids_of(s) == [aid(2)] and randoms(fake) == 1


def test_upright_screen_flips_the_rule(immich, fake):
    fake.random_assets = [upright(1), landscape(2), landscape(3)]
    a, b = run_frame(immich, [lambda f: f.next_photo(768, 1024)] * 2)
    assert ids_of(a) == [aid(3), aid(2)] and ids_of(b) == [aid(1)]


def test_unknown_size_pairs_like_landscape(immich, fake):
    fake.random_assets = [asset(1), asset(2)]
    tall = run_frame(immich, [lambda f: f.next_photo(768, 1024)])
    wide = run_frame(immich, [lambda f: f.next_photo(1024, 768)])
    assert len(tall[0]["photos"]) == 2 and len(wide[0]["photos"]) == 1


def test_partner_is_marked_recent(immich, fake):
    fake.random_assets = [upright(1), upright(2), upright(3), upright(4)]
    a, b = run_frame(immich, [lambda f: f.next_photo(1024, 768)] * 2)
    assert len(set(ids_of(a) + ids_of(b))) == 4


def otd_asset(n, years_back, maker):
    from datetime import date
    t = date.today()
    return maker(n, taken=f"{t.year - years_back}-{t.month:02d}-{t.day:02d}T10:00:00.000Z")


def test_on_this_day_partner_comes_from_on_this_day(immich, fake):
    from datetime import date
    t = date.today()
    fake.by_day[(t.year - 2, t.month, t.day)] = [otd_asset(90, 2, upright), otd_asset(91, 2, upright)]
    fake.random_assets = [upright(1)]
    [s] = run_frame(immich, [lambda f: f.next_photo(1024, 768)], otd=True)
    assert sorted(ids_of(s)) == [aid(90), aid(91)] and s["on_this_day"] is True
    assert all(p["on_this_day"] for p in s["photos"])


def test_on_this_day_without_partner_is_single_not_mixed_with_random(immich, fake):
    from datetime import date
    t = date.today()
    fake.by_day[(t.year - 2, t.month, t.day)] = [otd_asset(90, 2, upright), otd_asset(91, 2, landscape)]
    fake.random_assets = [upright(1), upright(2)]
    s = run_frame(immich, [lambda f: f.next_photo(1024, 768)] * 2, otd=True)
    assert [ids_of(x) for x in s] in ([[aid(90)], [aid(91)]], [[aid(91)], [aid(90)]])


def test_pair_and_its_parts_are_readable_and_one_failed_part_shows_the_other(immich, fake):
    fake.random_assets = [upright(1), upright(2)]
    fake.images = {aid(1): jpeg(900, 1200, RED), aid(2): jpeg(900, 1200, BLUE)}

    async def step(f):
        s = await f.next_photo(1024, 768)
        whole = await f.image(s["id"], 1024, 768)
        part = await f.image(aid(1), 1024, 768)
        with pytest.raises(KeyError):
            await f.image(f"{aid(1)}+{aid(3)}", 1024, 768)
        fake.fail_previews = {aid(2)}
        alone = await f.image(s["id"], 768, 1024)  # another size: not cached
        fake.fail_previews = {aid(1), aid(2)}
        with pytest.raises(FrameError):
            await f.image(s["id"], 512, 512)
        return s, whole, part, alone

    [(s, whole, part, alone)] = run_frame(immich, [step])
    left, right = (RED, BLUE) if s["id"].startswith(aid(1)) else (BLUE, RED)
    assert near(img(whole).getpixel((256, 384)), left) and near(img(whole).getpixel((768, 384)), right)
    assert near(img(part).getpixel((512, 384)), RED)
    assert img(alone).size == (768, 1024) and near(img(alone).getpixel((384, 512)), RED)


# ---- routes -------------------------------------------------------------------------------

@pytest.fixture
def client(config, immich):
    with TestClient(create_app(config, immich=immich, token=TOKEN), client=(DEVICE, 50000)) as tc:
        tc.app.state.shared.settings.update({"allow_list": [DEVICE]})
        yield tc


def test_route_not_offered_and_malformed_slides_are_404(client):
    for path in (f"{aid(1)}%2B{aid(2)}", f"{aid(1)}+{aid(2)}", "x%2By", "abc", f"{aid(1)}%2B{aid(1)}"):
        assert client.get(f"/frame/img/{path}").status_code == 404, path


def test_route_offered_pair_both_encodings(client, fake):
    fake.random_assets = [upright(1), upright(2)]
    body = client.get("/frame/next", params={"w": 1024, "h": 768}).json()
    assert len(body["photos"]) == 2 and "+" in body["id"]
    a, b = body["id"].split("+")
    for path in (f"{a}%2B{b}", f"{a}+{b}"):
        r = client.get(f"/frame/img/{path}", params={"w": 1024, "h": 768})
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg", path
        assert img(r.content).size == (1024, 768)


def test_route_next_single_has_one_photo_entry(client, fake):
    fake.random_assets = [landscape(1)]
    body = client.get("/frame/next?w=1024&h=768").json()
    assert body["id"] == aid(1) and [p["id"] for p in body["photos"]] == [aid(1)]
    assert body["photos"][0]["caption"] == body["caption"]
    tall = client.get("/frame/next?w=768&h=1024").json()
    assert len(tall["photos"]) == 1  # one landscape, no partner: alone


def test_frame_css_never_crops():
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "frame.css").read_text(encoding="utf-8")
    assert "background-size: contain" in css and "-webkit-background-size: contain" in css and "cover" not in css
