import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app

from conftest import TOKEN

APP = Path(__file__).resolve().parent.parent / "app"


DEVICE = "192.168.1.50"


@pytest.fixture
def client(config, immich):
    """A device on the allow-list; tests that need another peer build their own client."""
    app = create_app(config, immich=immich, token=TOKEN)
    with TestClient(app, client=(DEVICE, 50000)) as tc:
        tc.app.state.shared.settings.update({"allow_list": [DEVICE]})
        yield tc


@pytest.fixture
def stranger(config, immich):
    """A device that is not on the list (the TestClient default peer is not even an IP)."""
    with TestClient(create_app(config, immich=immich, token=TOKEN), client=("192.168.1.99", 50000)) as tc:
        yield tc


def test_health_needs_no_token(client):
    assert client.get("/health").json()["status"] == "ok"


@pytest.mark.parametrize("path", ["/frame", "/frame?k=wrong", "/frame/next", "/frame/next?k=wrong", "/frame/img/x?k=wrong"])
def test_nothing_works_without_the_right_token(stranger, fake, path):
    client = stranger
    r = client.get(path)
    assert r.status_code == 403
    assert fake.calls.count(("GET", "/api/albums")) <= 1  # only the start-up check, never from a refused request
    assert "random" not in " ".join(p for _, p in fake.calls)


def test_denied_page_shows_the_device_ip_and_admin_address(stranger):
    r = stranger.get("/frame?k=bad")
    assert r.status_code == 403 and "192.168.1.99" in r.text and ":8781" in r.text
    assert TOKEN not in r.text


def test_root_for_unknown_ip_is_the_not_allowed_page(stranger):
    r = stranger.get("/")
    assert r.status_code == 403 and "192.168.1.99" in r.text and TOKEN not in r.text and "layer-a" not in r.text


def test_root_for_allowed_ip_is_the_frame(client):
    r = client.get("/")
    assert r.status_code == 200 and "layer-a" in r.text and 'data-k=""' in r.text and TOKEN not in r.text


def test_open_mode_lets_anyone_in(config, immich):
    with TestClient(create_app(config, immich=immich, token=TOKEN), client=("10.9.9.9", 1)) as tc:
        tc.app.state.shared.settings.update({"open_mode": True})
        assert tc.get("/").status_code == 200 and tc.get("/frame/next").status_code == 200


def test_token_link_still_works_for_an_unlisted_device(stranger):
    r = stranger.get(f"/?k={TOKEN}")
    assert r.status_code == 200 and f'data-k="{TOKEN}"' in r.text
    assert stranger.get(f"/frame/next?k={TOKEN}").status_code == 200


def test_same_rule_on_next_and_image(stranger, client):
    assert stranger.get("/frame/next").status_code == 403 and "error" in stranger.get("/frame/next").json()
    img = stranger.get("/frame/img/00000000-0000-4000-8000-000000000001")
    assert img.status_code == 403 and img.content == b""
    assert client.get("/frame/next").status_code == 200


def test_forwarded_for_is_ignored(stranger):
    for h in ({"X-Forwarded-For": DEVICE}, {"X-Real-IP": DEVICE}, {"Forwarded": f"for={DEVICE}"}):
        assert stranger.get("/", headers=h).status_code == 403
        assert stranger.get("/frame/next", headers=h).status_code == 403


def test_settings_change_reaches_the_next_photo(client, fake):
    assert client.get("/frame/next").json()["settings"]["interval_s"] == 10
    client.app.state.shared.settings.update({"interval_s": 30})
    assert client.get("/frame/next").json()["settings"]["interval_s"] == 30


def test_page_starts_with_the_saved_settings(client):
    # Night mode switched off must be known before any photo is fetched; otherwise the page
    # starts dark from its built-in guess and, being dark, never asks for the real settings.
    import html as _html
    import json as _json
    import re as _re

    client.app.state.shared.settings.update({"night": False, "night_start": "21:00", "interval_s": 25})
    page = client.get("/").text
    cfg = _json.loads(_html.unescape(_re.search(r'data-cfg="([^"]*)"', page).group(1)))
    assert cfg["night"] is False and cfg["night_start"] == "21:00" and cfg["interval_s"] == 25


def test_removing_the_ip_takes_effect_at_once(client):
    assert client.get("/frame/next").status_code == 200
    client.app.state.shared.settings.update({"allow_list": []})
    assert client.get("/frame/next").status_code == 403


def test_admin_assets_are_404_on_the_frame_port(client):
    assert client.get("/static/admin.js").status_code == 404 and client.get("/admin").status_code == 404


def test_frame_page_with_token(stranger):
    client = stranger
    r = client.get(f"/frame?k={TOKEN}")
    assert r.status_code == 200 and f'data-k="{TOKEN}"' in r.text
    assert "frame.js" in r.text and "no-store" in r.headers["cache-control"]


def test_security_headers(client):
    h = client.get(f"/frame?k={TOKEN}").headers
    assert "script-src 'self'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer"


def test_next_and_image_round_trip(client, fake):
    r = client.get(f"/frame/next?k={TOKEN}")
    body = r.json()
    assert r.status_code == 200 and body["settings"]["interval_s"] == 10 and body["caption"]
    img = client.get(f"/frame/img/{body['id']}", params={"k": TOKEN, "w": 1024, "h": 768})
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert Image.open(__import__("io").BytesIO(img.content)).size == (1024, 768)
    assert "private" in img.headers["cache-control"]


def test_unoffered_photo_is_404_even_with_the_token(client):
    r = client.get("/frame/img/00000000-0000-4000-8000-000000000001", params={"k": TOKEN})
    assert r.status_code == 404


def test_immich_down_is_a_message_not_a_crash(config, immich, fake):
    with TestClient(create_app(config, immich=immich, token=TOKEN)) as tc:
        fake.fail = 500
        r = tc.get(f"/frame/next?k={TOKEN}")
        assert r.status_code == 503 and "HTTP 500" in r.json()["error"]
        assert tc.get("/frame/img/00000000-0000-4000-8000-000000000001", params={"k": TOKEN}).status_code == 404


def test_refusals_are_logged_without_the_token(stranger, caplog):
    with caplog.at_level("WARNING"):
        stranger.get("/frame?k=guess-1234")
        stranger.get("/frame")
    text = caplog.text
    assert "refused for 192.168.1.99" in text and "wrong link token" in text and "IP not on the allow-list" in text
    assert "guess-1234" not in text


def test_startup_says_what_it_found(config, immich, caplog):
    with caplog.at_level("INFO"):
        with TestClient(create_app(config, immich=immich, token=TOKEN)):
            pass
    assert "album found" in caplog.text and "Frame" in caplog.text and TOKEN not in caplog.text


# The page must run on Safari 9 (iOS 9): no ES2015+ and no fetch/Promise.
@pytest.mark.parametrize("name", ["frame.js", "frame_time.js", "frame_nav.js"])
def test_scripts_are_es5(name):
    src = (APP / "static" / name).read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    for bad in (r"=>", r"\bconst\b", r"\blet\b", r"`", r"\bfetch\(", r"\bPromise\b", r"\basync\b", r"\.includes\(", r"\bclass\b", r"\.\.\."):
        assert not re.search(bad, code), f"{name} uses {bad}"


def test_page_has_no_inline_script_or_style():
    for name in ("frame.html", "denied.html"):
        txt = (APP / "templates" / name).read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", txt) and "style=" not in txt and "onclick=" not in txt


def test_css_has_no_modern_only_features():
    css = (APP / "static" / "frame.css").read_text(encoding="utf-8")
    assert "var(--" not in css and "display: grid" not in css and "display:grid" not in css
