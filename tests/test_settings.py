import json
import stat
import pytest
from app import settings as S
from app.config import Config

CFG = dict(immich_url="http://x", immich_api_key="k")
UUID1 = "6d8c0000-0000-4000-8000-000000000001"


def cfg(tmp_path, **kw):
    return Config(**CFG, data_dir=tmp_path, **kw)


def test_validate_accepts_good_values_and_normalizes():
    clean, errors = S.validate({"album": " Trip ", "interval_s": 12, "people": [UUID1.upper(), UUID1], "allow_list": ["::ffff:192.168.0.7", "192.168.0.7", "FE80::1%eth0"], "date_from": "2020-02-29"})
    assert errors == {}
    assert clean == {"album": "Trip", "interval_s": 12, "people": [UUID1], "allow_list": ["192.168.0.7", "fe80::1"], "date_from": "2020-02-29"}


@pytest.mark.parametrize("name,value", [
    ("interval_s", 4), ("interval_s", 601), ("interval_s", True), ("interval_s", "10"),
    ("album", ""), ("album", "x" * 201), ("night_start", "24:00"), ("night", "yes"),
    ("people", ["nope"]), ("people", [f"6d8c0000-0000-4000-8000-{i:012d}" for i in range(21)]),
    ("people_mode", "all"), ("date_from", "2021-02-30"), ("date_to", "2021/01/01"),
    ("allow_list", ["999.1.1.1"]), ("allow_list", "1.1.1.1"),
    ("open_mode", 1), ("bogus", 1), ("immich_api_key", "x"),
])
def test_validate_rejects(name, value):
    clean, errors = S.validate({name: value})
    assert name in errors and name not in clean


def test_allow_list_limit():
    _, errors = S.validate({"allow_list": [f"10.0.{i // 200}.{i % 200}" for i in range(65)]})
    assert "allow_list" in errors


def test_date_order_uses_merged_values():
    _, errors = S.validate({"date_to": "2020-01-01"}, {"date_from": "2021-01-01", "date_to": None})
    assert "date_to" in errors
    clean, errors = S.validate({"date_from": "2020-01-01", "date_to": "2020-01-01"})
    assert errors == {} and clean["date_to"] == "2020-01-01"


def test_resolve_precedence_and_sources(tmp_path):
    c = cfg(tmp_path, album="env album", interval_s=20, env_set=frozenset({"album", "interval_s"}))
    e = S.resolve(c, {"interval_s": 30, "open_mode": True})
    assert (e.album, e.interval_s, e.open_mode, e.people_mode) == ("env album", 30, True, "any")
    assert e.sources["album"] == "env" and e.sources["interval_s"] == "admin" and e.sources["night"] == "default"


def test_selection_key_ignores_display_fields(tmp_path):
    a = S.resolve(cfg(tmp_path), {})
    assert S.selection_key(a) == S.selection_key(S.resolve(cfg(tmp_path), {"interval_s": 99, "night": False}))
    assert S.selection_key(a) != S.selection_key(S.resolve(cfg(tmp_path), {"album": "other"}))


def test_dumps_loads_round_trip_and_errors():
    stored = {"album": "x", "people": [UUID1]}
    assert S.loads(S.dumps(stored)) == stored
    for bad in ["{", "[]", '{"version": 2, "values": {}}', '{"version": 1, "values": []}']:
        with pytest.raises(S.SettingsFileError):
            S.loads(bad)


def test_store_update_persists_and_reloads(tmp_path):
    store = S.SettingsStore(cfg(tmp_path))
    assert store.status == "empty" and store.effective().interval_s == 10
    store.update({"interval_s": 15})
    assert stat.S_IMODE((tmp_path / "settings.json").stat().st_mode) == 0o600
    other = S.SettingsStore(cfg(tmp_path))  # a second process sees it
    assert other.effective().interval_s == 15 and other.status == "found"
    store.update({"interval_s": 20})
    assert other.effective().interval_s == 20  # reload check noticed the change


def test_store_invalid_update_saves_nothing(tmp_path):
    store = S.SettingsStore(cfg(tmp_path))
    store.update({"album": "ok"})
    with pytest.raises(S.SettingsInvalid) as exc:
        store.update({"album": "better", "interval_s": 1})
    assert "interval_s" in exc.value.errors
    assert store.stored() == {"album": "ok"}


def test_store_reset_returns_to_env(tmp_path):
    store = S.SettingsStore(cfg(tmp_path, album="from env", env_set=frozenset({"album"})))
    store.update({"album": "mine"})
    assert store.effective().album == "mine"
    e = store.reset("album")
    assert e.album == "from env" and e.sources["album"] == "env"
    assert "album" not in json.loads((tmp_path / "settings.json").read_text())["values"]
    with pytest.raises(S.SettingsInvalid):
        store.reset("nope")


def test_unreadable_file_is_left_then_backed_up_on_save(tmp_path, caplog):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    store = S.SettingsStore(cfg(tmp_path))
    assert store.effective().interval_s == 10 and store.status == "unreadable"
    assert path.read_text() == "{not json"
    store.update({"interval_s": 25})
    backups = list(tmp_path.glob("settings.json.broken-*"))
    assert len(backups) == 1 and backups[0].read_text() == "{not json"
    assert store.status == "found" and store.effective().interval_s == 25


def test_bad_field_and_unknown_key_in_good_file(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"version": 1, "values": {"interval_s": 2, "album": "ok", "zzz": 1}}))
    store = S.SettingsStore(cfg(tmp_path))
    assert store.effective().album == "ok" and store.effective().interval_s == 10
    store.update({"night": False})
    assert set(json.loads((tmp_path / "settings.json").read_text())["values"]) == {"album", "night"}


def test_save_log_has_names_only(tmp_path, caplog):
    caplog.set_level("INFO")
    S.SettingsStore(cfg(tmp_path)).update({"allow_list": ["192.168.0.9"]})
    text = caplog.text
    assert "Settings saved: changed allow_list" in text and "192.168.0.9" not in text
