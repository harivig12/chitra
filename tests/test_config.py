import stat

import pytest

from app.config import Config, ConfigError, from_env, load_token, new_token

BASE = {"IMMICH_URL": "http://192.0.2.10:2283/", "IMMICH_API_KEY": "k"}


def test_defaults():
    c = from_env(BASE)
    assert c.immich_url == "http://192.0.2.10:2283"  # trailing slash dropped
    assert (c.album, c.interval_s, c.night_start, c.night_end) == ("Frame", 10, "22:00", "06:00")
    assert c.on_this_day and c.night and c.show_details and not c.clock_24h


def test_api_suffix_is_dropped():
    assert from_env({**BASE, "IMMICH_URL": "http://x:2283/api"}).immich_url == "http://x:2283"


@pytest.mark.parametrize("env,word", [
    ({"IMMICH_URL": ""}, "IMMICH_URL"),
    ({"IMMICH_URL": "192.168.0.1"}, "IMMICH_URL"),
    ({"IMMICH_API_KEY": ""}, "IMMICH_API_KEY"),
    ({"FRAME_INTERVAL_S": "2"}, "FRAME_INTERVAL_S"),
    ({"FRAME_INTERVAL_S": "ten"}, "FRAME_INTERVAL_S"),
    ({"FRAME_NIGHT_START": "25:00"}, "FRAME_NIGHT_START"),
    ({"FRAME_NIGHT_END": "6am"}, "FRAME_NIGHT_END"),
    ({"FRAME_NIGHT": "maybe"}, "FRAME_NIGHT"),
    ({"FRAME_TOKEN": "short"}, "FRAME_TOKEN"),
    ({"FRAME_TOKEN": "has spaces in it, not ok"}, "FRAME_TOKEN"),
    ({"FRAME_LOG_LEVEL": "loud"}, "FRAME_LOG_LEVEL"),
    ({"FRAME_LOG_FORMAT": "xml"}, "FRAME_LOG_FORMAT"),
])
def test_bad_settings_name_the_setting(env, word):
    with pytest.raises(ConfigError, match=word):
        from_env({**BASE, **env})


def test_night_hours_and_flags_are_configurable():
    c = from_env({**BASE, "FRAME_NIGHT_START": "21:30", "FRAME_NIGHT_END": "05:45", "FRAME_NIGHT": "off", "FRAME_CLOCK_24H": "yes"})
    assert (c.night_start, c.night_end, c.night, c.clock_24h) == ("21:30", "05:45", False, True)


def test_token_from_env_wins(tmp_path):
    c = Config("http://x", "k", data_dir=tmp_path, token="envtoken_0123456789")
    assert load_token(c) == ("envtoken_0123456789", "env")
    assert not c.token_file.exists()


def test_token_is_made_once_kept_private_and_reused(tmp_path):
    c = Config("http://x", "k", data_dir=tmp_path / "d")
    t1, origin1 = load_token(c)
    t2, origin2 = load_token(c)
    assert (origin1, origin2) == ("new", "file") and t1 == t2 and len(t1) >= 16
    assert stat.S_IMODE(c.token_file.stat().st_mode) == 0o600


def test_new_token_replaces_the_old_one(tmp_path):
    c = Config("http://x", "k", data_dir=tmp_path)
    old, _ = load_token(c)
    assert new_token(c) != old and load_token(c)[0] != old


def test_admin_defaults():
    c = from_env(BASE)
    assert (c.admin, c.admin_port, c.admin_password, c.admin_secure_cookie) == (True, 8781, None, False)
    assert c.env_set == frozenset()


def test_env_set_lists_managed_settings_with_a_value():
    c = from_env({**BASE, "FRAME_ALBUM": "x", "FRAME_NIGHT": "false", "FRAME_CLOCK_24H": " "})
    assert c.env_set == frozenset({"album", "night"})


def test_admin_env_values():
    c = from_env({**BASE, "FRAME_ADMIN": "off", "FRAME_ADMIN_PORT": "9000", "FRAME_ADMIN_PASSWORD": "a b", "FRAME_ADMIN_SECURE_COOKIE": "yes"})
    assert (c.admin, c.admin_port, c.admin_password, c.admin_secure_cookie) == (False, 9000, "a b", True)


@pytest.mark.parametrize("port", ["80", "1023", "70000", "x", "8780"])
def test_bad_admin_port(port):
    with pytest.raises(ConfigError, match="FRAME_ADMIN_PORT"):
        from_env({**BASE, "FRAME_ADMIN_PORT": port})
