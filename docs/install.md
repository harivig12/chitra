# Install

## Install

```bash
git clone https://github.com/harivig12/chitra.git
cd chitra
cp example.env .env
```

Edit `.env` and set at least:

```ini
IMMICH_URL=http://192.168.0.10:2283
IMMICH_API_KEY=your-key
TZ=Europe/Lisbon
```

`IMMICH_URL` has no `/api` at the end. Make the key in Immich under Account settings, API keys, with only `asset.read`, `asset.view`, `album.read` and `person.read`. All four are read-only. See [Configuration](configuration.md) for every variable.

## First start

```bash
./deploy.sh
```

The script builds the image, recreates the container and waits until both ports answer `/health`. Use `./deploy.sh logs` to follow the log. Check the connection to Immich:

```bash
docker exec chitra python -m app.cli check
```

## First sign-in

Open `http://<server-ip>:8781`. The user is `admin`.

| Case | First password |
|---|---|
| `FRAME_ADMIN_PASSWORD` is set | That value |
| It is empty | One the server makes and logs once. Read it with `docker logs chitra` |

You must choose a new password (at least 8 characters) at the first sign-in.

## Update

```bash
git pull
./deploy.sh
```

Without the script: `docker compose up -d --build`. A change to `.env` needs the container recreated like this. A plain restart does not re-read `.env`.

## Ports

| Port | Use | Who may open it |
|---|---|---|
| 8780 | The frame | Allowed devices only |
| 8781 | The settings page | Trusted devices on your home network |

Change the host ports with `FRAME_PORT` and `FRAME_ADMIN_PORT` in `.env`. Do not forward either port on your router.

## Data folder

`FRAME_DATA_LOCATION` (default `./data`) holds only:

| File | Content |
|---|---|
| `settings.json` | What you saved in the settings page |
| `admin.json` | The admin account (a password hash) |
| `frame-token` | The frame link token |

No photos are stored here. Admin sessions live in memory, so a restart signs everyone out. Keep the folder on a local disk.

## Backups

Back up the data folder together with `.env`. Both are private: `.env` holds your Immich API key. Photos stay in Immich and are backed up there.
