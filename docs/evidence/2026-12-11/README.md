# Evidence 2026-12-11: Chitra frame page and admin page
All photos, faces and names here are generated demo data from `scripts/demo_immich.py` (a fake Immich). No real photos, people, albums, addresses or keys appear.
Captured from a throwaway instance run from this source (frame port 18780, admin port 18781, a second instance on 18782 with an empty allow-list for the "not allowed" page, temporary data dir, throwaway passwords). Everything was stopped and the temp dir deleted afterwards. Script: `scripts/evidence-shots.mjs` (CDP helper: `scripts/cdp.mjs`). The frame capture pins the page clock to 14:30 so it shows a photo and not the night clock.
| File | What it shows |
|---|---|
| frame-1024x768-day.png | An allowed device opens the plain frame address: demo picture, clock, date and "On this day" caption. |
| frame-not-allowed-1024x768.png | A device not on the allow-list gets the "not allowed" page. |
| admin-signin-390.png, admin-signin-1280.png | Admin sign-in with the Chitra logo. |
| admin-forced-password-change-390.png, -1280.png | The first password forces a change. |
| admin-settings-390.png, admin-settings-1280.png | Settings page. |
| admin-people-picker-390.png, admin-people-picker-1280.png | "Only the people I pick" with the four demo people (Asha, Ravi, Meera, Kabir). |
| scroll-check.json | Raw scroll and CSP results. |
| ipad-check.md | Manual check sheet for the iPad (not run yet). |
## Horizontal scroll check (`scrollWidth <= innerWidth`)
All pass. At 390 px: sign-in, forced change, settings and people picker are 390/390. At 1280 px: settings and picker 1265/1280. Frame and not-allowed page at 1024: 1024/1024.
The Save bar is sticky, so it overlaps the middle of the full-page captures; that is a capture artifact.
