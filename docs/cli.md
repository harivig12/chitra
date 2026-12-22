# Admin commands

Run these on the server. Nothing here touches your photos.

```bash
docker exec chitra python -m app.cli <command>
```

| Command | What it does |
|---|---|
| `check` | Immich reachable, album found, photos readable |
| `settings` | Every setting in force and where it came from |
| `allow <ip>` | Let one device IP open the frame |
| `hide <photo-id>` | Never show this photo (Immich is not changed) |
| `unhide <photo-id>` | Show a hidden photo again |
| `link` | The frame link path with the token |
| `new-token` | Make a new token. The old link stops working |
| `reset-admin-password` | A new one-time admin password, shown once |
| `reset-admin-password --end-sessions` | The same, and sign out every admin session |
| `version` | The Chitra version |

## Output

`check`:

```text
Immich: http://192.168.0.10:2283
Album:  Frame
Server: Immich 3.x.x (reachable)
Album “Frame”: found, 120 photos
Random photos readable: 5 of 5 asked
```

If the album is missing it prints `NOT FOUND` and exits with 1.

`settings`:

```text
Settings file /data/settings.json: <status>
album        Frame                          (<where it came from>)
interval_s   10                             (<where it came from>)
...
admin page   on (FRAME_ADMIN)
```

`allow`:

```text
192.168.0.50 added to the allowed devices.
```

`hide` and `unhide`:

```text
ef042e5c-29fd-4bce-97f3-de086e8b7881 is hidden. The frame will not show it. Immich is not changed.
ef042e5c-29fd-4bce-97f3-de086e8b7881 is shown again.
```

Both are safe to repeat (`... was already hidden.`, `... was not hidden.`). An id that is not a photo id exits with 1. `settings` shows only the number of hidden photos.

`link`:

```text
/frame?k=<token>
Open http://<server-ip>:8780/frame?k=<token> on the tablet.
```

`new-token` prints `New token made. The old link no longer works.` and the new link. It refuses when `FRAME_TOKEN` is set in `.env`. Change it there and recreate the container.

`reset-admin-password`:

```text
New admin password for user 'admin' (shown only now): <password>
You must change it at the next sign-in.
```

It needs an existing admin account. Start the container once to make one.

Exit codes: `0` ok, `1` the command ran and reported a problem, `2` a setting in `.env` is wrong, `64` unknown command or wrong usage.
