"""The Docker HEALTHCHECK: `python -m app.healthcheck`.

Asks /health on the frame port and, unless FRAME_ADMIN is false, on the admin port too.
Exit 0 only when every enabled port answers 200. Standard library only, so it starts fast
and needs none of the Immich settings.
"""

from __future__ import annotations

import os
import sys
import urllib.request
from collections.abc import Mapping

from .config import FRAME_PORT, ConfigError, _flag

ADMIN_PORT = 8781  # inside the container; FRAME_ADMIN_PORT is not passed in by compose, so this is the default


def ports_to_check(env: Mapping[str, str]) -> list[int]:
    """The frame port, plus the admin port when the admin is enabled."""
    try:
        admin = _flag(env, "FRAME_ADMIN", True)
    except ConfigError:
        admin = True  # a bad value stops the app itself from starting; keep checking both ports
    ports = [FRAME_PORT]
    if admin:
        try:
            ports.append(int(env.get("FRAME_ADMIN_PORT", "").strip() or ADMIN_PORT))
        except ValueError:
            ports.append(ADMIN_PORT)
    return ports


def healthy(port: int, host: str = "127.0.0.1", timeout: float = 4.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:  # refused, timed out, HTTP error: all mean "not healthy"
        return False


def check(ports: list[int], host: str = "127.0.0.1") -> bool:
    return all([healthy(p, host) for p in ports])


def main(env: Mapping[str, str] | None = None) -> int:
    return 0 if check(ports_to_check(os.environ if env is None else env)) else 1


if __name__ == "__main__":
    sys.exit(main())
