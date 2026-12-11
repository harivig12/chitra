# iPad mini 1 (iOS 9.3.5, Safari 9) check sheet (task 15.1)

Server: `http://<server-ip>:8780/`. Admin: `http://<server-ip>:8781/` (use a phone or laptop).
Before you start: sign in to the admin page, set your own password, open Devices and add the iPad's IP.
Server log: `docker logs -f chitra`. Fill the Result column on the device.

| # | Check | Steps | Expected | Result |
|---|---|---|---|---|
| 1 | Plain URL | On the iPad open `http://<server-ip>:8780/` with no `?k=` (iPad IP on the allow-list). | The frame opens and shows photos. Log: `Frame page opened from <ip> (ip)`. | pending (user on device) |
| 2 | Not-allowed page | Remove the iPad IP in admin, reload the iPad. Add it back after. | The "not allowed" page shows the iPad's IP. Log: `Frame page refused for <ip>: IP not on the allow-list.` | pending (user on device) |
| 3 | Tap zones | Tap the right third, then the left third, then the middle. | Right: next photo. Left: previous photo (its own caption). Middle: pause, tap again to continue. Timer restarts at the full interval after a tap. | pending (user on device) |
| 4 | Start of history | Right after opening, tap the left third. | "No earlier photo" shows for about 2 seconds. | pending (user on device) |
| 5 | Held images vs server log | Tap next 4 times, then previous once, then next once. Watch `docker logs chitra` (or the `/frame/img/` lines) during the previous and next taps. | Previous and next show the held photos with no new `/frame/img/<id>` request for them. Record the count of new requests: ____ | pending (user on device) |
| 6 | Back more than one | Tap next 5 times, then previous 3 times. | The third step back shows "Loading", then the photo. If Safari 9 re-requests held photos, record it and switch to holding the three `Image` objects (design fallback). | pending (user on device) |
| 7 | 30-minute soak | Leave it running 30 minutes, tapping now and then in mixed order. | No reload, no blank page, no memory crash. Record start and end time and any reload: ____ | pending (user on device) |
| 8 | Night mode | Set night start a few minutes ahead in admin (night on), wait, then tap all three zones. Restore the times after. | Screen dims, photo and caption cleared, taps do nothing. | pending (user on device) |

Server-log findings: pending (user on device). The iPad was not connected over USB when this sheet was written, so its IP was not looked up or allowed.
