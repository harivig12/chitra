# ipad-frame

A photo-frame slideshow for an old iPad (tested target: iPad mini 1, iOS 9.3.5, Safari 9), showing an album from your own Immich. Immich Kiosk and ImmichFrame need a newer browser. This page is plain ES5 and the server does the heavy work.

- Photos come from one Immich album (default `Frame`), optionally narrowed to some people and a date range. Photos taken on today's date in earlier years come first, then random ones.
- The server resizes each photo to the iPad's screen (about 240 KB instead of a 12 MP original), so the 512 MB iPad never struggles.
- Layout: full-screen photo, clock and date bottom-left, place and "On this day, N years ago" bottom-right. Crossfade between photos, 10 s each by default.
- Night mode (default 22:00 to 06:00): no photos, a dim clock only.
- A settings page (port 8781) changes all of this from a phone or laptop. No file editing, no restart.
- Read-only. It never changes anything in Immich.

## Quick start

```
cp example.env .env        # set IMMICH_URL and IMMICH_API_KEY
./deploy.sh                # builds, recreates the container, waits until it is healthy
```

Then:

1. Open the settings page at `http://<server-ip>:8781` from your phone or laptop and sign in (see First sign-in).
2. Allow the iPad (see Two addresses).
3. Open `http://<server-ip>:8780` on the iPad.

Changing `.env` needs the container recreated (`./deploy.sh`), not just restarted. A plain restart does not re-read `.env`.

## Two addresses

| Address | For | Who may open it |
|---|---|---|
| `http://<server-ip>:8780` | The iPad (the frame) | Allowed devices only |
| `http://<server-ip>:8781` | The settings page | Trusted devices on your home network only |

Never expose port 8781 to the internet. Do not forward either port on your router.

### The frame address (8780)

Open `http://<server-ip>:8780` on the iPad. There is no token in the address. The server looks at the device's IP and shows the frame only if that IP is on the allowed list.

To allow the iPad, use either way:

- Open the settings page on the iPad itself, go to Devices and tap "Add this device". Then open the frame address.
- Or run `docker exec chitra python -m app.cli allow <ip>` with the iPad's IP.

A device that is not allowed sees a page that shows its own IP, so you can copy it into the list.

Give the iPad a fixed IP on your router (a DHCP reservation). If its IP changes, it is no longer allowed.

Open to the whole network is a switch in Devices. While it is on, any device on your network can open the frame and see the album. Use it for a short time to set things up, then turn it off.

Fallback: the old link `http://<server-ip>:8780/frame?k=<token>` still works from any device. See How the token works. The settings page shows the link under Frame link.

### The settings page (8781)

Set `FRAME_ADMIN=false` to switch it off. The frame then runs on `.env` and the link token only.

## First sign-in

The user is `admin`. On first start the server makes the account:

- If `FRAME_ADMIN_PASSWORD` is set in `.env`, that is the first password.
- If it is empty, the server makes one and logs it once. Read it with `docker logs chitra`.

You must change the password at the first sign-in. After 5 wrong passwords from one IP, that IP is locked out for 15 minutes.

Lost the password? Run `docker exec chitra python -m app.cli reset-admin-password`. See Admin commands.

## What the settings page controls

