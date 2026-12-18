# 0029: The phone call's microphone on iOS, and typing from standby

**Date:** 2026-12-08

## Chosen

Two bugs the owner hit in the live `/phone/` app (decision 0028).

1. On an iPhone a call stays on "Listening" and no `/phone/api/voice`
   request reaches the Mac. The same code works in desktop Chromium. The
   cause is iOS Safari's audio session: `phCallOpen` made the AudioContext
   before `getUserMedia`, and opening the mic switches the session, which
   suspends or interrupts a context that already exists, so
   `onaudioprocess` never delivers sound. Fix: the hush Audio and
   speechSynthesis still start inside the tap before any await; the mic is
   asked for first; the AudioContext is made only after the stream arrives,
   then resumed. `ctx.onstatechange` tries `resume()` when the context stops
   running during a call; if that fails the caption says "Tap the circle to
   wake the microphone." and a tap on the core resumes it. A watchdog shows
   the same caption if no chunk, or only silent chunks, have come about
   2.5 s after the call opens. While speech is being heard the state label
   reads "Hearing you".
2. There was no way to type without a call. Standby gets a single-line
   "Type to Alfred" field and a Send button under CALL ALFRED; Send opens the
   existing text chat (`#ph-chat`) with the message sent through `phSend`.
   The call screen's keyboard control gets a visible "Type" label.

Files: `estate/ops/static/phone/index.html`, `phone.css`, `phone.js`,
`evals/deterministic/test_phone.py`, decision 0028 and the PORT_LOG line it
makes false. `static/js/call.js` and `dashboard.py` are not touched (another
thread is editing them).

Done means: evals pin that `phCallOpen` calls `getUserMedia` before it makes
an AudioContext, the page has a state-change handler and the wake caption,
standby has a text input with a Send button, and the call screen has a
labelled Type control; `make eval-changed` passes.

On iOS an interrupted context's `resume()` can stay pending until a tap, so
`phCtxState` does not wait for it: half a second after asking, a context
still not running gets the wake caption. Unmuting re-arms the watchdog.

## Why

The order is the one iOS needs: the session switch happens when the mic
opens, so a context made afterwards starts in the new session. The watchdog
and the tap are for the cases resume() alone cannot fix (a phone call, Siri,
another app taking audio), where only a fresh tap is allowed to restart it.

## Second choice

**Keep the context first and recreate it when it is found suspended.** More
moving parts, and the tap would still be needed for the recreated context.

## Known limits

- Not run on a real iPhone in this session: the machine has no browser or
  `node`, so the JavaScript was not executed. The owner should try a call.
- "Silent" means a chunk whose level is under 0.00001, the all-zero buffers
  a suspended iOS context delivers; a truly quiet room still counts as sound.
