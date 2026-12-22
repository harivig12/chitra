# Security

## Who can open what

| Door | Who gets in |
|---|---|
| Frame, port 8780 | A device whose IP is on the allow-list. Anyone, if **Open to the whole network** is on. Anyone with the `?k=<token>` link. |
| Settings page, port 8781 | Someone who signs in as `admin`. |

Access to the frame is decided in this order: open mode, then the allow-list, then the link token. Chitra uses the IP of the connection itself. It ignores headers such as `X-Forwarded-For`.

## Protections

- **Admin password.** Stored as a hash. The first password must be changed at the first sign-in (at least 8 characters).
- **Lockout.** After 5 wrong passwords from one IP, that IP is locked out for 15 minutes. Refused attempts during the lock do not extend it.
- **Sessions.** Kept in memory, so a restart signs everyone out. Idle sessions end after 7 days.
- **Link token.** Only reads photos this frame has offered from the album, resized. It is not an Immich credential. Anyone with the link can see the album, so do not share it. `new-token` makes a new one and the old link stops working.
- **Read-only to Immich.** The API key needs only four read permissions. Chitra never writes to Immich.
- **No secrets in logs.** Passwords and the API key are never logged. Refused link attempts are logged with the reason but never the guessed token. The one exception is a password or token the server has just made for you, which is logged once.
- **Switch the settings page off** with `FRAME_ADMIN=false`. The frame then runs from `.env` and the link token only.

## Recommended setup for a home network

1. Give the iPad a fixed IP and add it to the allow-list.
2. Keep **Open to the whole network** off.
3. Do not forward ports 8780 or 8781 on your router.
4. Use a long, unique admin password.
5. Keep `.env` and the data folder private.

## What is not protected

- Traffic is plain `http` on your LAN. Someone on your network could read it, including the admin sign-in. Use a trusted network or put an HTTPS reverse proxy in front, and then set `FRAME_ADMIN_SECURE_COOKIE=true`.
- IP allow-listing is not a login. Another device that takes over an allowed IP is allowed too.
- Never expose either port to the internet.
