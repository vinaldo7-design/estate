# 0028: The phone app in the red HUD look, and a hands-free call

**Date:** 2026-12-08

## Chosen

The owner approved a red HUD look for `/phone/` (black ground, white hairline
frames, red corner brackets, red tag labels, dotted rules, numbered rails;
Barlow Condensed capitals, IBM Plex Mono for times and ids, IBM Plex Sans for
prose). The app becomes three pages under a bottom nav of ALFRED, FILES and
LOG, and ALFRED is a hands-free call, not hold-to-talk:

- **ALFRED, standing by:** a radial voice core (idle), a full-width red CALL
  ALFRED button, a "Type to Alfred" line with Send that opens the text chat
  (added by decision 0029), and the waiting approvals as case-file cards
  ("FILE 040 / SEND EMAIL", the summary, the time).
- **ALFRED, on a call:** the core shows listening, thinking or speaking; a
  numbered rail of the turn's tool steps as they stream; a caption of what he
  says; a card for an approval that comes up; mute, end call and a labelled
  Type button. Type opens the existing text chat. Decision 0029 fixes the
  call's microphone on iOS.
- **FILES:** approvals as case-file cards. Swipe right approves, left
  declines; Approve and Decline buttons do the same. Decline keeps its
  optional reason.
- **LOG:** the existing history.

The core is an inline SVG built in `phone.js` (after the geometry of the
mockup's `core.py`) with `data-state` of idle, listening, thinking or speaking.
CSS turns the rings, sweeps the red arc and moves centre bars while speaking;
nothing moves under `prefers-reduced-motion`.

The call works as the dashboard's does (`static/js/call.js`,
`estate/gateway/call.py`). A phone key cannot reach `/api/`, so the phone
door gets its own wrappers, each checked with the same key, each calling the
same code as the dashboard's route:

| route | calls |
|---|---|
| `POST /phone/api/voice` `{audio}` | `dashboard.transcribe_audio` |
| `POST /phone/api/chat` `{message, channel: "voice"}` | the existing phone chat. The turn stays source `phone`, so the phone channel's shaping (1200 characters, plain) applies, not the voice channel's 600 (see below). Changed by 0237: the turn is spoken, so the 600-character voice cap applies, and a typed phone reply is never cut |
| `POST /phone/api/voice/speak` `{text}` | `dashboard.speak_reply`; on 409 (cloned voice off) the phone speaks with the browser's own voice |
| `POST /phone/api/call/narrate` `{tool}` or `{approval}` | `call.narrate` or `call.ask_line` |
| `POST /phone/api/call/verdict` `{id, text}` | `dashboard.call_verdict` |

The fonts are served under `/phone/fonts/` from `static/design/fonts/`, so a
tunnel that forwards only `/phone/` still carries them. `index.html` pins
`data-theme="dark"`, so a phone set to light still gets the black ground.

Files: `static/phone/*`, `estate/ops/phone.py`, the phone block of
`Handler._phone_get` and `_phone_post` and `PHONE_FILES` in `dashboard.py`
(the route guard wants every path written there), the route pins in
`test_dashboard_routes.py`, `test_phone.py`, `test_design_system.py` (the font
check accepts `/phone/fonts/`), and docs.

Done means: each new route refuses a missing or wrong key and works with a
live one; the page ships the four core states; swipe has a button fallback;
phone.css and phone.js hold no colour literal and no raw size outside the
`:root` block; `make eval-changed` passes.

## Why

The owner wants to talk to Alfred away from the desk with the phone in a
pocket, and the dashboard's call already does the hard parts (end of
sentence, talk-over, spoken yes). Wrapping the same functions keeps one
implementation and keeps the phone's wall: the key reaches `/phone/` only.

## Second choice

**Let a phone key reach the four `/api/` call routes.** Fewer routes, but it
breaks decision 0009's one rule that a phone key reaches `/phone/` only, and
the wall test would need an exception list.

Also rejected:
- **Running a phone call turn as source `voice`,** as the brief asked. In
  `estate/gateway/door.py`, `TRUST["voice"]` is `owner-mac`, and
  `door.person()` treats an `owner-mac` channel as the owner without pairing.
  A phone key that could ask for `voice` would claim the Mac's trust (found by
  the reviewer before commit). The turn stays `phone`. A follow-up could add
  a `phone-voice` source with `owner-phone` trust and the 600-character limit,
  which touches `door.py` and `style.py`, outside this change.
- **Hold-to-talk.** Simpler and no level check, but the owner asked for
  hands-free.
- **Loading the mockup's SVG as a file.** Four static files cannot carry the
  state on one element; one SVG with `data-state` lets CSS show each state.

## Known limits

- Not tried on a real phone in this session; the machine has no browser or
  `node`, so the JavaScript was not run.
- iOS needs HTTPS for the microphone (Tailscale Serve gives it) and a tap
  before audio plays; the CALL ALFRED tap is that tap. With the mic open,
  iOS refused or muffled the audio element, so the call now speaks through
  its own audio context and asks for a tap when it cannot (decision 0030).
- The level check is the dashboard's, tuned on one Mac, not on a phone.
- There is no Stop from the phone: "stop" during a turn is queued as a
  message, since `/api/chat/stop` is not wrapped.
