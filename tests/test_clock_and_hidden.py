"""The clock switch (show_clock) and hidden photos (hidden_photos)."""
import asyncio
import html
import json
import re
from datetime import date
import pytest
from fastapi.testclient import TestClient
from app import cli
from app import settings as S
from app.config import Config, from_env
from app.frame import Frame
from app.main import create_app
from test_admin import login, parts  # noqa: F401  (the admin app fixture)
from conftest import TOKEN, asset, landscape, upright

CFG = dict(immich_url="http://x", immich_api_key="k")
ENV = {"IMMICH_URL": "http://x", "IMMICH_API_KEY": "k"}
H1 = "00000000-0000-4000-8000-000000000001"
H2 = "00000000-0000-4000-8000-000000000002"
id_of = lambda n: f"00000000-0000-4000-8000-{n:012d}"  # noqa: E731


def cfg(tmp_path, **kw):
    return Config(**CFG, data_dir=tmp_path, **kw)


# ---- show_clock ----
def test_show_clock_defaults_true_and_follows_env_then_saved(tmp_path):
    assert from_env(ENV).show_clock is True
    c = from_env({**ENV, "FRAME_SHOW_CLOCK": "false", "FRAME_DATA_DIR": str(tmp_path)})
    assert c.show_clock is False and "show_clock" in c.env_set
    store = S.SettingsStore(c)
    assert store.effective().show_clock is False and store.effective().sources["show_clock"] == "env"
    store.update({"show_clock": True})
    assert store.effective().show_clock is True and store.effective().sources["show_clock"] == "admin"
    store.reset("show_clock")
    assert store.effective().show_clock is False


def test_show_clock_must_be_boolean():
    assert S.validate({"show_clock": "no"})[1]["show_clock"] == "must be true or false"


def test_page_and_next_carry_show_clock(client):
    client.app.state.shared.settings.update({"show_clock": False})
    page = client.get("/").text
    assert json.loads(html.unescape(re.search(r'data-cfg="([^"]*)"', page).group(1)))["show_clock"] is False
    assert client.get("/frame/next").json()["settings"]["show_clock"] is False


@pytest.fixture
def client(config, immich):
    with TestClient(create_app(config, immich=immich, token=TOKEN), client=("192.168.1.50", 50000)) as tc:
        tc.app.state.shared.settings.update({"allow_list": ["192.168.1.50"]})
        yield tc


# ---- hidden_photos validation ----
def test_hidden_photos_normalised_deduplicated_and_capped():
    clean, errors = S.validate({"hidden_photos": [H1.upper(), H1, H2]})
    assert errors == {} and clean["hidden_photos"] == [H1, H2]
    many = [f"00000000-0000-4000-8000-{i:012d}" for i in range(501)]
    assert "at most 500" in S.validate({"hidden_photos": many})[1]["hidden_photos"]
    assert S.validate({"hidden_photos": many[:500]})[1] == {}


@pytest.mark.parametrize("value", [["nope"], "x", [5], [H1, "bad"]])
def test_hidden_photos_rejects_with_plain_words(value):
    assert "photo ids" in S.validate({"hidden_photos": value})[1]["hidden_photos"]


def test_hidden_save_logs_the_name_never_the_ids(tmp_path, caplog):
    caplog.set_level("INFO")
    S.SettingsStore(cfg(tmp_path)).update({"hidden_photos": [H1]})
    assert "changed hidden_photos" in caplog.text and H1 not in caplog.text


# ---- the frame ----
def run(immich, e_ref, steps):
    async def go():
        f = Frame(immich, lambda: e_ref["e"])
        try:
            return await steps(f)
        finally:
            await f.close()
    return asyncio.run(go())


def test_random_never_shows_a_hidden_photo(immich, fake):
    fake.random_assets = [asset(i) for i in range(1, 7)]
    e = {"e": S.Effective(on_this_day=False, hidden_photos=(id_of(1), id_of(2), id_of(3)))}
    async def steps(f):
        return [(await f.next_photo())["id"] for _ in range(8)]
    ids = run(immich, e, steps)
    assert ids and all(i not in e["e"].hidden_photos for i in ids)


