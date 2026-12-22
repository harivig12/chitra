"""Admin commands, run inside the container:

    docker exec chitra python -m app.cli link         # the tablet link path with the token
    docker exec chitra python -m app.cli new-token    # make a new token; the old link stops working
    docker exec chitra python -m app.cli check        # settings, Immich, the album and its photo count
    docker exec chitra python -m app.cli version
    docker exec chitra python -m app.cli reset-admin-password [--end-sessions]   # a new one-time admin password
    docker exec chitra python -m app.cli allow <ip>   # let one device IP open the frame
    docker exec chitra python -m app.cli hide <photo-id>    # never show this photo (Immich is not changed)
    docker exec chitra python -m app.cli unhide <photo-id>  # show it again
    docker exec chitra python -m app.cli settings     # every setting now in force, and where it came from

Nothing here touches your photos. The token is only a login for the frame page.
"""

from __future__ import annotations

import asyncio
import sys

from . import __version__
from .auth import AdminAccount
from .config import ConfigError, from_env, load_token, new_token
from .settings import FIELDS, SettingsStore
from .immich import Immich, ImmichError


async def _check() -> int:
    config = from_env()
    print(f"Immich: {config.immich_url}\nAlbum:  {config.album}")
    immich = Immich(config.immich_url, config.immich_api_key, config.request_timeout_s)
    try:
        print(f"Server: Immich {await immich.ping()} (reachable)")
        found = next((a for a in await immich.albums() if a["name"] == config.album), None)
        if found is None:
            print(f"Album \u201c{config.album}\u201d: NOT FOUND. Set FRAME_ALBUM to one of your album names.")
            return 1
        print(f"Album \u201c{config.album}\u201d: found, {found['count']} photos")
        print(f"Random photos readable: {len(await immich.random_photos(found['id'], 5))} of 5 asked")
    except ImmichError as exc:
        print(f"FAILED: {exc}")
        return 1
    finally:
        await immich.close()
    return 0


def _reset_admin_password(end_sessions: bool) -> int:
    config = from_env()
    account = AdminAccount(config.data_dir / "admin.json")
    if not account.path.exists():
        print("There is no admin account yet. Start the container once and it makes one.")
        return 1
    password = account.reset_password(end_sessions)
    print(f"New admin password for user 'admin' (shown only now): {password}")
    print("You must change it at the next sign-in." + (" All signed-in admin sessions were ended." if end_sessions else ""))
    return 0


def _allow(ip: str) -> int:
    store = SettingsStore(from_env())
    try:
        norm, added = store.allow_ip(ip)
    except ValueError as exc:  # includes SettingsInvalid
        print(f"Not added: {exc}")
        return 1
    print(f"{norm} added to the allowed devices." if added else f"{norm} was already allowed.")
    return 0


def _hide(photo_id: str, hide: bool) -> int:
    store = SettingsStore(from_env())
    try:
        norm, changed = store.set_hidden(photo_id, hide)
    except ValueError as exc:  # includes SettingsInvalid
        print(f"{'Not hidden' if hide else 'Not changed'}: {exc}")
        return 1
    if hide:
        print(f"{norm} is hidden. The frame will not show it. Immich is not changed." if changed else f"{norm} was already hidden.")
    else:
        print(f"{norm} is shown again." if changed else f"{norm} was not hidden.")
    return 0
def _settings() -> int:
    config = from_env()
    store = SettingsStore(config)
    e = store.effective()
    print(f"Settings file {store.path}: {store.status}")
    for name in FIELDS:
        value = getattr(e, name)
        if name == "hidden_photos":  # a count, not the ids
            print(f"{name:12} {len(value)!s:30} ({e.sources[name]})")
            continue
        shown = ", ".join(value) if isinstance(value, tuple) else value
        print(f"{name:12} {shown!s:30} ({e.sources[name]})")
    print(f"admin page   {'on' if config.admin else 'off'} (FRAME_ADMIN)")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        if cmd == "version":
            print(__version__)
            return 0
        if cmd == "link":
            token, _ = load_token(from_env())
            print(f"/frame?k={token}\nOpen http://<server-ip>:8780/frame?k={token} on the tablet.")
            return 0
        if cmd == "new-token":
            config = from_env()
            if config.token:
                print("FRAME_TOKEN is set in the environment, so it decides the link. Change it there and recreate the container.")
                return 1
            token = new_token(config)
            print(f"New token made. The old link no longer works.\n/frame?k={token}\nThe running container picks the new token up at once.")
            return 0
        if cmd == "reset-admin-password":
            return _reset_admin_password("--end-sessions" in argv[1:])
        if cmd == "allow":
            if len(argv) != 2:
                print("Usage: python -m app.cli allow <ip>")
                return 64
            return _allow(argv[1])
        if cmd in ("hide", "unhide"):
            if len(argv) != 2:
                print(f"Usage: python -m app.cli {cmd} <photo-id>")
                return 64
            return _hide(argv[1], cmd == "hide")
        if cmd == "settings":
            return _settings()
        if cmd == "check":
            return asyncio.run(_check())
    except ConfigError as exc:
        print(f"Setting problem: {exc}")
        return 2
    print(__doc__)
    return 64


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
