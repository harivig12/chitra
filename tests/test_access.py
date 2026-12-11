import pytest

from app.access import Access, decide_access, ip_allowed, normalize_ip


@pytest.mark.parametrize("raw,want", [
    ("192.168.1.5", "192.168.1.5"), (" 192.168.1.5 ", "192.168.1.5"), ("::ffff:192.168.1.5", "192.168.1.5"),
    ("FE80::0001%eth0", "fe80::1"), ("2001:0DB8:0:0:0:0:0:1", "2001:db8::1"), ("nope", None), ("", None), ("1.2.3", None),
])
def test_normalize_ip(raw, want):
    assert normalize_ip(raw) == want


def test_ip_allowed_matches_after_normalising_both_sides():
    assert ip_allowed("::ffff:10.0.0.7", ["10.0.0.7"])
    assert ip_allowed("fe80::1%wlan0", ["FE80:0:0:0:0:0:0:1"])
    assert not ip_allowed("10.0.0.8", ["10.0.0.7", "garbage"])
    assert not ip_allowed(None, ["10.0.0.7"]) and not ip_allowed("", [""])


def test_decide_access_order_and_reasons():
    kw = dict(allow_list=["10.0.0.7"], token="tok_abc")
    assert decide_access("1.1.1.1", open_mode=True, given=None, **kw) == Access(True, "open", "")
    assert decide_access("10.0.0.7", open_mode=False, given="wrong", **kw).via == "ip"
    assert decide_access("1.1.1.1", open_mode=False, given="tok_abc", **kw) == Access(True, "token", "")
    assert decide_access("1.1.1.1", open_mode=False, given="tok_abd", **kw) == Access(False, "none", "wrong link token")
    assert decide_access("1.1.1.1", open_mode=False, given=None, **kw) == Access(False, "none", "IP not on the allow-list")
    assert decide_access(None, open_mode=False, given="x", allow_list=[], token=None).reason == "wrong link token"
