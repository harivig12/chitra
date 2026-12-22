# Settings page

Open `http://<server-ip>:8781` from a phone or laptop and sign in as `admin`. Changes apply without a restart.

![The settings page](img/settings.png)

## Sections

| Section | What it does |
|---|---|
| Album | The exact Immich album name. Default `Frame`. |
| People | **All people**, or **Only the people I pick** (one or several). See below. |
| Date range | **From** and **To**. Both days are included. Either end can stay empty. |
| Slideshow | Seconds per photo (5 to 600), on this day first, **Show the place and date taken** (the caption), **Show the clock and date**, 12-hour or 24-hour clock. |
| Night | On or off, a start and an end time. Between them the frame shows no photos, only a dim clock (a black screen when the clock is switched off). The iPad's own clock decides. |
| Hidden photos | Photos the frame never shows. Add a photo id, remove it again, then save. See below. |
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

## Hidden photos
Use this for a photo that shows sideways or that you do not want on the frame. The photo is hidden inside Chitra only. Immich is never changed, and the photo stays in the album.
- To find a photo id, open the photo in Immich. The address ends with the id, like `0b7e3c1a-1234-4abc-8def-0123456789ab`.
- Type it in **Photo id**, press **Add**, then **Save changes**. **Remove** puts the photo back.
- A hidden photo is also left out of pairs, and is dropped from the queue at the next photo. At most 500.
- The list lives only in the saved settings. There is no `.env` variable for it. The same can be done with `hide` and `unhide` in [Admin commands](cli.md).

## Devices

- Only listed devices can open `http://<server-ip>:8780`.
- **Open to the whole network** lets any device on your network see the album. Use it briefly while you set up, then turn it off.
- The frame link `http://<server-ip>:8780/frame?k=<token>` works from any device while it exists.

See [Security](security.md).

## Which value wins

For each setting: the value saved in the page, then `.env`, then the built-in default. Each setting shows where its value comes from. **Reset to .env** forgets the saved value, so `.env` (or the default) applies again.

Only photo and display choices can be saved in the page. `IMMICH_URL`, `IMMICH_API_KEY`, the ports, the token and the data folder stay in `.env`. See [Configuration](configuration.md).