def test_partner_is_never_a_hidden_photo(immich, fake):
    fake.random_assets = [landscape(1), upright(2), upright(3), upright(4)]
    e = {"e": S.Effective(on_this_day=False, hidden_photos=(id_of(3),))}
    async def steps(f):
        return [await f.next_photo(w=768, h=1024) for _ in range(6)]  # an upright screen: landscape photos need a partner
    for slide in run(immich, e, steps):
        assert id_of(3) not in slide["id"]


def test_on_this_day_skips_hidden(immich, fake):
    t = date.today()
    fake.by_day[(t.year - 2, t.month, t.day)] = [asset(7, f"{t.year - 2}-{t.month:02d}-{t.day:02d}T10:00:00.000Z"),
                                                  asset(8, f"{t.year - 2}-{t.month:02d}-{t.day:02d}T11:00:00.000Z")]
    e = {"e": S.Effective(hidden_photos=(id_of(7),))}
    async def steps(f):
        f._start_on_this_day(await f.album_id(), t)
        await f._otd_task
        return [p.id for p in f._otd_queue]
    assert run(immich, e, steps) == [id_of(8)]


def test_hiding_clears_buffers_and_recent_at_the_next_photo(immich, fake):
    fake.random_assets = [asset(i) for i in range(1, 7)]
    e = {"e": S.Effective(on_this_day=False)}
    async def steps(f):
        first = (await f.next_photo())["id"]
        queued = [p.id for p in f._random]
        assert queued and first in f._recent
        e["e"] = S.Effective(on_this_day=False, hidden_photos=(queued[0], first))
        slide = (await f.next_photo())["id"]
        return slide, [p.id for p in f._random], list(f._recent), queued[0], first
    slide, buffer, recent, gone, first = run(immich, e, steps)
    assert slide not in (gone, first) and gone not in buffer and gone not in recent and first not in recent


# ---- CLI ----
@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    for k, v in {**ENV, "FRAME_DATA_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(k, v)
    return tmp_path


def test_cli_hide_unhide_idempotent(cli_env, capsys):
    assert cli.main(["hide", H1.upper()]) == 0 and "is hidden" in capsys.readouterr().out
    assert cli.main(["hide", H1]) == 0 and "already hidden" in capsys.readouterr().out
    assert S.SettingsStore(cfg(cli_env)).effective().hidden_photos == (H1,)
    assert cli.main(["settings"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"hidden_photos\s+1\s", out) and H1 not in out and "show_clock" in out
    assert cli.main(["unhide", H1]) == 0 and "shown again" in capsys.readouterr().out
    assert cli.main(["unhide", H1]) == 0 and "was not hidden" in capsys.readouterr().out
    assert S.SettingsStore(cfg(cli_env)).effective().hidden_photos == ()


@pytest.mark.parametrize("cmd", ["hide", "unhide"])
def test_cli_invalid_id_and_usage(cli_env, capsys, cmd):
    assert cli.main([cmd, "not-an-id"]) == 1 and "not a photo id" in capsys.readouterr().out
    assert cli.main([cmd]) == 64


# ---- admin API ----
def test_admin_round_trip_invalid_and_cap(parts):  # noqa: F811
    state, c = parts
    h = login(c)
    r = c.put("/api/settings", json={"hidden_photos": [H1.upper(), H2, H1]}, headers=h)
    assert r.status_code == 200 and r.json()["values"]["hidden_photos"] == [H1, H2]
    assert c.get("/api/settings").json()["sources"]["hidden_photos"] == "admin"
    bad = c.put("/api/settings", json={"hidden_photos": ["zzz"]}, headers=h)
    assert bad.status_code == 400 and "photo ids" in bad.json()["errors"]["hidden_photos"]
    many = [f"00000000-0000-4000-8000-{i:012d}" for i in range(501)]
    assert c.put("/api/settings", json={"hidden_photos": many}, headers=h).status_code == 400
    assert state.settings.effective().hidden_photos == (H1, H2)  # nothing changed by the refused saves
    r = c.put("/api/settings", json={"show_clock": False, "hidden_photos": []}, headers=h)
    assert r.json()["values"]["show_clock"] is False and r.json()["values"]["hidden_photos"] == []
