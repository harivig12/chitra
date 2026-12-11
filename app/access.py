"""Who may use the frame port: Open_Mode, the allow-listed IPs, or the link token. Pure, no I/O.

The peer is the TCP address of the connection; headers such as X-Forwarded-For are never read here.
"""
from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

NOT_LISTED = "IP not on the allow-list"
NO_TOKEN = "no link token"
WRONG_TOKEN = "wrong link token"


def normalize_ip(v: str) -> str | None:
    """Canonical text of an IPv4/IPv6 address, or None if it is not one.

    A `%scope` suffix is dropped, `::ffff:a.b.c.d` becomes IPv4, IPv6 is lower-case and compressed.
    """
    if not isinstance(v, str):
        return None
    try:
        ip = ipaddress.ip_address(v.strip().split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return str(ip)


def ip_allowed(peer: str | None, allow_list: Iterable[str]) -> bool:
    """True when the peer is an IP address that matches an entry of the list (after normalising both)."""
    if not peer:
        return False
    p = normalize_ip(peer)
    return p is not None and p in {n for n in map(normalize_ip, allow_list) if n}


@dataclass(frozen=True)
class Access:
    allowed: bool
    via: Literal["open", "ip", "token", "none"]
    reason: str = ""  # "" when allowed, else one of NOT_LISTED, NO_TOKEN, WRONG_TOKEN


def decide_access(peer: str | None, *, allow_list: Iterable[str], open_mode: bool, token: str | None, given: str | None) -> Access:
    """Order: Open_Mode, then the IP list, then the token.

    Refused: "wrong link token" when a token was given, else "IP not on the allow-list". `NO_TOKEN`
    is for the caller to use when there is no link token to check against at all.
    """
    if open_mode:
        return Access(True, "open")
    if ip_allowed(peer, allow_list):
        return Access(True, "ip")
    if given:
        if token and hmac.compare_digest(given.encode(), token.encode()):
            return Access(True, "token")
        return Access(False, "none", WRONG_TOKEN)
    return Access(False, "none", NOT_LISTED)
