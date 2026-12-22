# Try it with sample photos

[![Watch the 26 second demo](img/chitra-demo-poster.jpg)](chitra-demo.mp4)

Watch the 26 second demo above: whole photos, upright pairs, tap navigation and night mode, all made by the real Chitra server. The photos are from the credits below.
You can see Chitra work without Immich and without your own photos. A fake, read-only Immich serves 16 sample photos from [Lorem Picsum](https://picsum.photos) (Unsplash photos).
```bash
.venv/bin/python scripts/fetch_demo_photos.py demo-photos
.venv/bin/python scripts/demo_immich.py 18900 --photos demo-photos &
IMMICH_URL=http://127.0.0.1:18900 IMMICH_API_KEY=demo FRAME_DATA_DIR=/tmp/chitra-demo FRAME_ADMIN_PASSWORD=demo-password-1 FRAME_ADMIN_PORT=18781 .venv/bin/python -c "from app.main import run; run(18780)"
# then open http://127.0.0.1:18780 (allow your machine first at http://127.0.0.1:18781, user admin)
```
The fetch script needs internet once and only the Python standard library. It waits a second between downloads.

## What you will see
Wide photos fill the screen whole. Where a photo does not fill it, the bands show a blurred, darker copy.

![A wide photo, shown whole](img/ipad-demo-wide.jpg)

Two upright photos sit side by side on a sideways screen.

![Two upright photos side by side](img/ipad-demo-pair.jpg)

A few photos carry today's date in earlier years, so "On this day" shows up. The cities and dates are made up. The clock and caption are drawn by the server.

## Photo credits
Photos from [Lorem Picsum](https://picsum.photos), free to use under the [Unsplash license](https://unsplash.com/license). The full list is written to `demo-photos/CREDITS.md`.

| Used in image | Author | Unsplash |
|---|---|---|
| Wide | Daniel Beilinson | [eiqJBh7eHDU](https://unsplash.com/photos/eiqJBh7eHDU) |
| Pair, left | Giovanni Corte | [n9SLYuyyZhQ](https://unsplash.com/photos/n9SLYuyyZhQ) |
| Pair, right | Dorothee Hübner | [4vPPtrfLRcs](https://unsplash.com/photos/4vPPtrfLRcs) |

## About the demo Immich
`scripts/demo_immich.py` is a fake Immich for demos and tests. It is read-only, accepts any API key, and listens on 127.0.0.1 only. It never touches a real Immich or real photos.
