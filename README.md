<p align="center"><img src="docs/chitra-logo.svg" alt="Chitra" width="96"></p>

# Chitra

Chitra (चित्र, Sanskrit for "picture") shows an Immich album as a photo frame. It is built so a 2012 iPad on iOS 9 can run it. The server resizes and lays out every photo, and the page is plain ES5. Read-only to Immich.

![The frame page](docs/img/frame.png)
[![Watch the 26 second demo](docs/img/chitra-demo-poster.jpg)](docs/chitra-demo.mp4)

No Immich at hand? [Try it with sample photos](docs/demo.md).

## Quick start

You need Immich v3, an API key with `asset.read`, `asset.view`, `album.read` and `person.read`, and Docker.

```bash
cp example.env .env        # set IMMICH_URL and IMMICH_API_KEY
./deploy.sh                # builds, recreates the container, waits until it is healthy
```

1. Open `http://<server-ip>:8781` and sign in as `admin`. The first password is in `docker logs chitra`, unless you set `FRAME_ADMIN_PASSWORD`.
2. Allow your tablet in Devices.
3. Open `http://<server-ip>:8780` on it.

## Documentation

- [Home](docs/index.md)
- [Install](docs/install.md)
- [Set up an old iPad](docs/ipad.md)
- [Settings page](docs/settings.md)
- [Configuration](docs/configuration.md)
- [Photo layout](docs/layout.md)
- [Security](docs/security.md)
- [Admin commands](docs/cli.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Compare with Immich Kiosk](docs/compare-kiosk.md)
- [Development](docs/development.md)
