# 0032: The phone call is half-duplex, mute silences only the owner, and call turns are told they are spoken

**Date:** 2026-12-08

The owner asked for this record as 0031; that number was already taken by
"The phone call speaks on end_turn", so it is 0032.

## Chosen

1. **Half-duplex.** While Alfred holds the floor, `phChunk` in
   `estate/ops/static/phone/phone.js` ignores the mic: no barge-in, no speech
   collected, no change to the level floor or the heard and quiet counters.
   He holds the floor when a line is playing or its WAV is being fetched
   (`PHC.saying`, set for the whole of `phDrain`), when more lines wait in
   `PHC.say`, and for `PH_TAIL_MS` (700 ms) after the last line ends, so the
   room's echo dies out. `phHoldsFloor()` answers that. Each ignored chunk
   resets `PHC.heard`, `PHC.quiet`, `PHC.speech` and `PHC.pre`, so listening
   resumes clean. The mic's health counters (`PHC.chunks`, `PHC.live`, the
   stuck hint) still count, so the watchdog does not mistake a long reply for
   a dead mic.
2. **The talk-over barge-in is removed.** The old path raised the bar 2.5
   times while he spoke and, past it, cleared `PHC.say`, bumped `PHC.cut` and
   called `phStopVoice`. The interrupt is now explicit: a tap on the core
   (`ph-core`, through `phResume`) while he speaks calls `phInterrupt`, which
   clears the queue, bumps `PHC.cut` and stops his voice; no tail follows a
   tapped stop.
3. **Mute silences only the owner.** `phMute` no longer sets
   `track.enabled` on the mic stream and never touches the stream, the
   AudioContext or playback. With `PHC.muted` set, `phChunk` drops every
   chunk; Alfred keeps talking and queued lines still play.
4. **A spoken register for call turns.** `style.SPOKEN` is a prompt rule (the
   owner's style A, butler brief; revised the same day to model the manner of
   Alfred the butler in the films: formal, warm, dry wit, quiet concern, "sir"
   where natural, with an explicit rule never to quote films or books).
   `Alfred.respond(spoken=True)` sets
   `Session.spoken` for the turn (cleared in a `finally`), and
   `Session.build_system` appends `SPOKEN` right after the lookup and style
   rule, labelled `system.spoken`. Every path that builds the prompt reads the
   session, so the plain loop, the plan route and the graph's full node all
   get it. `dashboard.chat_stream(spoken=...)` passes it on; the phone's chat
   passes `spoken=True` for channel "voice" while the source stays "phone"
   (decision 0028); the Mac's call mode and `alfred voice` pass it too.
   `style.for_channel` stays as the safety net. Off by default: every other
   turn's prompt is unchanged, byte for byte.

Files: `phone.js`, `estate/runtime/style.py`, `estate/runtime/session.py`,
`estate/app.py`, `estate/ops/dashboard.py`, `estate/ops/phone.py`,
`estate/gateway/voice.py`, evals in `evals/deterministic/test_phone.py` and
`evals/deterministic/test_spoken_style.py`.

Done means: the evals listed in those files pass, and `make eval` is green.

## Why

- **Echo self-cutoff.** On a real call (07:43Z) the iPhone loudspeaker
  playing Alfred's own voice passed the raised bar; he stopped mid-reply and
  went back to listening, and no new user turn followed. A level bar cannot
  tell his echo from the owner on a phone held at arm's length.
- **Mute semantics.** Disabling the track can disturb the iOS
  play-and-record session that lets him speak with the mic open (0029, 0030).
  Dropping chunks in code mutes the owner without touching audio at all.
- **Spoken register.** The only shaping was `for_channel` after the fact, so
  he wrote a Markdown answer and the phone read it aloud. Asking for speech
  up front gets short, rounded, list-free answers.

## Second choice

**Echo cancellation tuning** (`echoCancellation` constraints, a higher bar).
iOS's canceller on the loudspeaker is not reliable enough to bet the call on,
and a raised bar was what failed.

## Known limits

- The owner cannot interrupt by voice now; he taps the circle.
- When a line could not be played (the "Tap the circle to hear Alfred" hint)
  or the mic is stuck, a tap replays or wakes as before, not interrupts.
- The graph's quick reply builds its own short prompt and does not get
  `SPOKEN`; `for_channel` still shapes it.
- Not run on a real iPhone here: the JavaScript is checked statically.
