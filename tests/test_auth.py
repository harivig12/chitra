import pytest

from app import auth
from app.auth import AdminAccount, LoginThrottle, SessionStore, hash_password, session_expired, verify_password


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_hash_round_trip_and_wrong_password():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$16$8$1$")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong", stored)
    assert hash_password("x") != hash_password("x")  # fresh salt each time


@pytest.mark.parametrize("bad", ["", "nope", "scrypt$1$2", "md5$16$8$1$AA==$AA==", "scrypt$x$8$1$AA==$AA==",
                                 "scrypt$16$8$1$!!$!!", "scrypt$15$8$1$AA==$AA=="])
def test_malformed_hash_is_false(bad):
    assert verify_password("x", bad) is False


def test_throttle_locks_after_five_and_expires():
    clock = Clock()
    th = LoginThrottle(clock)
    for _ in range(4):
        th.record_failure("1.2.3.4")
    assert th.is_locked("1.2.3.4") == 0
    th.record_failure("1.2.3.4")
    assert th.is_locked("1.2.3.4") == 900
    clock.t += 899
    th.record_failure("1.2.3.4")  # refused, not counted, does not extend
    assert th.is_locked("1.2.3.4") == 1
    clock.t += 2
    assert th.is_locked("1.2.3.4") == 0
    assert th.is_locked("5.6.7.8") == 0


def test_throttle_forgets_old_failures_and_clears_on_success():
    clock = Clock()
    th = LoginThrottle(clock)
    for _ in range(4):
        th.record_failure("a")
    clock.t += 901
    th.record_failure("a")
    assert th.is_locked("a") == 0
    th.record_success("a")
    for _ in range(4):
        th.record_failure("a")
    assert th.is_locked("a") == 0


def test_throttle_tracks_a_bounded_number_of_ips():
    th = LoginThrottle(Clock())
    for i in range(LoginThrottle.MAX_TRACKED + 10):
        th.record_failure(f"ip{i}")
    assert len(th._ips) == LoginThrottle.MAX_TRACKED


def test_session_expired_after_seven_idle_days():
    assert not session_expired(0, 7 * 86400)
    assert session_expired(0, 7 * 86400 + 1)


def test_account_create_verify_and_change(tmp_path):
    acc = AdminAccount(tmp_path / "admin.json")
    assert acc.ensure("first-pass") == ("created", None)
    assert (tmp_path / "admin.json").stat().st_mode & 0o777 == 0o600
    assert acc.must_change()
    assert acc.verify("admin", "first-pass")
    assert not acc.verify("admin", "nope") and not acc.verify("root", "first-pass")
    with pytest.raises(ValueError):
        acc.change_password("first-pass", "short")
    with pytest.raises(ValueError):
        acc.change_password("first-pass", "first-pass")
    with pytest.raises(ValueError):
        acc.change_password("wrong-one", "brand-new-pass")
    acc.change_password("first-pass", "brand-new-pass")
    assert not acc.must_change()
    assert AdminAccount(tmp_path / "admin.json").verify("admin", "brand-new-pass")
    assert AdminAccount(tmp_path / "admin.json").ensure("other") == ("found", None)


def test_account_generated_password_is_returned(tmp_path):
    status, pw = AdminAccount(tmp_path / "admin.json").ensure(None)
    assert status == "created" and pw and AdminAccount(tmp_path / "admin.json").verify("admin", pw)


def test_reset_password_and_epoch(tmp_path):
    acc = AdminAccount(tmp_path / "admin.json")
    acc.ensure("first-pass")
    acc.change_password("first-pass", "second-pass")
    pw = acc.reset_password(end_sessions=False)
    assert acc.must_change() and acc.verify("admin", pw) and acc.epoch() == 0
    other = AdminAccount(tmp_path / "admin.json")  # a second process sees the change by mtime
    other.reset_password(end_sessions=True)
    assert acc.epoch() == 1


def test_sessions_expire_and_end_all(tmp_path):
    acc = AdminAccount(tmp_path / "admin.json")
    acc.ensure("first-pass")
    clock = Clock()
    store = SessionStore(acc, clock)
    sid, s = store.create("1.2.3.4")
    assert store.get(sid) is s and store.get("unknown") is None and store.get(None) is None
    clock.t += 6 * 86400
    assert store.get(sid) is s  # refreshed by the last get
    clock.t += 7 * 86400 + 1
    assert store.get(sid) is None and len(store) == 0


def test_sessions_end_with_epoch_and_end_others(tmp_path):
    acc = AdminAccount(tmp_path / "admin.json")
    acc.ensure("first-pass")
    store = SessionStore(acc, Clock())
    a, _ = store.create("ip")
    b, _ = store.create("ip")
    store.end_others(a)
    assert store.get(a) and store.get(b) is None
    store.end(a)
    assert store.get(a) is None
    c, _ = store.create("ip")
    acc.reset_password(end_sessions=True)
    assert store.get(c) is None
    d, _ = store.create("ip")
    store.end_all()
    assert store.get(d) is None
