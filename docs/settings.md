# Settings page

Open `http://<server-ip>:8781` from a phone or laptop and sign in as `admin`. Changes apply without a restart.

![The settings page](img/settings.png)

## Sections

| Section | What it does |
|---|---|
| Album | The exact Immich album name. Default `Frame`. |
| People | **All people**, or **Only the people I pick** (one or several). See below. |
| Date range | **From** and **To**. Both days are included. Either end can stay empty. |
| Slideshow | Seconds per photo (5 to 600), on this day first, place and date caption, 12-hour or 24-hour clock. |
| Night | On or off, a start and an end time. Between them the frame shows no photos, only a dim clock. The iPad's own clock decides. |
| Devices | The list of allowed IPs, **Add this device**, and **Open to the whole network**. |
| Frame link | **Show link** shows the old `?k=` link. **Make a new link** makes a new token and the old link stops working. |
| Account | Change the admin password, sign out. |

Changing the album, people or dates empties the queue, so the next photo follows the new choice.

## People

The list needs the `person.read` permission on the API key.

| Choice | Result |
|---|---|
| All people | No people filter |
| Only the people I pick, one person | Photos with that person |
| Several, **Any of them** | Photos with at least one of them |
| Several, **Together** | Photos with all of them |

![Picking people on a phone](img/people-picker-phone.png)

## Devices

- Only listed devices can open `http://<server-ip>:8780`.
- **Open to the whole network** lets any device on your network see the album. Use it briefly while you set up, then turn it off.
- The frame link `http://<server-ip>:8780/frame?k=<token>` works from any device while it exists.

See [Security](security.md).

## Which value wins

For each setting: the value saved in the page, then `.env`, then the built-in default. Each setting shows where its value comes from. **Reset to .env** forgets the saved value, so `.env` (or the default) applies again.

Only photo and display choices can be saved in the page. `IMMICH_URL`, `IMMICH_API_KEY`, the ports, the token and the data folder stay in `.env`. See [Configuration](configuration.md).
