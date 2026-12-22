# Set up an old iPad

Tested target: iPad mini 1 on iOS 9.3.5 (Safari 9).

## Steps

1. Give the iPad a fixed IP: a DHCP reservation on your router. If its IP changes, it is no longer allowed.
2. Open the plain address in Safari: `http://<server-ip>:8780`. There is no token in it.
3. You see a "not allowed" page with the iPad's own IP. Allow it in one of two ways:
    - On the iPad, open `http://<server-ip>:8781`, sign in, go to Devices and tap **Add this device**.
    - Or on the server: `docker exec chitra python -m app.cli allow <ip>`.
4. Open the frame address again. The photos start.
5. Tap Share, then **Add to Home Screen**. The icon opens the frame full screen without the browser bar.
6. Settings, General, Accessibility, **Guided Access**: on. Open the frame icon, triple-click Home, and start. The iPad stays on the frame.
7. Settings, Display & Brightness, **Auto-Lock**: Never. Keep the iPad plugged in.

Optional on iOS 9: turn on Reduce Motion and Reduce Transparency, and turn off Background App Refresh.

Nothing is sideloaded or signed, so nothing expires. After a reboot, tap the icon again.

![Not allowed page](img/not-allowed.png)

## Tap zones

| Tap | Action |
|---|---|
| Left third | Previous photo |
| Middle third | Pause or continue |
| Right third | Next photo |

The iPad keeps the previous, current and next images. Going back further works, but the image is fetched again and shows "Loading" first. At the start of the history it shows "No earlier photo".

## Night

Night hours follow the iPad's own clock, not the server's. See [Settings page](settings.md).

## Kodi on the same iPad

Kodi decodes full-size photos on 512 MB of RAM, and large photos hang it. If you use Kodi, turn off pan and zoom in Settings, Pictures, Slideshow, and point it at resized copies. The Chitra page is the better slideshow for this device.
