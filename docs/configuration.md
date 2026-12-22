# Configuration

Edit only `.env`. Recreate the container after a change (`./deploy.sh` or `docker compose up -d`). A plain restart does not re-read `.env`. A value saved in the [settings page](settings.md) beats `.env`.

All Chitra variables keep the `FRAME_` prefix.

| Variable | Meaning | Default | Example |
|---|---|---|---|
| `IMMICH_URL` | Immich address, no `/api` | required | `http://192.168.0.10:2283` |
| `IMMICH_API_KEY` | Read-only Immich key | required | `abc123` |
| `FRAME_ALBUM` | Exact album name | `Frame` | `Family` |
| `FRAME_INTERVAL_S` | Seconds per photo, 5 to 600 | `10` | `30` |
| `FRAME_ON_THIS_DAY` | Photos from today's date in earlier years first | `true` | `false` |
| `FRAME_SHOW_DETAILS` | Place and date caption | `true` | `false` |
| `FRAME_SHOW_CLOCK` | Clock and date on the frame | `true` | `false` |
| `FRAME_CLOCK_24H` | 24-hour clock | `false` | `true` |
| `FRAME_NIGHT` | Dim clock only at night | `true` | `false` |
| `FRAME_NIGHT_START` | Night starts (the device's clock) | `22:00` | `23:30` |
| `FRAME_NIGHT_END` | Night ends | `06:00` | `07:00` |
| `FRAME_TOKEN` | Frame link token, 16 or more letters, digits, `-` or `_` | made on first start | `my-long-token-1234` |
| `FRAME_PORT` | Host port of the frame | `8780` | `9000` |
| `FRAME_ADMIN` | `false` switches the settings page off | `true` | `false` |
| `FRAME_ADMIN_PORT` | Host port of the settings page (1024 to 65535, not the frame port) | `8781` | `9001` |
| `FRAME_ADMIN_PASSWORD` | First admin password. Used only when the account is first made, and you must change it at first sign-in | empty (one is made and logged once) | `change-me-now` |
| `FRAME_ADMIN_SECURE_COOKIE` | `true` marks the sign-in cookie Secure. Only behind an HTTPS reverse proxy, or sign-in fails over plain http | `false` | `true` |
| `FRAME_DATA_LOCATION` | Host folder for settings, admin account and token | `./data` | `/srv/chitra` |
| `FRAME_DATA_DIR` | The same folder as the container sees it. Set in the Dockerfile, do not change | `/data` | `/data` |
| `TZ` | Time zone for "on this day", night hours and logs | `UTC` | `Europe/Lisbon` |
| `FRAME_LOG_LEVEL` | `verbose`, `debug`, `log`, `warn` or `error` | `log` | `debug` |
| `FRAME_LOG_FORMAT` | `console` or `json` | `console` | `json` |
| `FRAME_VERSION` | Pin an exact image version | `latest` | `0.1.0` |

Boolean values accept `true`, `false`, `1`, `0`, `yes`, `no`, `on`, `off`. A wrong value stops the start with a message that names the variable.

## Compose

`docker-compose.yml` reads these from `.env`. The host side of each port is the only part to change, and you change it in `.env`:

```yaml
    ports:
      - "${FRAME_PORT:-8780}:8780"
      - "${FRAME_ADMIN_PORT:-8781}:8781"
    volumes:
      - ${FRAME_DATA_LOCATION:-./data}:/data
      - /etc/localtime:/etc/localtime:ro
```
