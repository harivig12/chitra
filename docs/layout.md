# Photo layout

The server builds each slide for the screen size the page reports, so the device only shows one finished image.

## Rules

- A photo is never cropped. You always see the whole photo.
- If a photo does not fill the screen, the empty bands show a blurred, darker copy of the same photo.
- On a sideways screen, an upright photo is paired with another upright photo, side by side.
- If no other upright photo is ready, the upright photo is shown alone, whole, with blurred bands.
- On an upright iPad the rule flips. An upright photo is shown alone, and two landscape photos are stacked one above the other.
- Previous and next move by whole slides, so a pair stays together.

![A wide photo on a sideways screen](img/layout-blurred-bands.png)

![Two upright photos side by side](img/layout-upright-pair.png)

![Two landscape photos stacked on an upright screen](img/layout-stacked.png)

## Memory

The page keeps the last 20 photos in its history but holds at most three images in memory: previous, current and next. This is why a 512 MB iPad does not struggle. Going back further fetches the image again.

## Order

Photos taken on today's date in earlier years come first ("On this day, N years ago"), then random photos from the album. Turn this off with `FRAME_ON_THIS_DAY=false` or in the [settings page](settings.md).
