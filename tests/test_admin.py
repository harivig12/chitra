import dataclasses
import logging

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.admin import clean_username, create_admin_app
from app.config import Config
from app.state import build_state

from conftest import ALBUM_ID, KEY, person

PASSWORD = "first-pass-123"
NEW_PASSWORD = "second-pass-456"


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)


def make(config, immich, token=None):
    state = build_state(config, immich, token)
    state.admin.ensure(PASSWORD)
    app = create_admin_app(state)
    return state, app


@pytest.fixture
def parts(config, immich):
    state, app = make(config, immich)
    with TestClient(app, base_url="http://frame.lan:8781") as client:
        yield state, client


def signin(client, password=PASSWORD, username="admin"):
    return client.post("/api/signin", json={"username": username, "password": password})


def login(client, change=True) -> dict:
    """Sign in and (by default) get past the forced change. Returns the CSRF header."""
    csrf = signin(client).json()["csrf"]
    if change:
        r = client.post("/api/password", json={"current": PASSWORD, "new": NEW_PASSWORD}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200
    return {"X-CSRF-Token": csrf}


# ---- sessions ------------------------------------------------------------------------------

def test_no_session_is_refused(parts):
    _, c = parts
    for method, path in [("get", "/api/settings"), ("get", "/api/session"), ("get", "/api/albums"), ("get", "/api/people"),
                         ("get", "/api/token"), ("put", "/api/settings"), ("post", "/api/token/new"), ("post", "/api/password"),
                         ("get", "/api/people/22222222-2222-4222-8222-000000000001/thumbnail")]:
        assert getattr(c, method)(path).status_code == 401, path
    assert c.get("/health").json()["status"] == "ok"


def test_page_view_follows_the_session(parts):
    _, c = parts
    assert 'data-view="signin"' in c.get("/").text
    csrf = signin(c).json()["csrf"]
    assert 'data-view="password"' in c.get("/").text
    c.post("/api/password", json={"current": PASSWORD, "new": NEW_PASSWORD}, headers={"X-CSRF-Token": csrf})
    assert 'data-view="admin"' in c.get("/").text


def test_signin_ok_cookie_flags(parts):
    _, c = parts
    r = signin(c)
    assert r.status_code == 200 and r.json()["must_change"] is True
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=604800" in cookie and "path=/" in cookie
    assert "secure" not in cookie
    assert r.headers["x-frame-options"] == "DENY" and "default-src" in r.headers["content-security-policy"]


def test_secure_cookie_only_when_asked(config, immich):
    _, app = make(dataclasses.replace(config, admin_secure_cookie=True), immich)
    with TestClient(app, base_url="https://frame.lan:8781") as c:
        assert "secure" in signin(c).headers["set-cookie"].lower()


def test_signin_wrong_password_and_unknown_user_look_the_same(parts, caplog):
    _, c = parts
    caplog.set_level(logging.INFO, logger="chitra")
    a, b = signin(c, "nope-nope-1"), signin(c, PASSWORD, "someone\nelse")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    text = caplog.text
    assert "wrong password" in text and "unknown user" in text
    assert "someoneelse" in text and "nope-nope-1" not in text and PASSWORD not in text


def test_lockout_after_five_failures_even_with_the_right_password(parts, caplog):
    _, c = parts
    caplog.set_level(logging.INFO, logger="chitra")
    for _ in range(5):
        assert signin(c, "bad-bad-bad").status_code == 401
    r = signin(c)
    assert r.status_code == 429 and "minutes" in r.json()["error"]
    assert "locked out" in caplog.text


def test_forced_change_blocks_other_routes(parts):
    _, c = parts
    csrf = signin(c).json()["csrf"]
    assert c.get("/api/settings").status_code == 403 and c.get("/api/settings").json() == {"error": "password_change_required"}
    assert c.get("/api/session").json()["must_change"] is True
    h = {"X-CSRF-Token": csrf}
    assert c.post("/api/password", json={"current": PASSWORD, "new": "short"}, headers=h).status_code == 400
    assert c.post("/api/password", json={"current": "wrong-one-1", "new": NEW_PASSWORD}, headers=h).status_code == 400
    assert c.post("/api/password", json={"current": PASSWORD, "new": PASSWORD}, headers=h).status_code == 400
    assert c.post("/api/password", json={"current": PASSWORD, "new": NEW_PASSWORD}, headers=h).status_code == 200
    assert c.get("/api/settings").status_code == 200


def test_password_change_ends_other_sessions(parts, config):
    state, c = parts
    csrf = signin(c).json()["csrf"]
    with TestClient(create_admin_app(state), base_url="http://frame.lan:8781") as other:
        signin(other)
        assert other.get("/api/session").status_code == 200
        c.post("/api/password", json={"current": PASSWORD, "new": NEW_PASSWORD}, headers={"X-CSRF-Token": csrf})
        assert other.get("/api/session").status_code == 401
    assert c.get("/api/session").status_code == 200


def test_signout(parts):
    _, c = parts
    h = login(c)
    assert c.post("/api/signout", headers=h).status_code == 200
    assert c.get("/api/session").status_code == 401


# ---- CSRF ----------------------------------------------------------------------------------

def test_csrf_missing_wrong_or_foreign_origin_is_403_and_nothing_changes(parts):
    state, c = parts
    h = login(c)
    body = {"interval_s": 30}
    for headers in ({}, {"X-CSRF-Token": "wrong"}, {**h, "Origin": "http://evil.example"}):
        for method, path, kw in [("put", "/api/settings", {"json": body}), ("delete", "/api/settings/interval_s", {}),
                                 ("post", "/api/token/new", {}), ("post", "/api/signout", {})]:
            assert getattr(c, method)(path, headers=headers, **kw).status_code == 403, (path, headers)
    assert not state.settings.path.exists()
    assert c.get("/api/session").status_code == 200
    ok = c.put("/api/settings", json=body, headers={**h, "Origin": "http://frame.lan:8781"})
    assert ok.status_code == 200


def test_signin_checks_origin(parts):
    _, c = parts
    r = c.post("/api/signin", json={"username": "admin", "password": PASSWORD}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


# ---- settings ------------------------------------------------------------------------------

def test_settings_get_shape_and_no_secrets(parts):
    _, c = parts
    login(c)
    doc = c.get("/api/settings").json()
    assert doc["values"]["album"] == "Frame" and doc["sources"]["album"] == "default"
    assert "immich_api_key" in doc["env_only"] and KEY not in str(doc)


def test_invalid_save_saves_nothing(parts):
    state, c = parts
    h = login(c)
    r = c.put("/api/settings", json={"interval_s": 30, "night_start": "25:00", "bogus": 1}, headers=h)
    assert r.status_code == 400 and set(r.json()["errors"]) == {"night_start", "bogus"}
    assert not state.settings.path.exists()
    assert c.put("/api/settings", json={"immich_api_key": "x"}, headers=h).status_code == 400
    assert c.put("/api/settings", content="[1]", headers={**h, "Content-Type": "application/json"}).status_code == 400
    assert c.put("/api/settings", content="x", headers={**h, "Content-Type": "text/plain"}).status_code == 415


def test_saved_settings_reach_the_frame_and_reset(parts, config, immich, fake):
    from app.main import create_app
    state, c = parts
    h = login(c)
    r = c.put("/api/settings", json={"interval_s": 42, "show_details": False}, headers=h)
    assert r.status_code == 200 and r.json()["values"]["interval_s"] == 42 and r.json()["sources"]["interval_s"] == "admin"
    assert state.settings.path.is_file()
    frame_app = create_app(config, immich, "tok_0123456789abcdefghij")
    with TestClient(frame_app) as f:
        f.app.state.shared = state  # in production both apps share one AppState
        photo = f.get("/frame/next", params={"k": state.token.get()})
        assert photo.status_code == 200
        assert photo.json()["settings"]["interval_s"] == 42 and photo.json()["caption"] == ""
    back = c.delete("/api/settings/interval_s", headers=h)
    assert back.status_code == 200 and back.json()["sources"]["interval_s"] == "default"
    assert c.delete("/api/settings/nope", headers=h).status_code == 400


def test_save_failure_is_500(parts, monkeypatch):
    state, c = parts
    h = login(c)

    def boom(*a, **k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr("app.settings.atomic_write", boom)
    r = c.put("/api/settings", json={"interval_s": 30}, headers=h)
    assert r.status_code == 500 and r.json()["error"] == "Could not save settings: Permission denied"


# ---- Immich lookups ------------------------------------------------------------------------

def test_albums(parts):
    _, c = parts
    login(c)
    assert c.get("/api/albums").json() == [{"id": ALBUM_ID, "name": "Frame", "count": 5}]


def test_immich_down_is_502_with_a_safe_message(parts, fake):
    _, c = parts
    login(c)
    fake.fail = 500
    r = c.get("/api/albums")
    assert r.status_code == 502 and r.json()["error"] == "Immich returned HTTP 500."


def test_people_and_thumbnail(parts, fake):
    state, c = parts
    h = login(c)
    fake.people = [person(2, "Ben"), person(1, "Asha"), {**person(3), "name": ""}]
    gone = person(9)["id"]
    c.put("/api/settings", json={"people": [person(1)["id"], gone]}, headers=h)
    doc = c.get("/api/people").json()
    assert doc == {"people": [{"id": person(1)["id"], "name": "Asha"}, {"id": person(2)["id"], "name": "Ben"}],
                   "missing": [gone], "error": None}
    r = c.get(f"/api/people/{person(1)['id']}/thumbnail")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == fake.image
    assert KEY not in str(r.headers)
    assert c.get("/api/people/not-a-uuid/thumbnail").status_code == 404
    assert c.get(f"/api/people/{person(9)['id']}/thumbnail").status_code == 502


def test_people_without_permission_is_200_with_an_error(parts, fake):
    _, c = parts
    login(c)
    fake.people, fake.deny_people = [person(1, "Asha")], True
    r = c.get("/api/people")
    assert r.status_code == 200 and r.json()["people"] == [] and "person.read" in r.json()["error"]


# ---- token ---------------------------------------------------------------------------------

def test_token_masked_show_and_new(parts, caplog):
    state, c = parts
    h = login(c)
    caplog.set_level(logging.INFO, logger="chitra")
    old = state.token.get()
    info = c.get("/api/token").json()
    assert info["can_change"] is True and old not in info["masked_link"] and info["masked_link"].startswith("http://frame.lan:8780/frame?k=")
    assert c.post("/api/token/show", headers=h).json()["link"] == f"http://frame.lan:8780/frame?k={old}"
    new = c.post("/api/token/new", headers=h).json()["link"]
    assert new != f"http://frame.lan:8780/frame?k={old}" and state.token.get() in new
    assert "New frame link token made" in caplog.text and state.token.get() not in caplog.text


def test_token_new_refused_when_frame_token_is_set(config, immich):
    state, app = make(config, immich, token="tok_from_env_0123456789")
    with TestClient(app, base_url="http://frame.lan:8781") as c:
        h = login(c)
        assert c.get("/api/token").json()["can_change"] is False
        r = c.post("/api/token/new", headers=h)
        assert r.status_code == 409 and "FRAME_TOKEN" in r.json()["error"]
        assert state.token.get() == "tok_from_env_0123456789"


# ---- session info and secrets ---------------------------------------------------------------

def test_session_info(parts):
    _, c = parts
    h = login(c)
    s = c.get("/api/session").json()
    assert s["user"] == "admin" and s["csrf"] == h["X-CSRF-Token"] and s["must_change"] is False
    assert s["frame_address"] == "http://frame.lan:8780" and s["client_ip"]


def test_secrets_never_in_responses_or_logs(parts, caplog):
    state, c = parts
    caplog.set_level(logging.DEBUG)
    h = login(c)
    c.put("/api/settings", json={"allow_list": ["192.168.0.50"]}, headers=h)
    c.get("/api/albums"), c.get("/api/people"), c.get("/api/token")
    signin(c, "wrong-wrong-1")
    seen = " ".join(r.text for r in [c.get("/api/settings"), c.get("/api/session"), c.get("/api/token"), c.get("/")])
    for secret in (KEY, PASSWORD, NEW_PASSWORD, state.token.get()):
        assert secret not in seen and secret not in caplog.text
    assert "192.168.0.50" not in caplog.text


def test_clean_username():
    assert clean_username("a\x00b\nc\u202e" + "x" * 50) == ("abc" + "x" * 50)[:32]
    assert clean_username(5) == ""


# ---- the admin page ---------------------------------------------------------------------------

def test_admin_html_is_csp_clean_and_assets_are_served(parts):
    import re
    _, client = parts
    html = client.get("/").text
    assert 'data-view="signin"' in html and "__VIEW__" not in html
    assert not re.search(r"<script(?![^>]*\ssrc=)", html, re.I), "inline script"
    assert not re.search(r"<style", html, re.I), "inline style block"
    assert not re.search(r"\sstyle\s*=", html, re.I), "style attribute"
    assert not re.search(r"\son[a-z]+\s*=", html, re.I), "on* handler"
    assert not re.search(r"javascript:", html, re.I)
    refs = re.findall(r'(?:src|href)="(/admin-assets/[^"]+)"', html)
    assert {"/admin-assets/admin.js", "/admin-assets/admin.css"} <= set(refs)
    for ref in refs:
        assert client.get(ref).status_code == 200, ref
