# Chitra

Chitra (चित्र, Sanskrit for "picture") shows an Immich album as a photo frame. It is built so a 2012 iPad on iOS 9 can run it.

![The frame page showing one photo](img/frame.png)

## At a glance

- Shows one Immich album, optionally only some people and a date range.
- Photos from today's date in earlier years come first ("On this day").
- Never crops a photo. Empty space shows a blurred copy of the same photo.
- The server resizes every photo, so the old device never loads a large file.
- A settings page (port 8781) with sign-in. No YAML or URL editing.
- Per-device allow-list: only devices you add can open the frame.
- Night mode: a dim clock instead of photos.
- Read-only. Chitra never changes anything in Immich.

## Requirements

- Immich v3.
- An Immich API key with `asset.read`, `asset.view`, `album.read` and `person.read`.
- Docker with Compose, on a machine that stays on.
- A browser from iOS 9 Safari up.

## Quick start

1. Copy the settings file and fill in `IMMICH_URL` and `IMMICH_API_KEY`:

    ```bash
    cp example.env .env
    ```

2. Build and start:

    ```bash
    ./deploy.sh
    ```

3. Open `http://<server-ip>:8781` and sign in as `admin`, allow your tablet, then open `http://<server-ip>:8780` on it.

Next: [Install](install.md), then [Set up an old iPad](ipad.md).