- Album: the exact Immich album name.
- People: all, one, or several. With several, pick "Any of them" (photos with at least one) or "Together" (photos with all of them). The people list needs the `person.read` permission.
- Date range: from and to. Both days are included. Either end can stay empty.
- Timing: seconds per photo, 5 to 600.
- On this day: photos from today's date in earlier years come first.
- Details: place and date caption.
- Clock: 12-hour or 24-hour.
- Night hours: on or off, start and end (the iPad's own clock decides).
- Allowed devices: the IP list, "Add this device", and Open to the whole network.
- Frame link: show it, or make a new token.

Changing the album, people or dates empties the queue, so the next photo follows the new choice.

### Which value wins

For each setting: saved in the settings page, then `.env`, then the built-in default. A saved value beats `.env`. Each setting shows where its value comes from. "Reset to .env" forgets the saved value so `.env` (or the default) applies again.

Only the display and photo choices can be saved in the page. `IMMICH_URL`, `IMMICH_API_KEY`, the ports, the token and the data folder stay in `.env`.

## How photos are laid out

- A photo is never cropped. You always see the whole photo.
- When a photo does not fill the screen, the empty bands show a blurred, darker copy of the same photo.
- On a sideways iPad, an upright photo is shown side by side with another upright photo.
- When no other upright photo is ready, the upright photo is shown alone, whole, with blurred bands.
- Previous and next move by whole slides, so a pair stays together.
- An upright iPad flips the rule: an upright photo is shown alone, and two landscape photos are stacked one above the other.

## Tap zones on the iPad

- Left third: previous photo.
- Middle third: pause or continue.
- Right third: next photo.

The iPad keeps the previous, current and next images. Going back further works, but the photo is fetched again and shows "Loading" first. At the start of the history it shows "No earlier photo".

## Set up the iPad as a frame

1. Open the frame address in Safari. Tap Share, then Add to Home Screen. It now opens full screen with no browser bar.
2. Settings > General > Accessibility > Guided Access: on. Open the frame icon, triple-click Home, and start. The iPad stays locked to the frame.
3. Settings > Display & Brightness > Auto-Lock: Never. Keep it plugged in.
4. Optional speed-ups on iOS 9: Reduce Motion, Reduce Transparency, Background App Refresh off.

No jailbreak, sideloading or signing is involved, so nothing expires and a reboot only needs the icon tapped again.

## Immich API key

Make a key in Immich > Account settings > API keys with only these four permissions:

- `asset.read`
- `asset.view`
- `album.read`
- `person.read`

All four are read-only.

## Environment variables

Edit only `.env`. Recreate the container after a change (`./deploy.sh`).

| Variable | Meaning | Default |
|---|---|---|
| `IMMICH_URL` | Immich address, no `/api` | required |
| `IMMICH_API_KEY` | Read-only Immich key | required |
| `FRAME_ALBUM` | Exact album name | `Frame` |
| `FRAME_INTERVAL_S` | Seconds per photo, 5 to 600 | `10` |
| `FRAME_ON_THIS_DAY` | Today's date in earlier years first | `true` |
| `FRAME_SHOW_DETAILS` | Place and date caption | `true` |
| `FRAME_CLOCK_24H` | 24-hour clock | `false` |
| `FRAME_NIGHT` | Dim clock only at night | `true` |
| `FRAME_NIGHT_START` | Night starts (the iPad's clock) | `22:00` |
| `FRAME_NIGHT_END` | Night ends | `06:00` |
| `FRAME_TOKEN` | Frame link token; 16+ letters, digits, `-`, `_` | made on first start |
| `FRAME_PORT` | Host port of the frame | `8780` |
| `FRAME_ADMIN` | `false` switches the settings page off | `true` |
| `FRAME_ADMIN_PORT` | Host port of the settings page | `8781` |
| `FRAME_ADMIN_PASSWORD` | First admin password, used only when the account is first made; must be changed at first sign-in | empty (one is generated and logged once) |
| `FRAME_ADMIN_SECURE_COOKIE` | `true` marks the sign-in cookie Secure. Only behind an HTTPS reverse proxy, or sign-in fails over plain http | `false` |
| `FRAME_DATA_LOCATION` | Host folder for settings, admin account and token | `./data` |
| `FRAME_DATA_DIR` | Same folder as the container sees it. Set in the Dockerfile; do not change | `/data` |
| `TZ` | Date for "on this day", night hours and logs | `UTC` (set your own zone, e.g. `Europe/Lisbon`) |
| `FRAME_LOG_LEVEL` | `verbose`, `debug`, `log`, `warn`, `error` | `log` |
| `FRAME_LOG_FORMAT` | `console` or `json` | `console` |
| `FRAME_VERSION` | Pin an exact image version | `latest` |

## Admin commands

```
docker exec chitra python -m app.cli link                  # the link path with the token
docker exec chitra python -m app.cli new-token             # old link stops working; the running container picks the new one up
docker exec chitra python -m app.cli check                 # Immich reachable, album found, photos readable
docker exec chitra python -m app.cli version
docker exec chitra python -m app.cli reset-admin-password  # new one-time password, shown once; change it at next sign-in
docker exec chitra python -m app.cli reset-admin-password --end-sessions   # same, and sign out every admin session
docker exec chitra python -m app.cli allow <ip>            # let one device IP open the frame
docker exec chitra python -m app.cli settings             # every setting in force, and where it came from
```

`new-token` refuses when `FRAME_TOKEN` is set in `.env`. Change it there and recreate the container.

## How the token works

The old link `/frame?k=<token>` is a fallback that works from any device. The token can only read photos this frame has offered from the album, resized. It is not an Immich credential. Refused attempts are logged with the reason but never the guessed token. Anyone with the link can see the album, so do not share it.

## Backups

The data folder (`FRAME_DATA_LOCATION`, default `./data`) holds only:

- `settings.json`: what you saved in the settings page
- `admin.json`: the admin account (a password hash, no plain password)
- `frame-token`: the link token

It holds no photos. Photos stay in Immich. Admin sessions live in memory, so a restart signs everyone out.

Back up the data folder together with `.env`. Keep both private: `.env` holds the Immich API key. Keep the data folder on a local disk.

## Troubleshooting

- The iPad shows a "not allowed" page: it shows the device's IP. Add that IP in Devices on the settings page, or run `docker exec chitra python -m app.cli allow <ip>`. If the IP keeps changing, give the iPad a fixed IP on the router.
- The IP shown is not the iPad's address (for example `172.x`): a proxy or Docker network sits in between. Add the IP shown, or use the link `/frame?k=<token>`.
- Locked out of the settings page: 5 wrong passwords lock one IP for 15 minutes. Wait, or reset the password with the CLI.
- No admin password: run `docker logs chitra` for the one-time password, or `reset-admin-password`.
- "Immich rejected the API key (401)": check `IMMICH_API_KEY`.
- "The API key lacks a permission (403)": the key needs `asset.read`, `asset.view`, `album.read` and `person.read`.
- "The API key lacks person.read, so people cannot be listed": add `person.read` to the key.
- "Can't reach Immich": check `IMMICH_URL` and that Immich is running.
- "Immich took too long to answer": Immich is slow or busy. It retries on its own.
- Album not found: `FRAME_ALBUM` or the Album setting must match the album name exactly. `python -m app.cli check` says so.
- A `.env` change has no effect: recreate the container with `./deploy.sh`. Also check whether the settings page saved a value for it, because that wins over `.env`.
- Logs: `./deploy.sh logs` or `docker logs chitra`.

## Kodi on the same iPad (large photos hang)

Kodi decodes full-size photos on 512 MB of RAM. Turn off pan and zoom in Settings > Pictures > Slideshow, and point Kodi at a share of resized copies instead of the originals. The frame page above is the better slideshow for this device.

## Develop

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests
npm install                # once, for the fast-check test dependency
node --test tests/js/frame_time.test.mjs tests/js/frame_nav.test.mjs
```

Tests use a fake Immich and run offline. `frame.js`, `frame_nav.js` and `frame_time.js` must stay ES5 (a test checks this). A test checks that every variable read in `app/config.py` is in the table above. Evidence screenshots live in `docs/evidence/`. Earlier findings are in `docs/diagnosis/`.

### Run a demo without Immich
`scripts/demo_immich.py` is a tiny fake Immich with one album "Frame", four made-up people and generated pictures (no real photos). Needs only the packages in `requirements.txt`.
```
.venv/bin/python scripts/demo_immich.py 18900 &            # fake Immich on port 18900
IMMICH_URL=http://127.0.0.1:18900 IMMICH_API_KEY=demo FRAME_DATA_DIR=/tmp/chitra-demo \
  FRAME_ADMIN_PASSWORD=demo-password-1 FRAME_ADMIN_PORT=18781 \
  .venv/bin/python -c "from app.main import run; run(18780)"
```
Then allow your own machine in the settings page (`http://127.0.0.1:18781`, user `admin`) and open `http://127.0.0.1:18780`.
Screenshot evidence is made by `scripts/evidence-shots.mjs` (needs Chrome) into `docs/evidence/<date>/`; the current set uses only demo data.
