# 0009: The phone door, a narrow keyed endpoint and a home-screen app

**Date:** 2026-12-08

## Chosen

**Routes.** The dashboard's handler matches every `/phone/` path itself, in
`Handler._phone_get` and `_phone_post`, because its route guard
(`test_dashboard_routes.py`) wants each path written out in `dashboard.py`.
`estate/ops/phone.py` does the work behind them:

| route | does |
|---|---|
| `GET /phone/` and `GET /phone/<file>` | the app's own files from `static/phone/`, plus `tokens.css` and `type.css` from `static/design/`. No data, no key needed |
| `POST /phone/api/chat` | one turn, streamed as `/api/chat/stream` streams it. A slash command is refused: commands run from the Mac (since 0173 the app's typed chat runs them, bar `/connect`) |
| `GET /phone/api/approvals` | the queued writes and how many wait |
| `POST /phone/api/approvals/<id>/approve` or `/decline` | one verdict, through the dashboard's own `approval_verdict` (no edit) |
| `GET /phone/api/history` | the last 50 turns, role, text and time only |
| `POST /phone/api/voice`, `/voice/speak`, `/call/narrate`, `/call/verdict` | the hands-free call, added by decision 0028: the dashboard's own call code behind the same key |

**Keys.** `alfred phone add <name>` prints a random key (`secrets.token_urlsafe(32)`)
once and stores only its SHA-256 in `<home>/phones.json`. `alfred phone list`
shows names, when each was added and whether it is revoked; `alfred phone
revoke <name>` marks it revoked. A plain SHA-256 is enough because the key is
256 random bits, not a password: there is nothing to guess with a dictionary.
Each `/phone/api/` call sends the key in `X-Alfred-Phone-Key`. A missing, wrong
or revoked key gets 401. The check hashes the given key and compares it with
every stored hash with `hmac.compare_digest`, without stopping at a match.

**The wall.** A request that carries `X-Alfred-Phone-Key` to any path outside
`/phone/` is refused with 403 before any route runs. So a phone key cannot
reach `/api/`, `/static/` or the dashboard page.

**Cross-site safety.** A `/phone/api/` POST skips the dashboard's Origin check
(decision 0006), because a phone reaching the Mac through a tunnel would send
the tunnel's origin. The custom key header does the same job: a page in
another site cannot send it without a CORS preflight, and this server never
answers one. The body must still be JSON.

**The app.** `static/phone/`: `index.html`, `phone.js`, `phone.css`,
`manifest.webmanifest` and `icon.svg`. Three tabs, 48px touch targets, the
design tokens, no outside requests. The key is pasted once and kept in the
phone browser's `localStorage`. Decision 0028 redrew the app (Alfred, Files,
Log) and added the call.

**Binding.** The server still binds to 127.0.0.1. Nothing here sets up
exposure.

## Why

The owner wants to answer Alfred and clear the approval queue away from the
desk, without opening the whole dashboard, which has no key at all because it
trusts that only the Mac can reach it. A door that holds three things and a
key per phone can be exposed later on its own, and one lost phone is one
`revoke`, not a new secret for every device.

## Second choice

**A second server on its own port for the phone.** A cleaner wall, but a
second process to start and a second agent lock to share. One handler with
a refusal at the top keeps one agent and one lock.

Also rejected:
- **Passing the phone key as a query string.** It would end up in logs and
  browser history. A header does not.
- **A slow password hash (scrypt, bcrypt).** Needed for passwords people
  choose; a 256-bit random key does not need it, and bcrypt would be a new
  dependency.
- **Running slash commands from the phone.** `/workshop` would let a phone
  change Alfred's own code and `/model` would switch the Mac's model. The
  phone door is for chat, approvals and history only.
- **Edit from the phone.** Editing a write's JSON arguments on a phone screen
  invites mistakes. Approve or decline; edit on the Mac.

## Exposure, later, and the owner's job

To reach the door from outside the Mac, a tunnel (for example Tailscale Serve
or a Cloudflare Tunnel) must forward **only** `/phone/` paths to
`127.0.0.1:<port>`, over HTTPS. The rest of the dashboard has no key at all:
it trusts that only the Mac can reach it, so forwarding the whole port would
expose it. Do not set `ALFRED_DASHBOARD_HOST` to a public address for this.

## Known limits

- Phone turns run in whatever chat thread the Mac's dashboard has open, as
  the Mac's chat does. They are tagged `source: phone`.
- The icon is an SVG. Android and desktop Chrome use it; iOS ignores SVG
  touch icons and uses a screenshot of the page instead.
- Not tried on a real phone in this session.
