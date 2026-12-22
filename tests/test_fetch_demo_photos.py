"""Offline test for scripts/fetch_demo_photos.py: the id list, URL and credits building."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("fetch_demo_photos", Path(__file__).resolve().parent.parent / "scripts" / "fetch_demo_photos.py")
fdp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fdp)

LISTING = {i: {"id": str(i), "author": "A%d" % i, "url": "https://unsplash.com/photos/x%d" % i, "width": 4000, "height": 3000}
           for i in fdp.PHOTO_IDS}


def test_ids_are_16_and_unique():
    assert len(fdp.PHOTO_IDS) == 16 and len(set(fdp.PHOTO_IDS)) == 16


def test_photo_url_is_2000_on_long_side():
    assert fdp.photo_url(LISTING[436]) == "https://picsum.photos/id/436/2000/1500.jpg"
    tall = dict(LISTING[436], width=3000, height=4000)
    assert fdp.photo_url(tall).endswith("/1500/2000.jpg")


def test_main_downloads_and_writes_credits(tmp_path):
    urls = []
    code = fdp.main([str(tmp_path)], download=lambda u: urls.append(u) or b"jpg", lister=lambda: LISTING, sleep=lambda s: None)
    assert code == 0 and len(urls) == 16
    assert len(list(tmp_path.glob("photo-*.jpg"))) == 16
    text = (tmp_path / "CREDITS.md").read_text(encoding="utf-8")
    assert "| photo-01.jpg | A436 |" in text and "Unsplash license" in text


def test_main_fails_when_an_id_is_gone(tmp_path):
    short = {k: v for k, v in LISTING.items() if k != 13}
    assert fdp.main([str(tmp_path)], download=lambda u: b"", lister=lambda: short, sleep=lambda s: None) == 1
