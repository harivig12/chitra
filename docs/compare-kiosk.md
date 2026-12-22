# Compare with Immich Kiosk

[Immich Kiosk](https://github.com/damongolding/immich-kiosk) ([docs](https://docs.immichkiosk.app/)) is a mature slideshow for Immich. Chitra solves a narrower problem: old devices. This page lists what each does, based on Kiosk's public documentation and Chitra's code.

## At a glance

| | Chitra | Immich Kiosk |
|---|---|---|
| Language | Python | Go |
| Configuration | A settings page with sign-in, plus `.env` | YAML, environment variables and URL parameters |
| Per-device settings | No. One configuration for the frame | Yes, through URL parameters |
| Browsers | One ES5 page that runs on iOS 9 Safari and newer | Chrome and Edge 106+, Firefox 107+, Safari 12.1+ |
| Old devices | The main purpose | The docs say the main build supports newer browsers only, and point to a separate experimental [legacy front end](https://docs.immichkiosk.app/misc/legacy/) ([repository](https://github.com/damongolding/immich-kiosk-legacy)) |
| Who may open it | Per-device IP allow-list, optional link token | Optional password |
| Slide building | The server builds each slide: whole photo, blurred bands, upright pairs | The browser |
| Navigation | Tap previous or next, three images in memory | Controls and overlays |
| Filters | People (any or together), date range, on this day, night mode | Albums, people, tags, ratings, memories and more |
| Media | Photos only | Photos, videos, live photos |
| Extras | A fade | Weather, iframes, offline mode, burn-in protection, sleep mode, several layouts, many transitions and zoom effects, more-info overlay with like and hide, QR codes, URL builder |
| Immich access | Read-only | See its docs |

## Where Chitra falls short today

- Photos only. No video, live photos, weather, iframes, offline mode, tags, ratings, like or hide, or QR codes.
- No transitions beyond a fade.
- Settings are global. There is no per-device configuration.
- No modern-browser mode yet.

## Which should I use?

- **Chitra** for an old iPad or tablet, or if you want a settings page instead of editing files and URLs.
- **Kiosk** for a modern screen that needs videos, weather or per-device URLs.

They can run side by side against the same Immich.

## Roadmap idea

A modern mode is being considered: the same server, a richer page for current browsers, and an automatic switch by feature detection. There are no dates.
