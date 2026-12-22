# Troubleshooting

| What you see | Cause | Fix |
|---|---|---|
| "This device is not allowed", with an IP | The device is not on the allow-list | Add the IP shown in Devices on the settings page, or run `docker exec chitra python -m app.cli allow <ip>`. Give the device a fixed IP. |
| The IP shown is not the iPad's (for example `172.x`) | A proxy or Docker network sits in between | Add the IP shown, or use the link `/frame?k=<token>`. |
| Sign-in is refused for 15 minutes | 5 wrong passwords from your IP | Wait, or run `reset-admin-password` on the server. |
| No admin password | You did not set `FRAME_ADMIN_PASSWORD` | Read `docker logs chitra`, or run `reset-admin-password`. |
| Sign-in does nothing over `http` | `FRAME_ADMIN_SECURE_COOKIE=true` without HTTPS | Set it to `false`, or use HTTPS. |
| "Immich rejected the API key (401)" | Wrong or deleted key | Fix `IMMICH_API_KEY` and recreate the container. |
| "The API key lacks a permission (403)" | Missing permission | The key needs `asset.read`, `asset.view`, `album.read` and `person.read`. |
| "The API key lacks person.read, so people cannot be listed" | No `person.read` | Add it to the key. The People list stays empty until then. |
| "Can't reach Immich" | Wrong `IMMICH_URL` or Immich is down | Check the address (no `/api`) and that Immich runs. |
| "Immich took too long to answer" | Immich is slow or busy | Wait. Chitra retries on its own. |
| Album not found | The name does not match | Use the exact album name. `docker exec chitra python -m app.cli check` says so. |
| A `.env` change has no effect | Container not recreated, or a saved value wins | Run `./deploy.sh`. Check the Reset to .env button, because a saved value beats `.env`. |
| The frame shows only a dim clock | Night hours, by the iPad's own clock | Check the iPad's date and time, or turn Night off. |
| A photo keeps showing sideways | Its orientation is wrong in Immich | Rotate it in Immich, or hide it in the settings page (**Hidden photos**) or with `hide <photo-id>`. |
| The iPad shows an old icon | Safari kept the old Home Screen icon | Delete the icon, reload the page in Safari, and add it to the Home Screen again. |

Logs: `./deploy.sh logs` or `docker logs chitra`. Raise detail with `FRAME_LOG_LEVEL=debug`.
