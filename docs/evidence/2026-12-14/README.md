# Evidence 2026-12-14: photos are never cropped
All pictures, faces and names here are generated demo data from `scripts/demo_immich.py` (a fake Immich with 4 upright 1440x1920, 4 wide 2560x1440 and 4 4:3 1600x1200 pictures). No real photos, people, albums, addresses or keys appear.

Captured from a throwaway instance run from this source (frame port 18780, admin port 18781, demo Immich on 18900, temp data dir, only 127.0.0.1 allowed, throwaway admin password). Everything was stopped and the temp dir deleted afterwards. Script: `node scripts/evidence-shots.mjs --frame-only <outdir> <frameUrl> <WxH> <name>=<slideIdRegex>...`, which taps "next" until each kind of slide is on screen. The page clock is pinned to 14:30.

| File | What it shows |
|---|---|
| frame-1024x768-wide-blurred-bands.png | A 16:9 picture on a sideways screen: shown whole (1024x576), blurred darker copy in the top and bottom bands. |
| frame-1024x768-upright-pair.png | Two upright pictures side by side, each whole in its half, with thin blurred bands and a dark gap between. Caption joins both. |
| frame-1024x768-4x3.png | A 4:3 picture fills the 4:3 screen exactly. |
| frame-768x1024-landscape-pair-stacked.png | Upright screen: two landscape pictures stacked, each whole, blurred bands at the sides of the 4:3 one. |
| frame-768x1024-upright-alone.png | Upright screen: an upright picture shown alone, whole. |
| frame-check-1024x768.json, frame-check-768x1024.json | Slide ids seen, which slide each shot is, and the horizontal scroll check (all pass). |

Checked by eye: in every shot the whole picture is visible (sun, both hills, all faces), and the bands are blurred and darker than the picture.
